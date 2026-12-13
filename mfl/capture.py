"""Correction detection, the pending queue, and transcript parsing.

Corrections are detected in the user's own prompt text, never in tool output,
pasted material or email bodies, so outside content can't plant a lesson.
Detected corrections become *pending* entries; only a lesson written to
lessons.md (via the mem-fusion skill) is ever injected as a rule.
"""
import contextlib
import fcntl
import hashlib
import json
import os
import re
import tempfile
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

from . import config

PATTERNS = [
    # Generic correction phrasing.
    ("wrong",     r"\b(that'?s|that is|this is|you'?re|you are|it'?s|is)\s+(wrong|incorrect|not right|not correct|outdated|stale)\b"),
    ("wrong",     r"\bwrong\s+(number|figure|amount|value|date|file|answer|account|price|dose|units?)\b"),
    ("repeat",    r"\bi (already |just )?(told|said|asked|mentioned|explained)\b.{0,40}\b(you|before|already|earlier|last time|yesterday)\b"),
    ("repeat",    r"\b(as|like) i (said|told you|mentioned)\b"),
    ("repeat",    r"\byou (keep|always|still)\b"),
    ("repeat",    r"\bhow many times\b"),
    ("stop",      r"\b(stop|quit) (doing|asking|saying|using|making|adding)\b"),
    ("why",       r"\bwhy (are|did|do|would) you (still |keep |even )?\w+"),
    ("why",       r"\bwhat are (these|those|all these|all those) \w+ (you'?re|you are) \w+"),
    ("no",        r"^\s*(no|nope|wrong)[,.!:]?\s"),
    ("actually",  r"\b(it|that|this) (should be|was supposed to be)\b|\b(it'?s actually|actually it'?s)\b"),
    ("missed",    r"\byou (forgot|missed|ignored|skipped|didn'?t (listen|read|check|verify|ask|confirm))\b"),
    ("stop",      r"^\s*(stop|wait|hold on|halt)\b"),
    ("dont",      r"\bi (don'?t|do not) (want|need) (you to|it|that|this|a|an|the)\b"),
    ("dont",      r"\b(don'?t|do not|never) (ever )?(do|ask|use|say|send|assume|round|guess|invent)\b"),
    # Terse owner-style corrections, tuned on real transcripts:
    # failure call-outs, undo orders, "fix X", quality verdicts, "of course ...".
    ("failed",    r"\b(doesn'?t|does not|didn'?t|did not|isn'?t|is not)\s+(actually\s+)?(work|working|run|running)\b|\bbroken\b"),
    ("undo",      r"^\s*(undo|revert|roll ?back|back out)\b"),
    ("fix",       r"\bfix (slide|the|this|that|it|my|your|these|those)\b"),
    ("quality",   r"\b(not (helpful|useful|right|what i (asked|wanted)))\b|\b(super |too |way too )(light(weight)?|thin|vague|generic|conservative|long|verbose)\b"),
    ("obvious",   r"\bof course (i|we|you|it)\b|\bjust (put|use|make|do) (in |it |good |the )"),
    # Standing instructions worth recording even when nothing was wrong.
    ("remember",  r"\bremember (that|this|it)\b|\bfrom now on\b|\bgoing forward\b|\b(should|must) always be\b|\balways (assume|use|do)\b"),
]
_COMPILED = [(k, re.compile(p, re.I | re.M)) for k, p in PATTERNS]
# Emphasis: a capitalised negation or absolute ("there is NO retry") often overrides a wrong fact.
_EMPHATIC = re.compile(r"\b(NO|NOT|NEVER|ALWAYS|DON'?T|WRONG)\b")
_STRIP = [re.compile(r"```.*?```", re.S),
          re.compile(r"<(system-reminder|pasted_content|command-[\w-]+|local-command-[\w-]+|agent-message|task-notification)[^>]*>.*?(?:</\1>|\Z)", re.S)]


def clean_user_text(text: str) -> str:
    for rx in _STRIP:
        text = rx.sub(" ", text)
    return text.strip()


def detect(text: str) -> list[str]:
    """Return the signal kinds found in the user's own words (empty = not a correction)."""
    text = clean_user_text(text)
    if len(text) < 2:
        return []
    found = {k for k, rx in _COMPILED if rx.search(text)}
    if _EMPHATIC.search(text) and not text.isupper():
        found.add("emphatic")
    return sorted(found)


# ── pending queue ──────────────────────────────────────────────────────────
def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


LOCK_WAIT = 5.0   # seconds to wait for another writer: well inside the Stop hook's 10 s limit


@contextlib.contextmanager
def _locked(path: Path):
    """One writer at a time across processes, for the read-change-write of the queue (as work._locked).

    Every session's Stop hook writes this one file. The wait is bounded: a writer that is stuck
    while holding the lock raises TimeoutError here instead of holding a hook past its time limit.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(path.with_suffix(".lock"), os.O_RDWR | os.O_CREAT, 0o600)
    try:
        give_up = time.monotonic() + LOCK_WAIT
        while True:
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if time.monotonic() >= give_up:
                    raise TimeoutError(f"{path.name} is locked by another process") from None
                time.sleep(0.01)
        yield
    finally:
        os.close(fd)   # closing drops the lock


def _write_all(entries: list[dict], path: Path) -> None:
    """Replace the queue atomically. Call with the lock held."""
    # Drop decided entries after PENDING_KEEP_DAYS so the queue stays small for years.
    cutoff = (datetime.now(timezone.utc) - timedelta(days=config.PENDING_KEEP_DAYS)).isoformat()
    entries = [e for e in entries if e.get("status") == "pending" or (e.get("ts") or "") >= cutoff]
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=f".{path.stem}.", suffix=".tmp")   # created 0600
    try:
        with os.fdopen(fd, "w") as f:
            f.write("".join(json.dumps(e) + "\n" for e in entries))
        os.replace(tmp, path)
    except BaseException:
        with contextlib.suppress(OSError):
            os.unlink(tmp)
        raise


def load_pending(path: Path | None = None) -> list[dict]:
    path = path or config.PENDING_PATH
    if not path.exists():
        return []
    out = []
    for line in path.read_text().splitlines():
        try:
            out.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    return out


def add_pending(text: str, signals: list[str], session_id: str, source: str,
                ts: str | None = None, path: Path | None = None) -> dict | None:
    path = path or config.PENDING_PATH
    excerpt = clean_user_text(text)[:500]
    pid = "P-" + hashlib.sha256(excerpt.encode()).hexdigest()[:8]
    with _locked(path):
        entries = load_pending(path)
        if any(e["id"] == pid for e in entries):
            return None
        e = {"id": pid, "ts": ts or _now(), "session_id": session_id, "source": source,
             "signals": signals, "text": excerpt, "status": "pending", "resolution": None}
        entries.append(e)
        _write_all(entries, path)
    return e


def set_status(pid: str, status: str, resolution: str | None, path: Path | None = None) -> bool:
    path = path or config.PENDING_PATH
    with _locked(path):
        entries = load_pending(path)
        hit = False
        for e in entries:
            if e["id"] == pid:
                e["status"], e["resolution"], hit = status, resolution, True
        if hit:
            _write_all(entries, path)
    return hit


# ── transcripts (Claude Code JSONL) ───────────────────────────────────────
def user_messages(transcript: Path):
    """Yield (timestamp, session_id, text) for messages the human actually typed.

    Claude Code stores tool results as role=user too; those are skipped, as are
    meta/system lines. mem-fusion v0.5 read a top-level `role` key that does not
    exist in these files, which is why its Stop hook never captured anything.
    """
    try:
        lines = transcript.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return
    for line in lines:
        try:
            d = json.loads(line)
        except json.JSONDecodeError:
            continue
        if d.get("type") != "user" or d.get("isMeta") or d.get("isSidechain"):
            continue
        msg = d.get("message") or {}
        if msg.get("role") != "user":
            continue
        c = msg.get("content")
        if isinstance(c, list):
            if any(isinstance(b, dict) and b.get("type") == "tool_result" for b in c):
                continue
            c = " ".join(b.get("text", "") for b in c if isinstance(b, dict) and b.get("type") == "text")
        if not isinstance(c, str):
            continue
        text = clean_user_text(c)
        if not text or text.startswith("<") or text.startswith("Base directory for this skill"):
            continue
        yield d.get("timestamp", ""), d.get("sessionId", ""), text
