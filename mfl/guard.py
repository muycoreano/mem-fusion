"""PreToolUse guard and heartbeat, and SessionEnd release (docs/design/memory-replica.md §5.5).

Two things can hold a tool call: a lease another session has on what it writes, and a lesson whose
guard matches it. Runs on every tool call, so it imports only the standard library, config and
coord: no index, no embedder. With no lease in coord.db and no guard for the tool it answers in
two small reads.
"""
import json
import logging
import logging.handlers
import os
import re
import signal
import sys

from . import config, coord

FILE_TOOLS = {"Edit": "file_path", "Write": "file_path", "MultiEdit": "file_path", "NotebookEdit": "notebook_path"}


def _log():
    lg = logging.getLogger("mfl.guard")
    if not lg.handlers:
        try:
            config.LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
            h = logging.handlers.RotatingFileHandler(config.LOG_PATH, maxBytes=config.LOG_MAX_BYTES, backupCount=3)
            h.setFormatter(logging.Formatter("%(asctime)s %(name)s %(levelname)s %(message)s"))
            lg.addHandler(h)
            lg.setLevel(logging.INFO)
            lg.propagate = False
        except OSError:
            pass
    return lg


def resource_for(tool: str, inp: dict) -> str | None:
    """The resource a tool call writes, or None if the guard can't tell (Bash, reads, unknown tools)."""
    key = FILE_TOOLS.get(tool)
    if key:
        p = inp.get(key)
        return coord.norm(f"path:{p}") if p else None
    if tool.startswith("mcp__"):
        _, _, rest = tool.partition("mcp__")
        server, _, name = rest.rpartition("__")
        spec = config.guard_tools().get(f"{server}__{name}") or config.guard_tools().get(name)
        if spec:
            idk, dock = spec
            ident = inp.get(idk)
            if not ident:
                return None
            doc = inp.get(dock) if dock else None
            return f"artifact:{ident}" + (f"#{doc}" if doc else "")
    return None


def pre_tool_use(evt: dict) -> dict | None:
    """None to allow silently; a hook output dict to deny. A lease is checked first: when it denies,
    no lesson guard fires or is marked, so its rule is still shown on the next attempt."""
    sid = evt.get("session_id") or ""
    if not sid:
        return None
    return _lease_deny(evt, sid) or _lesson_deny(evt, sid)


def _lease_deny(evt: dict, sid: str) -> dict | None:
    if not config.COORD_PATH.exists():
        return None
    con = coord.connect(busy_ms=config.GUARD_BUSY_MS)   # a busy database raises, and main() then allows
    try:
        if not coord.any_leases(con):
            return None
        coord.heartbeat(con, sid)
        res = resource_for(evt.get("tool_name") or "", evt.get("tool_input") or {})
        if not res:
            return None
        block = coord.guard(con, sid, res)
        if block is None:
            return None
        step = f" for {block.step.replace('work:', '').replace('#', ' step ')}" if block.step else ""
        reason = (f"mem-fusion: {res.split(':', 1)[1]} is claimed by another {block.who()}{step} until "
                  f"{block.until()}" + (f" ('{block.note}')" if block.note else "") +
                  ". Don't write it, by this tool or any other. Tell the user and pick other work "
                  "(`mfl work ls`)" + (", or, only if the user says so, take it over with "
                                       "`mfl work steal <workstream> <step> \"<reason>\"`." if block.step else "."))
        _log().info("guard deny sid=%s tool=%s res=%s holder=%s", sid[:8], evt.get("tool_name"), res, block.holder[:8])
        return {"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                                       "permissionDecisionReason": reason},
                "systemMessage": f"mem-fusion ▸ blocked a write: held by {block.who()}{step}"}
    finally:
        con.close()


# ── lesson guards ─────────────────────────────────────────────────────────
HELD_ONCE = ("This call was held once so that the rule is read before it runs. If the call is still right with "
             "the rule applied, send it again: it will go through.")


def guards_path():
    return config.DATA_DIR / "guards.json"   # derived from the ledger by the index, like index.db


def write_guards(lessons) -> None:
    """Save the guards of live lessons where the hook reads them, so it never parses the ledger.
    Called by the index each time it reads the ledger."""
    rows = [{"id": l.key.split(":", 1)[1], "tools": l.guard["tools"], "pattern": l.guard["pattern"], "rule": l.body}
            for l in lessons if l.kind == "lesson" and l.live and l.guard]
    path = guards_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f"{path.name}.{os.getpid()}.tmp")
    tmp.write_text(json.dumps(rows))
    os.chmod(tmp, 0o600)
    os.replace(tmp, path)


def _fired_path(sid: str):
    safe = "".join(ch for ch in sid if ch.isalnum() or ch in "-_")[:64] or "unknown"
    return config.SESSIONS_DIR / f"{safe}.guards.json"   # pruned with the other session files


def _subject(tool: str, inp: dict) -> str:
    """What a guard's expression is matched against: the command, the file path, or the whole input."""
    value = inp.get("command") if tool == "Bash" else inp.get(FILE_TOOLS[tool]) if tool in FILE_TOOLS else None
    if not isinstance(value, str):
        value = json.dumps(inp, sort_keys=True, ensure_ascii=False)
    return value[: config.GUARD_SUBJECT_MAX]


class _TookTooLong(Exception):
    pass


def _matching(guards: list, subject: str) -> list:
    """The guards whose expression is found in `subject`. An expression is written by the user and
    Python cannot bound one by itself, so all of them share one timer: when it fires, matching
    stops and what matched so far stands. With no timer to set (not the main thread) nothing is
    matched, because one runaway expression would hold every tool call."""
    def stop(*_):
        raise _TookTooLong()
    try:
        before = signal.signal(signal.SIGALRM, stop)
    except (ValueError, AttributeError):
        return []
    found, current = [], None
    try:
        signal.setitimer(signal.ITIMER_REAL, config.GUARD_MATCH_SECONDS)
        for current in guards:
            try:
                if re.search(current["pattern"], subject, re.IGNORECASE):
                    found.append(current)
            except (re.error, TypeError, KeyError, RecursionError):
                continue   # the audit reports a bad expression; the hook skips it
    except _TookTooLong:
        _log().warning("lesson guard %s cut off after %.0f ms", (current or {}).get("id"), config.GUARD_MATCH_SECONDS * 1000)
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, before)
    return found


def _esc(s: str) -> str:   # as recall output is escaped: a rule is data and cannot close its tag
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")


def _lesson_deny(evt: dict, sid: str) -> dict | None:
    """Hold a call once when a live lesson's guard matches it, with the rule as the reason. The
    lesson is marked for the session here, so the same call sent again goes through."""
    tool, inp = evt.get("tool_name") or "", evt.get("tool_input")
    try:
        guards = [g for g in json.loads(guards_path().read_text()) if tool in g["tools"]]
    except (OSError, ValueError, TypeError, KeyError):
        return None
    if not guards:
        return None
    path = _fired_path(sid)
    try:
        fired = list(json.loads(path.read_text()))
    except (OSError, ValueError, TypeError):
        fired = []
    hits = _matching([g for g in guards if g.get("id") not in fired], _subject(tool, inp if isinstance(inp, dict) else {}))
    if not hits:
        return None
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    path.write_text(json.dumps(fired + [g["id"] for g in hits]))
    os.chmod(path, 0o600)
    ids = ", ".join(g["id"] for g in hits)
    rules = "\n".join(f'<lesson id="{_esc(str(g["id"]))}">{_esc(str(g.get("rule") or ""))}</lesson>' for g in hits)
    _log().info("guard lesson sid=%s tool=%s lessons=%s", sid[:8], tool, ids)
    return {"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                                   "permissionDecisionReason": "mem-fusion: a rule from a past correction is about "
                                                               f"this call.\n{rules}\n{HELD_ONCE}"},
            "systemMessage": f"mem-fusion ▸ held a call once to show {ids}"}


def session_end(evt: dict) -> dict | None:
    _release(evt)
    # The session that did the learning has just closed: the moment to start a self-reflection
    # run if enough was learned. With the default mode nothing is imported or read.
    if config.REFLECT != "off" and not os.environ.get("MFL_REFLECT_RUNNING"):
        from . import reflect
        if not logging.getLogger().handlers:   # this hook runs outside the CLI's logging setup
            reflect.log.handlers[:] = _log().handlers
            reflect.log.setLevel(logging.INFO)
        note = reflect.check("SessionEnd")
        if note and note.get("started"):
            _log().info("session_end started self-reflection new=%s", note["started"])
            return {"systemMessage": f"mem-fusion ▸ self-reflection started ({note['started']} new or changed)"}
    return None


def _release(evt: dict) -> None:
    sid = evt.get("session_id") or ""
    if not sid or not config.COORD_PATH.exists():
        return None
    con = coord.connect()
    try:
        try:
            from . import work   # not needed on the PreToolUse path, so imported here
            work.unclaim_all(con, sid)
        except Exception:
            _log().exception("session_end unclaim failed")
        n = coord.release(con, sid)
        coord.prune(con)
        if n:
            _log().info("session_end sid=%s released=%s", sid[:8], n)
    finally:
        con.close()
    return None


def main(event: str) -> None:
    try:
        evt = json.loads(sys.stdin.read() or "{}")
    except ValueError:
        evt = {}
    try:
        out = pre_tool_use(evt) if event == "PreToolUse" else session_end(evt)
    except Exception:
        _log().exception("guard %s failed", event)
        out = None   # never block a tool call because the guard itself broke
    if out:
        sys.stdout.write(json.dumps(out) + "\n")
    sys.exit(0)
