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

Only this module edits the step lines, and only inside a coord transaction, so two
sessions can't interleave. Files are replaced atomically and only if unchanged since read.
"""
import os
import re
import tempfile
import time
from dataclasses import dataclass, field
from pathlib import Path

from . import config, coord
from .sources import _frontmatter, content_hash

STEP_RE = re.compile(r"^- \[( |x|X|!)\] (\d+)\. (.+?)\s*$")
SUB_RE = re.compile(r"^\s{2,}- (needs|touches|done|claimed|blocked|note): ?(.*?)\s*$")
SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,63}$")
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

    def lines(self) -> list[str]:
        out = [f"- [{MARK[self.state]}] {self.n}. {self.do}"]
        if self.needs:
            out.append(f"  - needs: {', '.join(str(x) for x in self.needs)}")
        if self.touches:
            out.append(f"  - touches: {', '.join(self.touches)}")
        for k in ("claimed", "blocked", "note", "done"):
            if getattr(self, k):
                out.append(f"  - {k}: {getattr(self, k)}")
        return out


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
            text = re.sub(r"(?m)^work: open\s*$", "work: closed", text, count=1)
        return text.rstrip("\n") + "\n"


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
    status = fm.get("work") if isinstance(fm.get("work"), str) else ""
    if status not in ("open", "closed"):
        return None
    lines = text.rstrip("\n").split("\n")
    resources, steps, head, tail, cur = [], [], [], [], None
    first = last = None
    for i, ln in enumerate(lines):
        m = STEP_RE.match(ln)
        if m:
            cur = Step(n=int(m.group(2)), do=m.group(3), state=STATE[m.group(1)])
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
            cur = None
        if ln.startswith("Resources:"):
            resources = _split(ln.partition(":")[2])
    if first is None:
        head, tail = lines, []
    else:
        head, tail = lines[:first], lines[last + 1:]
    return Workstream(slug=path.stem, path=path, status=status, description=fm.get("description", ""),
                      resources=resources, steps=steps, text=text, head=head, tail=tail)


def load(slug: str) -> Workstream:
    ws = parse(path_for(slug))
    if ws is None:
        raise WorkError(f"no workstream {slug!r} in {config.MEMORY_DIR}")
    return ws


def all_open() -> list[Workstream]:
    if not config.MEMORY_DIR.exists():
        return []
    out = []
    for p in config.MEMORY_DIR.glob("*.md"):
        if p.name == "MEMORY.md":
            continue
        try:
            with open(p, encoding="utf-8") as f:
                headtxt = f.read(2048)
        except OSError:
            continue
        if not re.search(r"(?m)^work: open\s*$", headtxt):
            continue
        ws = parse(p)
        if ws and ws.status == "open":
            out.append(ws)
    out.sort(key=lambda w: w.path.stat().st_mtime, reverse=True)
    return out


def _write(ws: Workstream, text: str) -> None:
    """Replace the file atomically, only if nobody changed it since it was read (compare-and-swap)."""
    try:
        now = ws.path.read_text(encoding="utf-8")
    except OSError:
        now = None
    if now is None or content_hash(now) != content_hash(ws.text):
        raise WorkError(f"{ws.path.name} changed since it was read; run the command again")
    fd, tmp = tempfile.mkstemp(dir=ws.path.parent, prefix=f".{ws.slug}.", suffix=".tmp")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(text)
    os.replace(tmp, ws.path)


def _stamp() -> str:
    return time.strftime("%Y-%m-%d %H:%M")


def _who(sid: str) -> str:
    return f"{sid[:8]}@{config.NODE}"


# ── commands ──────────────────────────────────────────────────────────────
def new(slug: str, goal: str, steps: list[str], resources: list[str] = ()) -> Path:
    """Create a workstream. Exclusive create: an existing memory of that name is never overwritten."""
    p = path_for(slug)
    p.parent.mkdir(parents=True, exist_ok=True)
    if not steps:
        raise WorkError("a workstream needs at least one step")
    desc = goal.strip().splitlines()[0][:150]
    lines = ["---", f"name: {slug}", f"description: {desc}", "metadata:", "  type: project",
             f"  as_of: {time.strftime('%Y-%m-%d')}", "work: open", "---", f"Goal: {goal.strip()}"]
    if resources:
        lines.append(f"Resources: {', '.join(coord.norm(r) for r in resources)}")
    lines += ["", "## Steps"]
    for i, s in enumerate(steps, 1):
        lines.append(f"- [ ] {i}. {s.strip()}")
        if i > 1:
            lines.append(f"  - needs: {i - 1}")
    try:
        fd = os.open(p, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o644)
    except FileExistsError:
        raise WorkError(f"a memory named {slug!r} already exists; update it instead") from None
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    return p


def claim(con, slug: str, sid: str, n: int | None = None, *, note="", force=False, surface="code"):
    """Claim step `n` (or the next open one) with all its resources. Returns (step, leases)."""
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
    if missing and not force:
        raise WorkError(f"{slug} step {s.n} needs step(s) {', '.join(map(str, missing))} done first")
    ok, leases = coord.acquire(con, ws.resources_for(s), sid, note=note or s.do[:80],
                               step=f"work:{slug}#{s.n}", force=force, surface=surface)
    if not ok:
        raise WorkError(blocked_text(leases))
    if s.state == "blocked":
        s.state, s.blocked = "open", ""
    s.claimed = f"{_stamp()} by {_who(sid)}"
    try:
        _write(ws, ws.render())
    except Exception:
        coord.release(con, sid, step=f"work:{slug}#{s.n}")   # all-or-nothing: no lease without the file
        raise
    return s, leases


def done(con, slug: str, n: int, sid: str, result: str, token: int | None = None) -> Step:
    ws = load(slug)
    s = ws.step(n)
    if not coord.holds(con, sid, f"work:{slug}#{n}", token):
        cur = coord.holder_of(con, f"work:{slug}#{n}")
        who = f"; it is now held by {cur.who()}" if cur and cur.holder != sid else "; claim it first"
        raise WorkError(f"this session does not hold {slug} step {n}{who}")
    s.state, s.claimed, s.blocked = "done", "", ""
    s.done = f"{time.strftime('%Y-%m-%d')} by {_who(sid)}: {result.strip()}"
    _write(ws, ws.render())
    coord.release(con, sid, step=f"work:{slug}#{n}")
    return s


def release(con, slug: str, n: int, sid: str, note: str = "", *, block=False) -> Step:
    ws = load(slug)
    s = ws.step(n)
    cur = coord.holder_of(con, f"work:{slug}#{n}")
    if cur and cur.holder != sid and cur.live:
        raise WorkError(f"{slug} step {n} is held by {cur.who()}, not this session")
    s.claimed = ""
    if block:
        s.state, s.blocked = "blocked", note.strip() or "blocked"
    elif note.strip():
        s.note = f"{time.strftime('%Y-%m-%d')} {_who(sid)}: {note.strip()}"
    _write(ws, ws.render())
    coord.release(con, sid, step=f"work:{slug}#{n}")
    return s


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
    return [board_line(con, ws, sid) for ws in all_open()[:limit]]
