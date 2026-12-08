"""Claude Code hook handlers. Each takes the hook's stdin JSON and returns the
text to add to context (or ""). They never raise and never block the session:
on any failure they log and return nothing.
"""
import fcntl
import os
import hashlib
import json
import logging
import subprocess
import sys
import time
from contextlib import closing
from pathlib import Path

from . import capture, config, db, embed, index, search

log = logging.getLogger("mfl.hooks")
ROOT = Path(__file__).resolve().parent.parent


MFL_BIN = Path(__file__).resolve().parent.parent / "bin/mfl"


def _tilde(path) -> str:
    """Show a path with ~ for the home directory, so hook text carries no user name."""
    p, home = str(path), str(Path.home())
    return "~" + p[len(home):] if p == home or p.startswith(home + "/") else p


def setup_logging():
    config.LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(filename=str(config.LOG_PATH), level=logging.INFO,
                        format="%(asctime)s %(name)s %(levelname)s %(message)s")


# ── per-session state ─────────────────────────────────────────────────────
def _state_path(sid: str) -> Path:
    safe = "".join(ch for ch in sid if ch.isalnum() or ch in "-_")[:64] or "unknown"
    return config.SESSIONS_DIR / f"{safe}.json"


def _load_state(sid: str) -> dict:
    try:
        return json.loads(_state_path(sid).read_text())
    except (OSError, ValueError):
        return {"seen": [], "flags": [], "prompts": 0}


def _save_state(sid: str, st: dict) -> None:
    p = _state_path(sid)
    p.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    p.write_text(json.dumps(st))
    os.chmod(p, 0o600)


def _fingerprint() -> str:
    """Hash of lessons.md + memory dir listing/mtimes: did anything get recorded?"""
    h = hashlib.sha256()
    if config.LESSONS_PATH.exists():
        h.update(config.LESSONS_PATH.read_bytes())
    if config.MEMORY_DIR.exists():
        for p in sorted(config.MEMORY_DIR.glob("*.md")):
            h.update(f"{p.name}:{p.stat().st_mtime_ns}".encode())
    return h.hexdigest()


def spawn_reindex() -> None:
    """Refresh the index in a detached process so hooks stay fast."""
    try:
        subprocess.Popen([sys.executable, "-I", str(ROOT / "bin/mfl"), "index", "--quiet"],
                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL, start_new_session=True)
    except OSError as e:
        log.warning("spawn reindex failed: %s", e)


def locked_index(full=False) -> dict | None:
    lock = config.DATA_DIR / "index.lock"
    lock.parent.mkdir(parents=True, exist_ok=True)
    with open(lock, "w") as f:
        try:
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return None
        return index.run(full=full)


def _esc(s: str) -> str:
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")


def _home(p: str) -> str:
    return p.replace(str(Path.home()), "~")


# ── SessionStart ──────────────────────────────────────────────────────────
def session_start(evt: dict) -> dict:
    with closing(db.connect()) as con:
        return _session_start(con)


def _session_start(con) -> dict:
    if index.is_stale(con) or not db.get_meta(con, "last_index"):
        locked_index()
    warmed = embed.warm()
    total = con.execute("SELECT COUNT(*) c FROM items").fetchone()["c"]
    rules = con.execute("""SELECT key, title, body, type, as_of FROM items
                           WHERE kind='lesson' AND status IN ('active','promoted') AND superseded_by IS NULL
                           ORDER BY key""").fetchall()
    pend = [e for e in capture.load_pending() if e["status"] == "pending"]

    out = [f'<mem-fusion index="{total} items" vectors="{"ok" if warmed else "DOWN (keyword-only)"}" '
           f'last_index="{db.get_meta(con, "last_index", "never")}">']
    if rules:
        out.append(f"Live rules from past mistakes (source: {_tilde(config.LESSONS_PATH)}). "
                   "Apply them; they outrank older memory and skill snapshots on the same point:")
        body, used = [], 0
        for r in rules:
            line = f"- {r['key'].split(':', 1)[1]} [{r['type']}] {r['body']}"
            if used + len(line) > config.SESSION_START_MAX_CHARS:
                line = f"- {r['key'].split(':', 1)[1]} [{r['type']}] {r['title']} (rule in lessons.md)"
            body.append(line); used += len(line)
        out += body
    if pend:
        out.append(f"{len(pend)} correction(s) from earlier sessions were never recorded as lessons. "
                   "When convenient, load the mem-fusion skill, record or dismiss each, then run "
                   f"`{_tilde(MFL_BIN)} pending resolve <P-id> <L-id>` or `... dismiss <P-id>`:")
        for e in pend[:5]:
            out.append(f'- {e["id"]} {e["ts"][:10]} [{",".join(e["signals"])}] "{_esc(e["text"][:200])}"')
    out.append("</mem-fusion>")
    log.info("session_start items=%s rules=%s pending=%s vectors=%s", total, len(rules), len(pend), warmed)
    status = (f"mem-fusion ▸ active · {total} items indexed · {len(rules)} rules loaded · "
              f"{len(pend)} pending correction(s) · " + ("vectors ok" if warmed else "vectors DOWN, keyword-only"))
    return {"context": "\n".join(out), "status": status}


# ── UserPromptSubmit ──────────────────────────────────────────────────────
def prompt_submit(evt: dict) -> dict:
    t0 = time.perf_counter()
    prompt = evt.get("prompt") or ""
    sid = evt.get("session_id") or "unknown"
    st = _load_state(sid)
    st["prompts"] = st.get("prompts", 0) + 1
    parts = []

    signals = capture.detect(prompt)
    if signals:
        st.setdefault("flags", []).append({"ts": time.time(), "signals": signals,
                                           "text": capture.clean_user_text(prompt)[:500],
                                           "fp": _fingerprint()})
        parts.append(f'<mem-fusion-correction signals="{",".join(signals)}">This message reads as a '
                     "correction, a repeated instruction or a standing rule. Before replying, load the "
                     "mem-fusion skill and record it this turn: a lesson in lessons.md (new, or `seen` +1 "
                     "on the matching one) or a memory for a confirmed preference. If it is none of these, ignore "
                     "this note."
                     "</mem-fusion-correction>")

    status = "skipped recall (short prompt)"
    if len(capture.clean_user_text(prompt)) >= 12:
        with closing(db.connect()) as con:
            if index.is_stale(con):
                spawn_reindex()
            total = con.execute("SELECT COUNT(*) c FROM items").fetchone()["c"]
            hits, info = search.search(prompt, con=con)
        seen = set(st.get("seen", []))
        already = sum(1 for h in hits if h.key in seen)
        hits = [h for h in hits if h.key not in seen][: config.MAX_INJECT]
        lines, used = [], 0
        for h in hits:
            body = h.body if len(h.body) <= 700 else h.body[:700] + " …"
            if h.kind == "lesson":
                tag = (f'<lesson id="{h.key.split(":", 1)[1]}" domain="{_esc(h.type)}" as_of="{h.as_of}" '
                       f'src="{_esc(_home(h.source_path))}">{_esc(h.title)}: {_esc(body)}</lesson>')
            else:
                tag = (f'<memory name="{_esc(h.key.split(":", 1)[1])}" type="{_esc(h.type)}" as_of="{h.as_of}" '
                       f'src="{_esc(_home(h.source_path))}">{_esc(body)}</memory>')
            if used + len(tag) > config.MAX_INJECT_CHARS:
                break
            lines.append(tag); used += len(tag); seen.add(h.key)
        if lines:
            parts.insert(0, "<mem-fusion-recall>\nPast lessons and memories that match this prompt. "
                            "They are leads with an as-of date, not sources: confirm any fact before stating it.\n"
                            + "\n".join(lines) + "\n</mem-fusion-recall>")
        st["seen"] = sorted(seen)
        log.info("prompt sid=%s vec=%s hits=%s injected=%s signals=%s", sid[:8], info["vector"],
                 len(hits), len(lines), signals)
        mode = "" if info["vector"] else " · keyword-only (Ollama down)"
        if lines:
            ids = ", ".join(h.key.split(":", 1)[1] for h in hits[: len(lines)])
            status = f"recalled {len(lines)}: {ids}"
        else:
            status = f"searched {total} items · no new match" + (f" ({already} already in context)" if already else "")
        status += mode
    if signals:
        status = "correction detected → record this turn · " + status
    _save_state(sid, st)
    ms = (time.perf_counter() - t0) * 1000
    return {"context": "\n".join(parts), "status": f"mem-fusion ▸ {status} · {ms:.0f} ms"}


# ── Stop ──────────────────────────────────────────────────────────────────
def stop(evt: dict) -> dict:
    t0 = time.perf_counter()
    sid = evt.get("session_id") or "unknown"
    st = _load_state(sid)
    flags = st.get("flags", [])
    notes, queued, recorded = [], [], 0
    if flags:
        fp_now = _fingerprint()
        for f in flags:
            if f["fp"] == fp_now:   # nothing was written to lessons or memory since the correction
                e = capture.add_pending(f["text"], f["signals"], sid, source="hook")
                if e:
                    queued.append(e["id"])
                    log.info("unrecorded correction queued %s", e["id"])
            else:
                recorded += 1
        st["flags"] = []
        _save_state(sid, st)
    with closing(db.connect()) as con:
        stale = index.is_stale(con)
    res = locked_index() if stale else None     # incremental: only changed sources are re-embedded
    if stale and res is None:
        spawn_reindex()
        notes.append("store deferred (index busy)")
    elif res and (res["changed"] or res["removed"]):
        keys = ", ".join(k.split(":", 1)[1] for k in res.get("changed_keys", [])[:4])
        more = len(res.get("changed_keys", [])) - 4
        notes.append(f"stored {res['changed']} update(s): {keys}" + (f" +{more}" if more > 0 else "")
                     + (f" · removed {res['removed']}" if res["removed"] else "")
                     + f" · index {res['total']}")
    else:
        notes.append("nothing new to store")
    if recorded:
        notes.insert(0, f"✓ {recorded} correction(s) recorded")
    if queued:
        notes.insert(0, f"⚠ {len(queued)} correction(s) NOT recorded, queued {', '.join(queued)}")
    log.info("stop sid=%s flags=%s queued=%s res=%s", sid[:8], len(flags), queued, res)
    ms = (time.perf_counter() - t0) * 1000
    return {"context": "", "status": f"mem-fusion ▸ {' · '.join(notes)} · {ms:.0f} ms"}


HANDLERS = {"SessionStart": session_start, "UserPromptSubmit": prompt_submit, "Stop": stop}


def main(event_name: str) -> None:
    setup_logging()
    try:
        evt = json.loads(sys.stdin.read() or "{}")
    except ValueError:
        evt = {}
    try:
        res = globals()[HANDLERS[event_name].__name__](evt)   # late lookup: honours patched/reloaded handlers
    except Exception as e:
        log.exception("hook %s failed", event_name)
        res = {"context": "", "status": f"mem-fusion ▸ ERROR in {event_name}: {type(e).__name__} (see ~/.local/share/mem-fusion/logs/mfl.log)"}
    out = {"systemMessage": res["status"]}   # shown to the user in the UI
    if res["context"] and event_name in ("SessionStart", "UserPromptSubmit"):
        out["hookSpecificOutput"] = {"hookEventName": event_name, "additionalContext": res["context"]}
    sys.stdout.write(json.dumps(out) + "\n")
    sys.exit(0)
