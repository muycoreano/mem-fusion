"""When a self-reflection run starts (docs/design/auto-reflection.md).

If nothing was learned there is nothing to reflect on, so the trigger is the number of memories
and lessons that are new or changed since the last run. Time is only a limit: one start per local
calendar day. What a run does is the runner's business (`skills/mem-fusion/scripts/reflect.sh`).

The check runs inside the SessionEnd hook, which starts outside the venv, so this module uses only
the standard library, config and work, and reads the index with plain sqlite3.
"""
import json
import logging
import os
import re
import shlex
import sqlite3
import subprocess
import sys
import time
from contextlib import closing
from datetime import datetime
from pathlib import Path

from . import config, work

log = logging.getLogger("mfl.reflect")
SECTION_KEY = re.compile(r"#\d+$")   # as sources.file_key; not imported, to keep this hook's start light
MFL_BIN = Path(__file__).resolve().parent.parent / "bin/mfl"
LOCK_STALE_SECONDS = 2 * 3600   # a run takes minutes; a lock this old belongs to nothing


def state_path() -> Path:
    return config.DATA_DIR / "reflect.json"   # not in index.db: it must survive an index rebuild


def lock_path() -> Path:
    return config.DATA_DIR / "reflect.lock"


def now() -> datetime:
    return datetime.now()   # local time: "once a day" is the user's calendar day


# ── state ─────────────────────────────────────────────────────────────────
def load_state() -> dict | None:
    """The saved state, or None when there is none yet (a first install) or it cannot be read."""
    try:
        st = json.loads(state_path().read_text())
        return st if isinstance(st, dict) and isinstance(st.get("baseline"), dict) else None
    except (OSError, ValueError):
        return None


def save_state(st: dict) -> None:
    path = state_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f"{path.name}.{os.getpid()}.tmp")
    tmp.write_text(json.dumps(st))
    os.chmod(tmp, 0o600)
    os.replace(tmp, path)


def started_today(st: dict | None) -> bool:
    return bool(st) and str(st.get("last_start") or "")[:10] == now().date().isoformat()


# ── the count ─────────────────────────────────────────────────────────────
def live_hashes() -> dict[str, tuple[str, str]] | None:
    """{key: (content hash, source path)} of every live item, read from the index. None when
    there is no usable index: nothing can be counted, so nothing is due."""
    if not config.DB_PATH.exists():
        return None
    try:
        with closing(sqlite3.connect(f"file:{config.DB_PATH}?mode=ro", uri=True, timeout=0.5)) as con:
            return {k: (h, p) for k, h, p in con.execute("SELECT key, content_hash, source_path FROM items WHERE live=1")}
    except sqlite3.Error:
        return None


def changed(baseline: dict, live: dict) -> list[str]:
    """Keys of live memories and lessons that are new or changed since the baseline, each once.
    Workstream memories change on every claim and are not learning; only items that differ are
    looked at, so a quiet store opens no file."""
    out = set()
    for key, (digest, path) in live.items():
        if baseline.get(key) == digest:
            continue
        if key.startswith("memory:") and work.is_workstream(path):
            continue
        out.add(SECTION_KEY.sub("", key))   # a long memory is several rows: the file counts once
    return sorted(out)


# ── the lock ──────────────────────────────────────────────────────────────
def _alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except (PermissionError, OSError):
        return True
    return True


def lock_is_live() -> bool:
    path = lock_path()
    try:
        age = time.time() - path.stat().st_mtime
        pid = int(path.read_text().strip() or 0)
    except (OSError, ValueError):
        return False
    return age < LOCK_STALE_SECONDS and pid > 0 and _alive(pid)


def take_lock() -> bool:
    """Take the run lock for this process. One caller wins; a lock whose process is gone, or that
    is older than two hours, is removed and tried for once more."""
    path = lock_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    # The lock must never exist without its owner's id in it: a second caller that read an empty
    # lock would take it for a dead one and remove it. So the id is written to a private file
    # first, and linking that file into place is the one atomic step that takes the lock.
    mine = path.with_name(f"reflect.lock.{os.getpid()}.new")
    fd = os.open(mine, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        f.write(str(os.getpid()))
    try:
        for _ in range(2):
            try:
                os.link(mine, path)
                return True
            except FileExistsError:
                if lock_is_live():
                    return False
                try:
                    os.unlink(path)
                except OSError:
                    pass
        return False
    finally:
        try:
            os.unlink(mine)
        except OSError:
            pass


def hand_lock_to(pid: int) -> None:
    """Name the process that now owns the lock (the detached supervisor a hook started)."""
    tmp = lock_path().with_name(f"reflect.lock.{os.getpid()}.tmp")
    tmp.write_text(str(pid))
    os.replace(tmp, lock_path())


def release_lock() -> None:
    try:
        os.unlink(lock_path())
    except OSError:
        pass


# ── the hooks' one call ───────────────────────────────────────────────────
def check(event: str) -> dict | None:
    """Called by SessionStart and SessionEnd. Returns None when there is nothing to say, else
    {"started": n} when a run was started, or {"ask": n} when one is due in `ask` mode (told to
    the assistant at SessionStart only). Never raises."""
    if config.REFLECT == "off" or os.environ.get("MFL_REFLECT_RUNNING"):
        return None   # before touching the index: the default mode costs nothing
    try:
        if config.REFLECT not in ("ask", "auto"):
            return None
        st = load_state()
        if started_today(st):
            return None
        live = live_hashes()
        if live is None:
            return None
        if st is None:   # a first install: everything already in the store is the starting point
            save_state({"baseline": {k: h for k, (h, _) in live.items()}, "last_start": None, "last_result": None})
            return None
        n = len(changed(st["baseline"], live))
        if n < config.REFLECT_THRESHOLD or lock_is_live():
            return None
        if config.REFLECT == "ask":
            return {"ask": n} if event == "SessionStart" else None
        return {"started": n} if start_detached() else None
    except Exception:
        log.exception("reflect check failed")
        return None


def start_detached() -> bool:
    """Start a run in its own process and return at once. True when this caller started it."""
    if not take_lock():
        return False
    try:
        st = load_state() or {"baseline": {}}
        if started_today(st):   # another session started one, and it has already finished
            release_lock()
            return False
        save_state(st | {"last_start": now().isoformat(timespec="seconds"), "last_result": "running"})
        config.LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
        with open(config.LOG_PATH, "ab") as out:
            p = subprocess.Popen([sys.executable, "-I", str(MFL_BIN), "reflect", "--supervise"],
                                 stdin=subprocess.DEVNULL, stdout=out, stderr=out, start_new_session=True)
        hand_lock_to(p.pid)
        return True
    except Exception:
        try:   # today's start stays recorded, so a start that cannot be made is not retried all day
            save_state((load_state() or {"baseline": {}}) | {"last_result": "could not start"})
        finally:
            release_lock()
        raise


# ── the run ───────────────────────────────────────────────────────────────
def supervise(holds_lock: bool) -> int:
    """Run the reflection command and settle up after it: reindex, save the baseline if it
    succeeded, record how it ended, release the lock. `holds_lock` is True for the detached
    supervisor, whose lock and start the hook already recorded."""
    if not holds_lock:
        if not take_lock():
            print("mem-fusion: a self-reflection run is already going; nothing started.", file=sys.stderr)
            return 1
        save_state((load_state() or {"baseline": {}}) | {"last_start": now().isoformat(timespec="seconds"),
                                                         "last_result": "running"})
    result = "did not start"
    try:
        cmd = shlex.split(str(config.REFLECT_CMD))
        try:
            code = subprocess.run(cmd, env=os.environ | {"MFL_REFLECT_RUNNING": "1"},
                                  stdin=subprocess.DEVNULL).returncode
            result = "ok" if code == 0 else f"exit {code}"
        except OSError as e:
            code, result = 127, f"could not run {cmd[0] if cmd else 'the command'}: {type(e).__name__}"
        from . import hooks   # the index needs the venv; the supervisor is always inside it
        hooks.locked_index()
        st = load_state() or {"baseline": {}}
        if code == 0:   # after the reindex, so the run's own edits never count toward the next run
            live = live_hashes()
            if live is not None:
                st["baseline"] = {k: h for k, (h, _) in live.items()}
        save_state(st | {"last_result": result})
        log.info("reflect run ended: %s", result)
        return code
    finally:
        if (load_state() or {}).get("last_result") == "running":
            save_state((load_state() or {"baseline": {}}) | {"last_result": result})
        release_lock()


def status() -> dict:
    st, live = load_state(), live_hashes()
    keys = changed(st["baseline"], live) if st and live is not None else None
    return {"mode": config.REFLECT, "threshold": config.REFLECT_THRESHOLD,
            "count": None if keys is None else len(keys), "keys": keys or [],
            "last_start": (st or {}).get("last_start"), "last_result": (st or {}).get("last_result"),
            "running": lock_is_live(), "command": str(config.REFLECT_CMD)}
