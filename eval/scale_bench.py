"""Scale benchmark: synthetic corpora of N memories and L lessons, generic generated text.

    ~/.local/share/mem-fusion/venv/bin/python -I eval/scale_bench.py 1000 10000 50000
    ~/.local/share/mem-fusion/venv/bin/python -I eval/scale_bench.py --long 0.33 10000

`--long F` makes that fraction of the memories long enough to be indexed as several sections
(about 2,500 characters in paragraphs); `rows` in the output is the number of index rows.

Measures every path a hook takes, plus a full rebuild and the audit. Embeddings
are faked (deterministic pseudo-random unit vectors), so the numbers are mem-fusion's
own cost; add the embedder's latency (~90 ms warm for one query) to get hook time.
Nothing here reads the real memory directory or ledger.
"""
import json
import math
import random
import subprocess
import sys
import tempfile
import time
from contextlib import closing
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from mfl import config, db, embed, far, hooks, index, search, sources  # noqa: E402

WORDS = ("deploy rollback migration cache latency queue retry timeout schema index backup restore "
         "invoice budget forecast quarterly vendor contract renewal invoice audit compliance policy "
         "training workout recovery sleep nutrition travel flight hotel itinerary calendar meeting "
         "agenda review release branch merge conflict test fixture coverage benchmark profile memory "
         "leak thread lock deadlock replica primary failover region network dns certificate expiry "
         "token rotation secret vault permission role access report dashboard metric alert incident "
         "postmortem runbook oncall escalation customer ticket feature flag rollout experiment").split()
TYPES = ("user", "feedback", "project", "reference")


_SYL = "ka lo mi ne ru sa ti vo be da fe gu hi jo pa qe ri so tu wy".split()
def _word(i):
    r = random.Random(i)
    return "".join(r.choice(_SYL) for _ in range(3 + i % 3))


VOCAB = WORDS + sorted({_word(i) for i in range(40000)})


def text(rng, n):
    """Zipf-like draw over a ~20k-word vocabulary, so distinct memories share few rare words."""
    return " ".join(VOCAB[min(int(rng.paretovariate(1.1)) - 1, len(VOCAB) - 1)] if rng.random() < 0.5
                    else rng.choice(VOCAB) for _ in range(n))


def fake_embed(texts, *, query=False, timeout=None):
    out = []
    for t in texts:
        r = random.Random(hash(t) & 0xFFFFFFFF)
        v = [r.gauss(0, 1) for _ in range(config.VECTOR_DIM)]
        n = math.sqrt(sum(x * x for x in v))
        out.append([x / n for x in v])
    return out


def build_corpus(root: Path, n_mem: int, n_les: int, retired_frac: float = 0.3, long_frac: float = 0.0):
    rng = random.Random(42)
    long_rng = random.Random(7)   # its own stream: the short memories are the same text with or without long ones
    mem = root / "memory"; mem.mkdir(parents=True)
    for i in range(n_mem):
        status = "\n  status: retired" if rng.random() < retired_frac else ""
        more = "".join(f"\n{text(long_rng, 45)}\n" for _ in range(6)) if long_rng.random() < long_frac else ""
        (mem / f"m{i:06d}.md").write_text(
            f"---\nname: m{i:06d}\ndescription: {text(rng, 10)}\nmetadata:\n  type: {rng.choice(TYPES)}\n"
            f"  as_of: 20{rng.randint(24, 29)}-{rng.randint(1, 12):02d}-{rng.randint(1, 28):02d}{status}\n---\n\n"
            f"{text(rng, 60)}\n\n**Why:** {text(rng, 15)}\n\n**How to apply:** {text(rng, 20)}\n{more}")
    blocks = []
    for i in range(1, n_les + 1):
        st = "retired" if rng.random() < retired_frac else rng.choice(("active", "promoted"))
        blocks.append(
            f"### L-{i:04d} · {rng.choice(('ops', 'deploy', 'data', 'interaction'))} · {text(rng, 6)}\n"
            f"- **date:** 2026-01-01\n- **as_of:** 2026-01-01\n- **status:** {st}\n- **seen:** 1 (last 2026-01-01)\n"
            f"- **triggers:** {text(rng, 4)}; {text(rng, 4)}\n- **what_went_wrong:** {text(rng, 20)}\n"
            f"- **root_cause:** {text(rng, 15)}\n- **rule:** {text(rng, 25)}\n- **rule_home:** none\n"
            f"- **superseded_by:** none\n")
    ledger = root / "lessons.md"
    ledger.write_text(f"# Lessons ledger\n\nNext id: L-{n_les + 1:04d}\n\n## Lessons\n\n" + "\n".join(blocks)
                      + "\n## Review log\n")
    return mem, ledger


def timed(fn, *a, **k):
    t = time.perf_counter(); r = fn(*a, **k); ms = (time.perf_counter() - t) * 1000
    print(f"  {getattr(fn, '__name__', fn)}: {ms:.0f} ms", file=sys.stderr, flush=True)
    return r, ms


def bench(n_mem: int, n_les: int, long_frac: float = 0.0):
    with tempfile.TemporaryDirectory() as d:
        root = Path(d)
        mem, ledger = build_corpus(root, n_mem, n_les, long_frac=long_frac)
        print(f"corpus {n_mem}/{n_les} built", file=sys.stderr, flush=True)
        patches = [mock.patch.object(config, "MEMORY_DIR", mem), mock.patch.object(config, "LESSONS_PATH", ledger),
                   mock.patch.object(config, "DATA_DIR", root / "data"), mock.patch.object(config, "DB_PATH", root / "data/index.db"),
                   mock.patch.object(config, "SESSIONS_DIR", root / "data/sessions"),
                   mock.patch.object(config, "PENDING_PATH", root / "data/pending.jsonl"),
                   mock.patch.object(embed, "embed", fake_embed), mock.patch.object(embed, "warm", lambda: True)]
        for p in patches:
            p.start()
        try:
            row = {"memories": n_mem, "lessons": n_les}
            _, row["read_all_ms"] = timed(sources.read_all)
            res, row["full_index_ms"] = timed(index.run, full=True)
            _, row["noop_index_ms"] = timed(index.run)
            with closing(db.connect()) as con:
                row["rows"] = con.execute("SELECT COUNT(*) FROM items").fetchone()[0]
                _, row["is_stale_ms"] = timed(index.is_stale, con)
                q = "rollback after a failed migration on the replica"
                (hits, _), row["search_ms"] = timed(search.search, q, con=con)
                _, row["far_ms"] = timed(far.far, q, con=con, seed=1)
            ss, row["session_start_ms"] = timed(hooks.session_start, {"session_id": "bench"})
            row["session_start_ctx_chars"] = len(ss["context"])
            _, row["prompt_ms"] = timed(hooks.prompt_submit, {"session_id": "bench", "prompt": q})
            _, row["prompt_correction_ms"] = timed(hooks.prompt_submit, {"session_id": "bench2",
                                                   "prompt": "no, that's wrong: the cache flush is weekly"})
            _, row["stop_ms"] = timed(hooks.stop, {"session_id": "bench"})
            # one memory edited: what the Stop hook pays after Claude records something
            (mem / "m000001.md").write_text((mem / "m000001.md").read_text() + "\nedited\n")
            _, row["stop_after_edit_ms"] = timed(hooks.stop, {"session_id": "bench"})
            row["db_mb"] = round((root / "data/index.db").stat().st_size / 1e6, 1)
            t = time.perf_counter()
            subprocess.run([sys.executable, "-I", str(config.AUDIT_SCRIPT), "--memory-dir", str(mem),
                            "--lessons", str(ledger)], capture_output=True, timeout=1800)
            row["audit_ms"] = (time.perf_counter() - t) * 1000
            return {k: (round(v) if isinstance(v, float) else v) for k, v in row.items()}
        finally:
            for p in reversed(patches):
                p.stop()


if __name__ == "__main__":
    args = sys.argv[1:]
    long_frac = float(args.pop(args.index("--long") + 1)) if "--long" in args else 0.0
    args = [a for a in args if a != "--long"]
    for n in [int(a) for a in args] or [1000, 10000]:
        print(json.dumps(bench(n, max(50, n // 10), long_frac)), flush=True)
