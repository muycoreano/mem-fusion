"""Read the sources of truth: Claude memory files and the lessons ledger.

Lessons are parsed by the bundled skill script (`skills/mem-fusion/scripts/audit_memory.py --dump-lessons`), so
there is exactly one parser for the ledger format.
"""
import hashlib
import json
import os
import re
import subprocess
import sys
import unicodedata
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

from . import config


def content_hash(text: str) -> str:
    """mem-fusion v0.5 content-hash spec: NFC -> UTF-8 -> SHA-256 hex."""
    return hashlib.sha256(unicodedata.normalize("NFC", text).encode("utf-8")).hexdigest()


@dataclass
class Record:
    key: str
    kind: str
    title: str
    body: str
    embed_text: str
    source_path: str
    triggers: list[str] = field(default_factory=list)
    type: str = ""
    status: str = "active"
    superseded_by: str | None = None
    as_of: str = ""
    guard: dict | None = None   # a lesson's {"tools": [...], "pattern": "..."}: the tool call its rule is about

    @property
    def live(self) -> bool:
        return self.status in config.LIVE_LESSON_STATUS and not self.superseded_by

    @property
    def hash(self) -> str:
        meta = json.dumps([self.title, self.body, self.triggers, self.type, self.status,
                           self.superseded_by, self.as_of], sort_keys=True)
        return content_hash(self.embed_text + "\x00" + meta)


FM_RE = re.compile(r"^---\n(.*?)\n---\n?(.*)$", re.S)


def _frontmatter(text: str) -> tuple[dict, str]:
    """Minimal YAML subset: top-level `k: v` and one nested level. Enough for memory files."""
    m = FM_RE.match(text)
    if not m:
        return {}, text
    fm, parent = {}, None
    for line in m.group(1).splitlines():
        if not line.strip():
            continue
        indent = len(line) - len(line.lstrip())
        k, _, v = line.strip().partition(":")
        v = v.strip()
        if len(v) >= 2 and v[0] == v[-1] and v[0] in "\"'":
            v = v[1:-1].replace('\\"', '"')
        if indent and parent:
            fm.setdefault(parent, {})[k] = v
        else:
            fm[k] = v if v else {}
            parent = k if not v else None
    return fm, m.group(2).strip()


def scan() -> dict[str, tuple[int, int]]:
    """One pass over the sources: {path: (mtime_ns, size)}. os.scandir reuses the
    directory listing's stat data, so this stays cheap at tens of thousands of files."""
    out = {}
    try:
        st = config.LESSONS_PATH.stat()
        out[str(config.LESSONS_PATH)] = (st.st_mtime_ns, st.st_size)
    except OSError:
        pass
    try:
        with os.scandir(config.MEMORY_DIR) as it:
            for e in it:
                if e.name.endswith(".md") and e.name != "MEMORY.md" and e.is_file():
                    st = e.stat()
                    out[e.path] = (st.st_mtime_ns, st.st_size)
    except OSError:
        pass
    return out


def signature(state: dict[str, tuple[int, int]]) -> str:
    """Order-independent digest of a scan: changes when any file is added, removed or edited."""
    h = hashlib.sha256()
    for path in sorted(state):
        h.update(f"{path}\0{state[path][0]}\0{state[path][1]}\n".encode())
    return h.hexdigest()


def read_memory(p: Path) -> Record | None:
    try:
        text = p.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None
    fm, body = _frontmatter(text)
    meta = fm.get("metadata") if isinstance(fm.get("metadata"), dict) else {}
    mtype = meta.get("type") or fm.get("type") or ""
    desc = fm.get("description") or ""
    as_of = (meta.get("as_of") or fm.get("as_of") or meta.get("modified") or "")[:10]
    if not as_of:
        as_of = datetime.fromtimestamp(p.stat().st_mtime, timezone.utc).strftime("%Y-%m-%d")
    status = "retired" if (meta.get("status") or fm.get("status")) == "retired" else "active"
    superseded = meta.get("superseded_by") or fm.get("superseded_by") or None
    # Key by file stem: unique within the directory, and what [[links]] resolve to.
    return Record(
        key=f"memory:{p.stem}", kind="memory", title=desc or fm.get("name") or p.stem, body=body,
        embed_text=f"{desc}\n{body}", source_path=str(p), type=mtype,
        status=status, superseded_by=superseded if superseded not in ("", "none") else None,
        as_of=as_of,
    )


def read_memories(memory_dir: Path | None = None) -> list[Record]:
    memory_dir = memory_dir or config.MEMORY_DIR
    if not memory_dir.exists():
        return []
    recs = (read_memory(p) for p in sorted(memory_dir.glob("*.md")) if p.name != "MEMORY.md")
    return [r for r in recs if r]


def read_lessons(lessons_path: Path | None = None, audit_script: Path | None = None) -> list[Record]:
    lessons_path = lessons_path or config.LESSONS_PATH
    audit_script = audit_script or config.AUDIT_SCRIPT
    if not lessons_path.exists() or not audit_script.exists():
        return []
    proc = subprocess.run(
        [sys.executable, "-I", str(audit_script), "--dump-lessons", "--lessons", str(lessons_path)],
        capture_output=True, text=True, timeout=30,
    )
    if proc.returncode not in (0, 1):
        raise RuntimeError(f"audit --dump-lessons failed: {proc.stderr.strip()[:300]}")
    out = []
    for l in json.loads(proc.stdout or "[]"):
        triggers = l.get("triggers") or []
        sup = l.get("superseded_by")
        out.append(Record(
            key=f"lesson:{l['id']}", kind="lesson", title=f"{l['id']} · {l.get('title', '')}",
            body=l.get("rule") or "", triggers=triggers,
            # Embed what the situation looks like (triggers + title), return the rule.
            embed_text="\n".join(triggers + [l.get("title", ""), l.get("rule") or ""]),
            source_path=str(lessons_path), type=l.get("domain") or "",
            status=l.get("status") or "active",
            superseded_by=sup if sup not in (None, "", "none") else None,
            as_of=l.get("as_of") or l.get("date") or "", guard=l.get("guard"),
        ))
    return out


def read_all() -> list[Record]:
    return read_lessons() + read_memories()
