"""Workstreams: work that spans sessions, as a memory file with a step checklist
(docs/design/memory-replica.md §5.2).

    ---
    name: report-tax
    description: Add tax projections to a model and its dashboard
    metadata:
      type: project
      as_of: 2026-12-12
    work: open
    ---
    Goal: ...
    Resources: path:/repo/model.py, artifact:abc

    ## Steps
    - [x] 1. Tax fields in the model
      - done: 2026-12-12 by s-7f3a@home: parity test passes
    - [ ] 2. Port them into the page
      - needs: 1
      - touches: artifact:abc#files/index.html
      - claimed: 2026-12-13 14:02 by 3c1d9e2a@home

Only this module edits the step lines. Every change (read the file, change the lease,
write the file) runs under one machine-wide file lock, so two sessions can't interleave and
lose each other's update. Files are replaced atomically, and only if unchanged since they
were read, which catches an edit made outside this module. Text between steps is kept.
"""
import contextlib
import os
import re
import sqlite3
import tempfile
import time
from dataclasses import dataclass, field
from pathlib import Path

from . import config, coord
from .sources import FM_RE, _frontmatter, content_hash

STEP_RE = re.compile(r"^- \[( |x|X|!)\] (\d+)\. (.+?)\s*$")
SUB_RE = re.compile(r"^\s{2,}- (needs|touches|done|claimed|blocked|note): ?(.*?)\s*$")
SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,63}$")
# The `work` key, at the top level of the frontmatter (where `new` writes it) or indented under
# `metadata:` (where Claude Code's own memory writer moves it when it rewrites the file).
WORK_RE = re.compile(r"(?m)^([ \t]*work:[ \t]*)(open|closed)[ \t]*$")
STATE = {" ": "open", "x": "done", "X": "done", "!": "blocked"}
MARK = {"open": " ", "done": "x", "blocked": "!"}


class WorkError(Exception):
    pass


@dataclass
class Step:
    n: int
    do: str
    state: str = "open"
    needs: list[int] = field(default_factory=list)
    touches: list[str] = field(default_factory=list)
    done: str = ""
    claimed: str = ""
    blocked: str = ""
    note: str = ""
    extra: list[str] = field(default_factory=list)   # other lines under the step, kept as written

    def lines(self) -> list[str]:
        out = [f"- [{MARK[self.state]}] {self.n}. {self.do}"]
        if self.needs:
            out.append(f"  - needs: {', '.join(str(x) for x in self.needs)}")
        if self.touches:
            out.append(f"  - touches: {', '.join(self.touches)}")
        for k in ("claimed", "blocked", "note", "done"):
            if getattr(self, k):
                out.append(f"  - {k}: {getattr(self, k)}")
        return out + self.extra


@dataclass
class Workstream:
    slug: str
    path: Path
    status: str                 # open | closed
    description: str
    resources: list[str]
    steps: list[Step]
    text: str                   # the file as read, for compare-and-swap
    head: list[str]             # lines before the first step
    tail: list[str]             # lines after the last step

    def step(self, n: int) -> Step:
        for s in self.steps:
            if s.n == n:
                return s
        raise WorkError(f"{self.slug} has no step {n}")

    def resources_for(self, s: Step) -> list[str]:
        return [f"work:{self.slug}#{s.n}", *(coord.norm(r) for r in (*self.resources, *s.touches))]

    def next_open(self) -> Step | None:
        done = {s.n for s in self.steps if s.state == "done"}
        for s in self.steps:
            if s.state == "open" and all(x in done for x in s.needs):
                return s
        return None

    def render(self) -> str:
        body = [ln for s in self.steps for ln in s.lines()]
        text = "\n".join(self.head + body + self.tail)
        if self.steps and all(s.state == "done" for s in self.steps):
            text = _close(text)
        return text.rstrip("\n") + "\n"


def _status(fm: dict) -> str:
    """The workstream's status from parsed frontmatter: the top-level key, else the one under metadata."""
    meta = fm.get("metadata") if isinstance(fm.get("metadata"), dict) else {}
    for v in (fm.get("work"), meta.get("work")):
        if isinstance(v, str) and v:
            return v
    return ""


def _close(text: str) -> str:
    """Write `closed` on the frontmatter line the status was read from, leaving its place and indent."""
    m = FM_RE.match(text)
    if not m:
        return text
    keys = [k for k in WORK_RE.finditer(text, m.start(1), m.end(1)) if k.group(2) == "open"]
    keys.sort(key=lambda k: k.group(1)[0].isspace())      # the top-level key is the one parse reads first
    if not keys:
        return text
    return text[:keys[0].start(2)] + "closed" + text[keys[0].end(2):]


def _split(v: str) -> list[str]:
    return [x.strip() for x in v.split(",") if x.strip()]


def path_for(slug: str) -> Path:
    if not SLUG_RE.match(slug):
        raise WorkError(f"bad workstream name {slug!r}: use a-z, 0-9 and hyphens")
    return config.MEMORY_DIR / f"{slug}.md"


def parse(path: Path) -> Workstream | None:
    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        return None
    fm, _ = _frontmatter(text)
    status = _status(fm)
    if status not in ("open", "closed"):
        return None
    lines = text.rstrip("\n").split("\n")
    resources, steps, cur = [], [], None
    first = last = None
    extra: list[tuple[int, Step, str]] = []
    for i, ln in enumerate(lines):
        m = STEP_RE.match(ln)
        if m:
            cur = Step(n=int(m.group(2)), do=m.group(3), state=STATE[m.group(1)])
            if any(s.n == cur.n for s in steps):
                raise WorkError(f"{path.name} has two steps numbered {cur.n}; renumber one")
            steps.append(cur)
            first = i if first is None else first
            last = i
            continue
        sm = SUB_RE.match(ln) if cur else None
        if sm:
            k, v = sm.group(1), sm.group(2)
            if k == "needs":
                cur.needs = [int(x) for x in re.findall(r"\d+", v)]
            elif k == "touches":
                cur.touches = _split(v)   # kept as written; normalized when claimed
            else:
                setattr(cur, k, v)
            last = i
            continue
        if steps:
            if ln.strip() and not ln[0].isspace():
                cur = None                # unindented text ends the step's own lines
            extra.append((i, steps[-1], ln))
        if ln.startswith("Resources:") and not steps:
            resources = _split(ln.partition(":")[2])
    if first is None:
        head, tail = lines, []
    else:
        head, tail = lines[:first], lines[last + 1:]
        for i, st, ln in extra:           # lines between steps stay with the step above them
            if i < last:
                st.extra.append(ln)
    return Workstream(slug=path.stem, path=path, status=status, description=fm.get("description", ""),
                      resources=resources, steps=steps, text=text, head=head, tail=tail)


def load(slug: str) -> Workstream:
    ws = parse(path_for(slug))
    if ws is None:
        raise WorkError(f"no workstream {slug!r} in {config.MEMORY_DIR}")
    return ws


SEEN_SCHEMA = """CREATE TABLE IF NOT EXISTS work_seen (
  path TEXT PRIMARY KEY, mtime_ns INTEGER NOT NULL, size INTEGER NOT NULL, open INTEGER NOT NULL)"""


def _marks(path: str) -> list[str]:
    """The `work:` values in the first 2 KB of a file: what marks it as a workstream."""
    try:
        with open(path, encoding="utf-8") as f:
            return [k.group(2) for k in WORK_RE.finditer(f.read(2048))]
    except (OSError, UnicodeDecodeError):
        return []


def _marked_open(path: str) -> bool:
    """Might this file be an open workstream? Reads the first 2 KB only; `parse` decides."""
    return "open" in _marks(path)


def is_workstream(path: str) -> bool:
    """Is this memory file a workstream, open or closed?"""
    return bool(_marks(path))


def _open_paths(con) -> list[str]:
    """Memory files marked as open workstreams.

    Listing the folder costs one stat per file; opening every file does not scale, and this runs
    at every SessionStart. So coord.db remembers, per file, its mtime, size and whether it was
    marked open, and only new or changed files are read. The files stay the truth: the record is
    checked against the folder on every call, and without a usable one every file is read.
    """
    try:
        with os.scandir(config.MEMORY_DIR) as it:
            now = {e.path: (st.st_mtime_ns, st.st_size) for e in it
                   if e.name.endswith(".md") and e.name != "MEMORY.md" and e.is_file()
                   for st in (e.stat(),)}
    except OSError:
        return []
    seen = {}
    if con is not None:
        try:
            con.execute(SEEN_SCHEMA)
            seen = {r[0]: (r[1], r[2], r[3]) for r in con.execute("SELECT path, mtime_ns, size, open FROM work_seen")}
        except sqlite3.Error:
            con = None                    # no usable record: read everything, remember nothing
    out, changed = [], []
    for path, (mtime_ns, size) in now.items():
        old = seen.get(path)
        if old and old[:2] == (mtime_ns, size):
            is_open = bool(old[2])
        else:
            is_open = _marked_open(path)
            changed.append((path, mtime_ns, size, int(is_open)))
        if is_open:
            out.append(path)
    gone = [(p,) for p in seen if p not in now]
    if con is not None and (changed or gone) and not con.in_transaction:   # never inside a caller's transaction
        try:
            con.execute("BEGIN IMMEDIATE")
            con.executemany("INSERT INTO work_seen(path, mtime_ns, size, open) VALUES(?,?,?,?) ON CONFLICT(path) "
                            "DO UPDATE SET mtime_ns=excluded.mtime_ns, size=excluded.size, open=excluded.open", changed)
            con.executemany("DELETE FROM work_seen WHERE path=?", gone)
            con.execute("COMMIT")
        except sqlite3.Error:             # busy or read-only: the next call reads those files again
            with contextlib.suppress(sqlite3.Error):
                con.execute("ROLLBACK")
    return out


def all_open(con=None) -> list[Workstream]:
    """Open workstreams, most recently changed first. `con` (coord.db) makes repeat calls cheap."""
    out = []
    for path in _open_paths(con):
        try:
            ws = parse(Path(path))
        except WorkError:
            continue                      # a malformed workstream shows up in `mfl work ls <name>`
        if ws and ws.status == "open":
            out.append(ws)
    def mtime(w):
        try:
            return w.path.stat().st_mtime
        except OSError:
            return 0.0
    out.sort(key=mtime, reverse=True)
    return out


LOCK_WAIT = 5.0       # seconds a command waits for another session's update to finish
LOCK_WAIT_END = 1.0   # SessionEnd has 5 s in all, and must still release its leases afterwards


class Busy(WorkError):
    """The workstream lock is held by another process and did not come free in time."""


@contextlib.contextmanager
def _locked(wait: float | None = None):
    """One writer at a time across processes, for read-change-write of a workstream and its leases."""
    with contextlib.ExitStack() as held:
        try:
            held.enter_context(coord.file_lock(config.COORD_PATH.with_suffix(".lock"),
                                               LOCK_WAIT if wait is None else wait))
        except TimeoutError:
            raise Busy("another session is updating workstreams; try again") from None
        yield


def _one(v: str) -> str:
    """One line: a value written under a step can't start a new line (and so can't forge a step)."""
    return " ".join(str(v).split())


def _write(ws: Workstream, text: str) -> None:
    """Replace the file atomically, only if nobody changed it since it was read (compare-and-swap)."""
    try:
        now = ws.path.read_text(encoding="utf-8")
    except OSError:
        now = None
    if now is None or content_hash(now) != content_hash(ws.text):
        raise WorkError(f"{ws.path.name} changed since it was read; run the command again")
    fd, tmp = tempfile.mkstemp(dir=ws.path.parent, prefix=f".{ws.slug}.", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(text)
        os.chmod(tmp, ws.path.stat().st_mode & 0o777)   # mkstemp makes 0600; keep the file's own mode
        os.replace(tmp, ws.path)
    except BaseException:
        with contextlib.suppress(OSError):
            os.unlink(tmp)
        raise
    ws.text = text


def _stamp() -> str:
    return time.strftime("%Y-%m-%d %H:%M")


def _who(sid: str) -> str:
    return f"{sid[:8]}@{config.NODE}"


# ── commands ──────────────────────────────────────────────────────────────
def new(slug: str, goal: str, steps: list[str], resources: list[str] = (), *, parallel=False) -> Path:
    """Create a workstream. Exclusive create: an existing memory of that name is never overwritten.

    Steps run in order (each needs the one before) unless `parallel`, where none depends on
    another and several sessions can each take one at once.
    """
    p = path_for(slug)
    p.parent.mkdir(parents=True, exist_ok=True)
    if not steps:
        raise WorkError("a workstream needs at least one step")
    steps = [_one(x) for x in steps]
    if not all(steps) or not goal.strip():
        raise WorkError("the goal and every step need some text")
    desc = goal.strip().splitlines()[0][:150]
    lines = ["---", f"name: {slug}", f"description: {desc}", "metadata:", "  type: project",
             f"  as_of: {time.strftime('%Y-%m-%d')}", "work: open", "---", f"Goal: {goal.strip()}"]
    if resources:
        lines.append(f"Resources: {', '.join(_one(r) for r in resources)}")   # as written; normalized when claimed
    lines += ["", "## Steps"]
    for i, s in enumerate(steps, 1):
        lines.append(f"- [ ] {i}. {s}")
        if i > 1 and not parallel:
            lines.append(f"  - needs: {i - 1}")
    try:
        fd = os.open(p, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o644)
    except FileExistsError:
        raise WorkError(f"a memory named {slug!r} already exists; update it instead") from None
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    return p


def claim(con, slug: str, sid: str, n: int | None = None, *, note="", force=False, surface="code"):
    """Claim step `n` (or the next open one) with all its resources. Returns (step, leases).

    `force` takes the step from a session that holds it; it never skips a step's `needs`.
    """
    with _locked():
        ws = load(slug)
        if ws.status != "open":
            raise WorkError(f"{slug} is closed")
        s = ws.step(n) if n is not None else ws.next_open()
        if s is None:
            states = ", ".join(f"{x.n}:{x.state}" for x in ws.steps)
            raise WorkError(f"{slug}: no step is ready ({states})")
        if s.state == "done":
            raise WorkError(f"{slug} step {s.n} is already done: {s.done}")
        missing = [x for x in s.needs if ws.step(x).state != "done"]
        if missing:
            raise WorkError(f"{slug} step {s.n} needs step(s) {', '.join(map(str, missing))} done first")
        tag = f"work:{slug}#{s.n}"
        had = coord.holds(con, sid, tag)
        ok, leases = coord.acquire(con, ws.resources_for(s), sid, note=_one(note) or s.do[:80],
                                   step=tag, force=force, surface=surface)
        if not ok:
            raise WorkError(blocked_text(leases))
        if s.state == "blocked":
            s.state, s.blocked = "open", ""
        s.claimed = f"{_stamp()} by {_who(sid)}"
        try:
            _write(ws, ws.render())
        except Exception:
            if not had:   # all-or-nothing: no new lease without the file; a claim already held stays
                coord.release(con, sid, step=tag)
            raise
        return s, leases


def done(con, slug: str, n: int, sid: str, result: str, token: int | None = None) -> Step:
    with _locked():
        ws = load(slug)
        s = ws.step(n)
        tag = f"work:{slug}#{n}"
        if not coord.holds(con, sid, tag, token):
            cur = coord.holder_of(con, tag)
            who = f"; it is now held by {cur.who()}" if cur and cur.holder != sid else "; claim it first"
            raise WorkError(f"this session does not hold {slug} step {n}{who}")
        s.state, s.claimed, s.blocked = "done", "", ""
        s.done = f"{time.strftime('%Y-%m-%d')} by {_who(sid)}: {_one(result)}"
        _write(ws, ws.render())
        coord.release(con, sid, step=tag)
        return s


def release(con, slug: str, n: int, sid: str, note: str = "", *, block=False) -> Step:
    with _locked():
        ws = load(slug)
        s = ws.step(n)
        tag = f"work:{slug}#{n}"
        cur = coord.holder_of(con, tag)
        if cur and cur.holder != sid and cur.live:
            raise WorkError(f"{slug} step {n} is held by {cur.who()}, not this session")
        if s.state == "done":
            raise WorkError(f"{slug} step {n} is already done")
        s.claimed = ""
        if block:
            s.state, s.blocked = "blocked", _one(note) or "blocked"
        elif note.strip():
            s.note = f"{time.strftime('%Y-%m-%d')} {_who(sid)}: {_one(note)}"
        _write(ws, ws.render())
        coord.release(con, sid, step=tag)
        return s


def unclaim_all(con, sid: str) -> int:
    """Session end: clear this session's `claimed:` lines, so no memory says a gone session holds a step."""
    n = 0
    for tag in coord.steps_of(con, sid):
        slug, _, num = tag.removeprefix("work:").partition("#")
        try:
            with _locked(LOCK_WAIT_END):
                ws = load(slug)
                s = ws.step(int(num))
                if s.claimed.endswith(f"by {_who(sid)}"):
                    s.claimed = ""
                    _write(ws, ws.render())
                    n += 1
        except Busy:
            break                         # a stuck holder: don't wait once per step; the leases still go
        except (WorkError, ValueError, OSError):
            continue
    return n


def blocked_text(leases) -> str:
    parts = []
    for l in leases:
        parts.append(f"{l.resource} is held by {l.who()} until {l.until()}" + (f", '{l.note}'" if l.note else ""))
    return "; ".join(parts)


# ── board ─────────────────────────────────────────────────────────────────
def board_line(con, ws: Workstream, sid: str | None = None) -> str:
    leases = {l.step: l for l in coord.all_leases(con) if l.step}
    bits = []
    for s in ws.steps:
        l = leases.get(f"work:{ws.slug}#{s.n}")
        if s.state == "done":
            continue
        if l:
            mine = sid and l.holder == sid
            bits.append(f"step {s.n} held by {'this session' if mine else l.who()} until {l.until()}"
                        + (f", '{l.note}'" if l.note and not mine else ""))
        elif s.state == "blocked":
            bits.append(f"step {s.n} blocked: {s.blocked}")
        else:
            ready = all(ws.step(x).state == "done" for x in s.needs)
            bits.append(f"step {s.n} {'open' if ready else 'waiting'}: {s.do[:70]}")
    n_done = sum(s.state == "done" for s in ws.steps)
    return f"{ws.slug} ({n_done}/{len(ws.steps)} done): " + "; ".join(bits)


def board(con, sid: str | None = None, limit: int | None = None) -> list[str]:
    limit = config.BOARD_MAX if limit is None else limit
    return [board_line(con, ws, sid) for ws in all_open(con)[:limit]]
