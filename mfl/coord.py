"""Leases for concurrent sessions (docs/design/memory-replica.md §5).

A lease is an exclusive write claim on a resource, held by one session until it expires,
is released, or is taken. Each grant raises the resource's fencing token, so a session
whose lease was re-granted to another can be told apart from the current holder.

Standard library only, and no import of the index or embedder: the PreToolUse guard
imports this module alone and must answer in a few milliseconds.

Resources are strings: `work:<slug>#<step>`, `path:<absolute path>` (a trailing `/`
covers everything below it), `artifact:<id>` or `artifact:<id>#<doc>`, `memory:<name>`,
or any `res:<string>`. Two resources conflict when one covers the other.
"""
import contextlib
import fcntl
import os
import sqlite3
import time
import unicodedata
from dataclasses import dataclass
from pathlib import Path

from . import config

SCHEMA = """
CREATE TABLE IF NOT EXISTS leases (
  resource TEXT NOT NULL,
  holder   TEXT NOT NULL,      -- session id
  surface  TEXT NOT NULL DEFAULT 'code',
  node     TEXT NOT NULL DEFAULT 'home',
  token    INTEGER NOT NULL,
  expires  REAL NOT NULL,
  granted  REAL NOT NULL,
  note     TEXT NOT NULL DEFAULT '',
  step     TEXT NOT NULL DEFAULT '',  -- work:<slug>#<n> the lease was taken for, if any
  PRIMARY KEY (resource, step)        -- one session may hold a resource for several of its steps
);
CREATE INDEX IF NOT EXISTS leases_holder ON leases(holder);
CREATE TABLE IF NOT EXISTS tokens (resource TEXT PRIMARY KEY, n INTEGER NOT NULL);
"""
SCHEMA_VERSION = 2   # leases are short-lived, so a schema change drops them; tokens are kept


@dataclass
class Lease:
    resource: str
    holder: str
    surface: str
    node: str
    token: int
    expires: float
    granted: float
    note: str
    step: str

    @property
    def live(self) -> bool:
        return self.expires > time.time()

    def who(self) -> str:
        return f"session {self.holder[:8]} ({self.surface}@{self.node})"

    def until(self) -> str:
        return time.strftime("%H:%M", time.localtime(self.expires))


@contextlib.contextmanager
def file_lock(path: Path, wait: float):
    """Hold an exclusive lock on `path` across processes, waiting at most `wait` seconds for it.

    Raises TimeoutError when another process still holds it. The wait is always bounded: a
    process suspended while holding a lock must not hold a hook past its time limit, or every
    other session's command for good.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(path, os.O_RDWR | os.O_CREAT, 0o600)
    try:
        give_up = time.monotonic() + wait
        while True:
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if time.monotonic() >= give_up:
                    raise TimeoutError(f"{path.name} is held by another process") from None
                time.sleep(0.001)   # measured against a blocking lock with 12 contending processes: under 1% slower
        yield
    finally:
        os.close(fd)   # closing drops the lock


def connect(path: Path | None = None, busy_ms: int = 5000) -> sqlite3.Connection:
    """`busy_ms` is how long to wait for another writer; the guard passes a short one and fails open."""
    path = path or config.COORD_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(str(path), timeout=busy_ms / 1000, isolation_level=None)
    con.row_factory = sqlite3.Row
    con.execute(f"PRAGMA busy_timeout={int(busy_ms)}")
    if con.execute("PRAGMA user_version").fetchone()[0] != SCHEMA_VERSION:
        con.execute("PRAGMA journal_mode=WAL")
        con.execute("BEGIN IMMEDIATE")
        if con.execute("PRAGMA user_version").fetchone()[0] != SCHEMA_VERSION:
            con.execute("DROP TABLE IF EXISTS leases")
            for stmt in SCHEMA.split(";"):
                if stmt.strip():
                    con.execute(stmt)
            con.execute(f"PRAGMA user_version={SCHEMA_VERSION}")
        con.execute("COMMIT")
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass
    return con


def _lease(r) -> Lease:
    return Lease(**{k: r[k] for k in r.keys()})


# ── resources ─────────────────────────────────────────────────────────────
def norm(resource: str) -> str:
    """Canonical form: paths resolved (symlinks, `..`, `~`), so two spellings of one file match.

    An existing directory always gets the trailing `/`, so naming a folder covers what is in it.
    """
    kind, _, rest = resource.partition(":")
    if kind == "path" and rest:
        p = os.path.realpath(os.path.expanduser(rest))
        dir_ = rest.endswith("/") or os.path.isdir(p)
        if _folds_case(p):   # macOS default: `Model.py` and `model.py` are one file
            p = unicodedata.normalize("NFC", p).casefold()
        return f"path:{p}/" if dir_ and p != "/" else f"path:{p}"
    return resource


_FOLDS: dict[int, bool] = {}


def _folds_case(p: str) -> bool:
    """Is the volume holding `p` case-insensitive? Asked of the nearest existing folder, once per volume."""
    d = p
    while d != "/" and not os.path.isdir(d):
        d = os.path.dirname(d)
    try:
        dev = os.stat(d).st_dev
        if dev not in _FOLDS:
            probe = d
            while probe != "/" and os.path.basename(probe).swapcase() == os.path.basename(probe):
                probe = os.path.dirname(probe)   # need a name with a letter in it
            alt = os.path.join(os.path.dirname(probe), os.path.basename(probe).swapcase())
            _FOLDS[dev] = probe != "/" and os.path.exists(alt) and os.path.samefile(probe, alt)
        return _FOLDS[dev]
    except OSError:
        return False


def covers(a: str, b: str) -> bool:
    """Do two resources overlap? Equal, a directory and a path under it, or a whole artifact and one of its docs."""
    if a == b:
        return True
    for x, y in ((a, b), (b, a)):
        if x.startswith("path:") and x.endswith("/") and y.startswith(x):
            return True
        if x.startswith("artifact:") and "#" not in x and y.startswith(x + "#"):
            return True
    return False


# ── queries ───────────────────────────────────────────────────────────────
def any_leases(con) -> bool:
    return con.execute("SELECT 1 FROM leases LIMIT 1").fetchone() is not None


def all_leases(con, live_only=True) -> list[Lease]:
    rows = con.execute("SELECT * FROM leases ORDER BY granted").fetchall()
    out = [_lease(r) for r in rows]
    return [l for l in out if l.live] if live_only else out


def overlapping(con, resource: str) -> list[Lease]:
    """Leases (live or expired) that overlap `resource`. Few rows: a scan is fine."""
    return [l for l in all_leases(con, live_only=False) if covers(l.resource, resource)]


def holder_of(con, resource: str) -> Lease | None:
    """The lease on exactly this resource (all its rows belong to one session; the freshest is returned)."""
    r = con.execute("SELECT * FROM leases WHERE resource=? ORDER BY expires DESC LIMIT 1",
                    (norm(resource),)).fetchone()
    return _lease(r) if r else None


# ── changes (each one transaction) ────────────────────────────────────────
def acquire(con, resources: list[str], holder: str, *, note="", ttl=None, step="", surface="code",
            node=None, force=False) -> tuple[bool, list[Lease]]:
    """All-or-nothing. Returns (True, granted leases) or (False, the live leases that block).

    A resource already held by `holder` keeps its token, whether the lease is live or lapsed
    (nobody took it in between). A lapsed lease of another session is taken over and the token
    raised. With `force` (steal), live leases of others are taken too. The holder's other leases
    are never dropped, so claiming a second step can't release what the first still needs.
    """
    ttl = ttl or config.LEASE_TTL
    node = node or config.NODE
    res = sorted({norm(r) for r in resources})
    now = time.time()
    con.execute("BEGIN IMMEDIATE")
    try:
        rows = all_leases(con, live_only=False)
        over = {r: [l for l in rows if covers(l.resource, r)] for r in res}
        if not force:
            blocking = {(l.resource, l.step): l for r in res for l in over[r] if l.holder != holder and l.live}
            if blocking:
                con.execute("ROLLBACK")
                return False, list(blocking.values())
        if step:   # whatever another session still has under this step is lapsed or being stolen
            con.execute("DELETE FROM leases WHERE step=? AND holder!=?", (step, holder))
        for r in res:
            for l in over[r]:
                if l.holder != holder:
                    con.execute("DELETE FROM leases WHERE resource=? AND step=?", (l.resource, l.step))
            mine = [l for l in over[r] if l.holder == holder and l.resource == r]
            if mine:
                token = mine[0].token
            else:
                con.execute("INSERT INTO tokens(resource, n) VALUES(?, 1) "
                            "ON CONFLICT(resource) DO UPDATE SET n = n + 1", (r,))
                token = con.execute("SELECT n FROM tokens WHERE resource=?", (r,)).fetchone()[0]
            con.execute("""INSERT INTO leases(resource, holder, surface, node, token, expires, granted, note, step)
                           VALUES(?,?,?,?,?,?,?,?,?)
                           ON CONFLICT(resource, step) DO UPDATE SET holder=excluded.holder,
                             surface=excluded.surface, node=excluded.node, token=excluded.token,
                             expires=excluded.expires, granted=excluded.granted, note=excluded.note""",
                        (r, holder, surface, node, token, now + ttl, now, note, step))
        granted = [_lease(x) for x in con.execute(
            "SELECT * FROM leases WHERE holder=? AND step=? ORDER BY resource", (holder, step))
            if x["resource"] in res]
        con.execute("COMMIT")
        return True, granted
    except Exception:
        con.execute("ROLLBACK")
        raise


def holds(con, holder: str, resource: str, token: int | None = None) -> bool:
    """Is `holder` the current grantee of `resource` (and, if given, at this token)?

    An expired lease still counts when nobody has taken it since: the token proves no one did.
    """
    l = holder_of(con, norm(resource))
    return bool(l and l.holder == holder and (token is None or l.token == token))


def steps_of(con, holder: str) -> list[str]:
    return [r[0] for r in con.execute("SELECT DISTINCT step FROM leases WHERE holder=? AND step!=''", (holder,))]


def release(con, holder: str, *, step: str | None = None, resources: list[str] | None = None) -> int:
    con.execute("BEGIN IMMEDIATE")
    try:
        if step is not None:
            n = con.execute("DELETE FROM leases WHERE holder=? AND step=?", (holder, step)).rowcount
        elif resources is not None:
            n = sum(con.execute("DELETE FROM leases WHERE holder=? AND resource=?", (holder, norm(r))).rowcount
                    for r in resources)
        else:
            n = con.execute("DELETE FROM leases WHERE holder=?", (holder,)).rowcount
        con.execute("COMMIT")
        return n
    except Exception:
        con.execute("ROLLBACK")
        raise


def heartbeat(con, holder: str, ttl=None) -> int:
    """Renew the holder's leases, at most once a minute each (one cheap UPDATE).

    This also revives the holder's lapsed leases: a lapsed row still present means no other
    session took it (a takeover deletes it), so coming back after an idle spell resumes the claim.
    """
    ttl = ttl or config.LEASE_TTL
    now = time.time()
    return con.execute("UPDATE leases SET expires=? WHERE holder=? AND expires < ?",
                       (now + ttl, holder, now + ttl - config.HEARTBEAT_EVERY)).rowcount


def guard(con, holder: str, resource: str) -> Lease | None:
    """For a write by `holder` to `resource`: the live lease of another session that blocks it, or None.

    The holder's own expired lease on it is revived (coming back after an idle spell), unless
    another session has taken it since, in which case that session's live lease is returned.
    """
    r = norm(resource)
    heartbeat(con, holder)
    for l in overlapping(con, r):
        if l.holder != holder and l.live:
            return l
    return None


def prune(con, older_than_days=1.0) -> int:
    """Drop leases that expired long ago (dead sessions)."""
    return con.execute("DELETE FROM leases WHERE expires < ?", (time.time() - older_than_days * 86400,)).rowcount
