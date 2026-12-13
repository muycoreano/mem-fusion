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
import os
import sqlite3
import time
from dataclasses import dataclass
from pathlib import Path

from . import config

SCHEMA = """
CREATE TABLE IF NOT EXISTS leases (
  resource TEXT PRIMARY KEY,
  holder   TEXT NOT NULL,      -- session id
  surface  TEXT NOT NULL DEFAULT 'code',
  node     TEXT NOT NULL DEFAULT 'home',
  token    INTEGER NOT NULL,
  expires  REAL NOT NULL,
  granted  REAL NOT NULL,
  note     TEXT NOT NULL DEFAULT '',
  step     TEXT NOT NULL DEFAULT ''   -- work:<slug>#<n> the lease was taken for, if any
);
CREATE INDEX IF NOT EXISTS leases_holder ON leases(holder);
CREATE TABLE IF NOT EXISTS tokens (resource TEXT PRIMARY KEY, n INTEGER NOT NULL);
"""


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


def connect(path: Path | None = None) -> sqlite3.Connection:
    path = path or config.COORD_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(str(path), timeout=5.0, isolation_level=None)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA journal_mode=WAL")
    con.execute("PRAGMA busy_timeout=5000")
    con.executescript(SCHEMA)
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass
    return con


def _lease(r) -> Lease:
    return Lease(**{k: r[k] for k in r.keys()})


# ── resources ─────────────────────────────────────────────────────────────
def norm(resource: str) -> str:
    """Canonical form: paths resolved (symlinks, `..`, `~`), so two spellings of one file match."""
    kind, _, rest = resource.partition(":")
    if kind == "path" and rest:
        dir_ = rest.endswith("/")
        p = os.path.realpath(os.path.expanduser(rest))
        return f"path:{p}/" if dir_ and p != "/" else f"path:{p}"
    return resource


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
    r = con.execute("SELECT * FROM leases WHERE resource=?", (norm(resource),)).fetchone()
    return _lease(r) if r else None


# ── changes (each one transaction) ────────────────────────────────────────
def acquire(con, resources: list[str], holder: str, *, note="", ttl=None, step="", surface="code",
            node=None, force=False) -> tuple[bool, list[Lease]]:
    """All-or-nothing. Returns (True, granted leases) or (False, the live leases that block).

    A resource already held by `holder` is renewed with its token unchanged. An expired lease
    of another session is taken over. With `force` (steal), live leases of others are taken too.
    """
    ttl = ttl or config.LEASE_TTL
    node = node or config.NODE
    res = sorted({norm(r) for r in resources})
    now = time.time()
    con.execute("BEGIN IMMEDIATE")
    try:
        blocking = []
        for r in res:
            for l in overlapping(con, r):
                if l.holder != holder and l.live and not force:
                    blocking.append(l)
        if blocking:
            con.execute("ROLLBACK")
            uniq = {l.resource: l for l in blocking}
            return False, list(uniq.values())
        granted = []
        for r in res:
            # an overlapping lease that isn't this exact resource is dropped: it is expired, ours, or stolen
            for l in overlapping(con, r):
                if l.resource != r:
                    con.execute("DELETE FROM leases WHERE resource=?", (l.resource,))
            cur = holder_of(con, r)
            if cur and cur.holder == holder and cur.live:
                token = cur.token
            else:
                con.execute("INSERT INTO tokens(resource, n) VALUES(?, 1) "
                            "ON CONFLICT(resource) DO UPDATE SET n = n + 1", (r,))
                token = con.execute("SELECT n FROM tokens WHERE resource=?", (r,)).fetchone()[0]
            con.execute("""INSERT INTO leases(resource, holder, surface, node, token, expires, granted, note, step)
                           VALUES(?,?,?,?,?,?,?,?,?)
                           ON CONFLICT(resource) DO UPDATE SET holder=excluded.holder, surface=excluded.surface,
                             node=excluded.node, token=excluded.token, expires=excluded.expires,
                             granted=excluded.granted, note=excluded.note, step=excluded.step""",
                        (r, holder, surface, node, token, now + ttl, now, note, step))
            granted.append(holder_of(con, r))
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


def release(con, holder: str, *, step: str | None = None, resources: list[str] | None = None) -> int:
    con.execute("BEGIN IMMEDIATE")
    if step is not None:
        n = con.execute("DELETE FROM leases WHERE holder=? AND step=?", (holder, step)).rowcount
    elif resources is not None:
        n = sum(con.execute("DELETE FROM leases WHERE holder=? AND resource=?", (holder, norm(r))).rowcount
                for r in resources)
    else:
        n = con.execute("DELETE FROM leases WHERE holder=?", (holder,)).rowcount
    con.execute("COMMIT")
    return n


def heartbeat(con, holder: str, ttl=None) -> int:
    """Renew the holder's leases, at most once a minute each (one cheap UPDATE)."""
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
    block = None
    for l in overlapping(con, r):
        if l.holder != holder and l.live:
            block = l
            break
    if block is None:
        now = time.time()
        con.execute("UPDATE leases SET expires=? WHERE holder=? AND expires <= ?",
                    (now + config.LEASE_TTL, holder, now))
    return block


def prune(con, older_than_days=1.0) -> int:
    """Drop leases that expired long ago (dead sessions)."""
    return con.execute("DELETE FROM leases WHERE expires < ?", (time.time() - older_than_days * 86400,)).rowcount
