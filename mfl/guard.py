"""PreToolUse guard and heartbeat, and SessionEnd release (docs/design/memory-replica.md §5.5).

Runs on every tool call, so it imports only the standard library, config and coord:
no index, no embedder. With no lease in coord.db it answers in one read.
"""
import json
import logging
import logging.handlers
import os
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
    """None to allow silently; a hook output dict to deny."""
    sid = evt.get("session_id") or ""
    if not sid or not config.COORD_PATH.exists():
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
