"""Shared pieces of the quality suite: an embedder that needs no Ollama, and a throwaway store.

Nothing here reads or writes the user's own memory folder, ledger or index. A `Store` lives in
a temporary folder; in-process calls see it through patched `config` values and `bin/mfl`
subprocesses through the matching environment variables.
"""
import hashlib
import json
import math
import os
import random
import re
import select
import shutil
import struct
import subprocess
import sys
import tempfile
import threading
import time
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(HERE))

from mfl import config, coord, db, embed, hooks  # noqa: E402
import corpus  # noqa: E402

VECTORS = HERE / "vectors.bin"
FILLER = "zzfill"          # filler text starts with this word and always gets a token-hash vector
CROWD = "zzcrowd"          # crowding text: "zzcrowd <n> ..." gets a vector at a set similarity to prompt n (Embedder.crowd)
_TOKEN = re.compile(r"[a-z0-9]+")
_real_embed = embed.embed   # kept before any patch


# ── embedder ──────────────────────────────────────────────────────────────
def token_vec(text: str) -> list[float]:
    """Deterministic bag-of-words vector: texts that share words are close, others are not."""
    v = [0.0] * config.VECTOR_DIM
    for tok in _TOKEN.findall(text.lower()) or ["empty"]:   # never the zero vector: it has no cosine distance, so it could never be recalled
        v[int.from_bytes(hashlib.md5(tok.encode()).digest()[:4], "big") % config.VECTOR_DIM] += 1.0
    n = math.sqrt(sum(x * x for x in v)) or 1.0
    return [x / n for x in v]


def _key(prefixed: str) -> str:
    return hashlib.sha256(prefixed.encode()).hexdigest()[:16]


def load_vectors(path: Path = VECTORS) -> dict[str, list[float]]:
    """vectors.bin: a 4-byte header length, a JSON header, then float16 rows in header-key order."""
    if not path.exists():
        return {}
    raw = path.read_bytes()
    n = struct.unpack("<I", raw[:4])[0]
    head = json.loads(raw[4:4 + n])
    dim, out = head["dim"], {}
    for i, k in enumerate(head["keys"]):
        row = struct.unpack_from(f"<{dim}e", raw, 4 + n + i * dim * 2)
        norm = math.sqrt(sum(x * x for x in row)) or 1.0
        out[k] = [x / norm for x in row]
    if head.get("model") != config.EMBED_MODEL:
        return {}
    return out


def save_vectors(vecs: dict[str, list[float]], path: Path = VECTORS) -> None:
    keys = sorted(vecs)
    head = json.dumps({"model": config.EMBED_MODEL, "dim": config.VECTOR_DIM, "keys": keys}).encode()
    body = b"".join(struct.pack(f"<{config.VECTOR_DIM}e", *vecs[k]) for k in keys)
    path.write_bytes(struct.pack("<I", len(head)) + head + body)


class Embedder:
    """Stands in for `mfl.embed.embed`.

    recorded  vectors the real model produced for the labeled corpus, read from vectors.bin.
              Needs no Ollama and gives the same numbers on every machine. A labeled text with
              no recorded vector is listed in `missing` (and gets a token-hash vector).
    ollama    every text goes to the local model.
    record    like ollama, and each vector is kept so `save()` can rewrite vectors.bin.
    Filler text (scale runs) gets a token-hash vector in recorded and record modes: thousands
    of generated notes are there to crowd the keyword index, not to be recorded.
    """

    def __init__(self, mode: str = "recorded"):
        if mode not in ("recorded", "ollama", "record"):
            raise ValueError(mode)
        self.mode = mode
        self.vecs = load_vectors() if mode == "recorded" else {}
        self.missing: list[str] = []
        self.crowds: dict[int, tuple[list[float], float]] = {}

    def crowd(self, n: int, prompt: str, sim: float) -> None:
        """Text that starts "zzcrowd <n> " will get a vector whose cosine to `prompt` is exactly `sim`.

        Search ranks by cosine to the prompt and by nothing else in the vector, so an item placed
        this way crowds the ranking exactly as a real near neighbour at that similarity would.
        """
        q = self([prompt], query=True)[0]
        norm = math.sqrt(sum(x * x for x in q)) or 1.0
        self.crowds[n] = ([x / norm for x in q], sim)

    def _crowd_vec(self, bare: str) -> list[float]:
        q, sim = self.crowds[int(bare.split()[1])]
        u = token_vec(bare)                                  # which way it differs from the prompt: arbitrary
        dot = sum(a * b for a, b in zip(u, q))
        u = [a - dot * b for a, b in zip(u, q)]              # the part of it at right angles to the prompt
        norm = math.sqrt(sum(x * x for x in u)) or 1.0
        side = math.sqrt(max(0.0, 1.0 - sim * sim)) / norm
        return [sim * b + side * a for a, b in zip(u, q)]

    def one(self, prefixed: str) -> list[float] | None:
        """The vector for one already-prefixed text, or None when it has to come from Ollama."""
        bare = prefixed
        for p in (config.DOC_PREFIX, config.QUERY_PREFIX):
            if prefixed.startswith(p):
                bare = prefixed[len(p):]
        if bare.startswith(CROWD):
            return self._crowd_vec(bare)
        if self.mode != "ollama" and bare.startswith(FILLER):
            return token_vec(bare)
        if self.mode != "recorded":
            return None
        v = self.vecs.get(_key(prefixed))
        if v is None:
            self.missing.append(bare[:70])
            v = token_vec(bare)
        return v

    def __call__(self, texts, *, query, timeout=None):
        prefix = config.QUERY_PREFIX if query else config.DOC_PREFIX
        texts = [t[: config.MAX_EMBED_CHARS] for t in texts]
        out = [self.one(prefix + t) for t in texts]
        live = [i for i, v in enumerate(out) if v is None]
        if live:
            got = _real_embed([texts[i] for i in live], query=query, timeout=60.0)
            if got is None:
                raise RuntimeError(f"Ollama did not answer at {config.OLLAMA_URL} (model {config.EMBED_MODEL})")
            for i, v in zip(live, got):
                out[i] = v
                if self.mode == "record":
                    self.vecs[_key(prefix + texts[i])] = v
        return out

    def save(self) -> int:
        save_vectors(self.vecs)
        return len(self.vecs)


class FakeOllama:
    """A local HTTP server that answers /api/embed from an Embedder, for `bin/mfl` subprocesses."""

    def __init__(self, embedder: Embedder):
        owner = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
                vecs = [embedder.one(t) or token_vec(t) for t in body.get("input") or []]
                data = json.dumps({"embeddings": vecs}).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)
                owner.requests += 1

            def log_message(self, *a):
                pass

        self.requests = 0
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}"

    def __enter__(self):
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        return self

    def __exit__(self, *exc):
        self.server.shutdown()
        self.server.server_close()


# ── filler ────────────────────────────────────────────────────────────────
_WORDS = ("deploy rollback migration cache latency queue retry timeout schema index backup restore invoice "
          "budget forecast vendor contract renewal audit policy training recovery travel flight hotel calendar "
          "meeting agenda review release branch merge test fixture coverage profile memory thread lock replica "
          "failover region network certificate token rotation secret permission role report dashboard metric "
          "alert incident runbook escalation customer ticket feature flag rollout experiment").split()


def _fill(rng: random.Random, n: int) -> str:
    """Half common words (which crowd keyword search), half rare ones."""
    return " ".join(rng.choice(_WORDS) if rng.random() < 0.5 else f"w{rng.randrange(20000)}" for _ in range(n))


def filler_memory(i: int, rng: random.Random) -> tuple:
    return (f"fill-{i:06d}", rng.choice(("project", "reference", "feedback")), f"2026-{rng.randint(1, 11):02d}-15",
            f"{FILLER} {_fill(rng, 8)}", _fill(rng, 50))


def filler_lesson(n: int, rng: random.Random) -> tuple:
    return (n, "ops", _fill(rng, 5), [f"{FILLER} {_fill(rng, 3)}", _fill(rng, 3)], _fill(rng, 20))


# ── store ─────────────────────────────────────────────────────────────────
_INJECTED = re.compile(r'<lesson id="(L-\d+)"|<memory name="([^"]+)"')


class Store:
    """A temporary mem-fusion install. Use as a context manager."""

    def __init__(self, embedder: Embedder, memories=corpus.MEMORIES, lessons=corpus.LESSONS, filler: int = 0):
        self.embedder = embedder
        self.root = Path(tempfile.mkdtemp(prefix="mfl quality "))   # the space is deliberate: such paths must work
        self.memory, self.data, self.ledger_path = self.root / "memory", self.root / "data", self.root / "lessons.md"
        self.memory.mkdir()
        self.lessons = list(lessons)
        rng = random.Random(42)
        for m in memories:
            self.write_memory(*m)
        for i in range(filler):
            self.write_memory(*filler_memory(i, rng))
        self.lessons += [filler_lesson(len(self.lessons) + 1 + j, rng) for j in range(filler // 10)]
        self.write_ledger()
        self._sid = 0
        self.extra_env = {}   # more MFL_* settings for the processes started on this store

    # files
    def write_memory(self, name, *fields) -> Path:
        p = self.memory / f"{name}.md"
        p.write_text(corpus.memory_file(name, *fields))
        return p

    def write_ledger(self) -> None:
        self.ledger_path.write_text(corpus.ledger([corpus.lesson_block(*l) for l in self.lessons]))

    # in-process
    def __enter__(self):
        c = config
        vals = {"MEMORY_DIR": self.memory, "LESSONS_PATH": self.ledger_path, "DATA_DIR": self.data,
                "DB_PATH": self.data / "index.db", "PENDING_PATH": self.data / "pending.jsonl",
                "SESSIONS_DIR": self.data / "sessions", "LOG_PATH": self.data / "logs/mfl.log",
                "COORD_PATH": self.data / "coord.db",
                # a run started in-process would get the caller's environment: the real store and a real model
                "REFLECT": "off"}
        self._patches = [mock.patch.object(c, k, v) for k, v in vals.items()] + [
            mock.patch.object(embed, "embed", self.embedder),
            mock.patch.object(embed, "warm", lambda: True),
            # a background reindex would start bin/mfl with the caller's environment: the real store
            mock.patch.object(hooks, "spawn_reindex", lambda: None),
        ]
        for p in self._patches:
            p.start()
        return self

    def __exit__(self, *exc):
        for p in reversed(self._patches):
            p.stop()
        shutil.rmtree(self.root, ignore_errors=True)

    def index(self, full: bool = False) -> dict:
        return hooks.locked_index(full=full)

    def sid(self) -> str:
        self._sid += 1
        return f"quality-{self._sid:05d}"

    def ask(self, prompt: str, sid: str | None = None) -> "Reply":
        """One UserPromptSubmit, in a fresh session unless `sid` is given."""
        t = time.perf_counter()
        res = hooks.prompt_submit({"session_id": sid or self.sid(), "prompt": prompt})
        ms = (time.perf_counter() - t) * 1000
        keys = [f"lesson:{a}" if a else f"memory:{b}" for a, b in _INJECTED.findall(res["context"])]
        return Reply(keys, res["context"], res["status"], ms)

    def transcript(self, sid: str, *calls: tuple[str, dict]) -> str:
        """Append tool calls (name, input) to the session's transcript as Claude Code writes them,
        stamped now. Returns the path, which a Stop payload carries as `transcript_path`."""
        p = self.root / f"transcript-{sid}.jsonl"
        now = datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")
        with open(p, "a") as f:
            for name, args in calls:
                f.write(json.dumps({"type": "assistant", "sessionId": sid, "timestamp": now, "message": {
                    "role": "assistant", "content": [{"type": "tool_use", "id": "t", "name": name, "input": args}]}}) + "\n")
        return str(p)

    def count(self, sql: str, *args) -> int:
        from contextlib import closing
        with closing(db.connect()) as con:
            return con.execute(sql, args).fetchone()[0]

    # subprocesses
    def env(self, ollama_url: str, sid: str | None = None) -> dict:
        e = {k: v for k, v in os.environ.items() if not k.startswith("MFL_") and k != "CLAUDE_CODE_SESSION_ID"}
        e.update(MFL_MEMORY_DIR=str(self.memory), MFL_LESSONS=str(self.ledger_path), MFL_DATA_DIR=str(self.data),
                 MFL_COORD=str(self.data / "coord.db"), MFL_OLLAMA_URL=ollama_url, MFL_NO_REEXEC="1")
        e.update(self.extra_env)
        if sid:
            e["CLAUDE_CODE_SESSION_ID"] = sid
        return e

    def mfl(self, *args, ollama_url: str, sid: str | None = None, stdin: str | None = None, wait: bool = True):
        """Run bin/mfl against this store. With `wait=False` returns the running process."""
        cmd = [sys.executable, "-I", str(ROOT / "bin/mfl"), *args]
        if wait:
            return subprocess.run(cmd, env=self.env(ollama_url, sid), input=stdin, capture_output=True, text=True,
                                  timeout=120)
        p = subprocess.Popen(cmd, env=self.env(ollama_url, sid), stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                             stderr=subprocess.PIPE, text=True)
        if stdin is not None:
            p.stdin.write(stdin)
        p.stdin.close()
        return p

    def mcp(self, ollama_url: str, **kw) -> "McpClient":
        return McpClient(self, ollama_url, **kw)


class McpClient:
    """`bin/mfl mcp` on a store, driven over its stdin and stdout as an MCP client would.

    `version` is the protocol revision the client speaks: a handshake revision opens with
    `initialize`; "2026-07-28" has no handshake and names itself in every request.
    """
    STATELESS = "2026-07-28"

    def __init__(self, store: "Store", ollama_url: str, version: str = "2025-11-25", handshake: bool = True,
                 cmd: list[str] | None = None, env: dict | None = None):
        self.version, self._id = version, 0
        self.p = subprocess.Popen(cmd or [sys.executable, "-I", str(ROOT / "bin/mfl"), "mcp"],
                                  env=store.env(ollama_url) | (env or {}),
                                  stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, bufsize=0)
        if handshake and version != self.STATELESS:
            self.request("initialize", {"protocolVersion": version, "capabilities": {},
                                        "clientInfo": {"name": "quality-suite", "version": "0"}})
            self.send({"jsonrpc": "2.0", "method": "notifications/initialized"})

    def send(self, msg) -> None:
        self.p.stdin.write((msg if isinstance(msg, str) else json.dumps(msg)).encode() + b"\n")

    def recv(self, timeout: float = 60) -> dict:
        """The next line the server wrote; every line on stdout must be one JSON-RPC message."""
        if not select.select([self.p.stdout], [], [], timeout)[0]:
            raise TimeoutError("the MCP server did not answer")
        line = self.p.stdout.readline()
        if not line:
            raise EOFError(f"the MCP server exited: {self.p.stderr.read().decode()[-500:]}")
        msg = json.loads(line)
        assert msg.get("jsonrpc") == "2.0", line
        return msg

    def request(self, method: str, params: dict | None = None) -> dict:
        """Send one request and return the whole reply (`result` or `error`)."""
        self._id += 1
        params = dict(params or {})
        if self.version == self.STATELESS:
            params["_meta"] = {"io.modelcontextprotocol/protocolVersion": self.version,
                               "io.modelcontextprotocol/clientCapabilities": {}}
        self.send({"jsonrpc": "2.0", "id": self._id, "method": method} | ({"params": params} if params else {}))
        reply = self.recv()
        assert reply.get("id") == self._id, reply
        return reply

    def call(self, tool: str, **arguments) -> tuple[str, bool]:
        """Call a tool: (its text, whether it reported an error)."""
        res = self.request("tools/call", {"name": tool, "arguments": arguments})["result"]
        return res["content"][0]["text"], res["isError"]

    def close(self) -> int:
        """Close stdin, as a client does to stop the server; returns its exit code."""
        self.p.stdin.close()
        try:
            code = self.p.wait(timeout=30)
        except subprocess.TimeoutExpired:
            self.p.kill()
            code = self.p.wait()
        self.p.stdout.close()
        self.p.stderr.close()
        return code

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()


class Reply:
    def __init__(self, keys, context, status, ms):
        self.keys, self.context, self.status, self.ms = keys, context, status, ms


def finish(procs, timeout: float = 120) -> list[tuple[int, str, str]]:
    """Wait for processes started with `wait=False`: [(returncode, stdout, stderr)]."""
    out = []
    for p in procs:
        try:
            p.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            p.kill()
            p.wait()
        out.append((p.returncode, p.stdout.read(), p.stderr.read()))
        p.stdout.close()
        p.stderr.close()
    return out


def pct(values: list[float], q: float) -> float:
    """The q-th percentile (nearest rank) of a non-empty list."""
    s = sorted(values)
    return s[min(len(s) - 1, max(0, math.ceil(q / 100 * len(s)) - 1))]


def leases_held() -> int:
    from contextlib import closing
    with closing(coord.connect()) as con:
        return len(coord.all_leases(con))
