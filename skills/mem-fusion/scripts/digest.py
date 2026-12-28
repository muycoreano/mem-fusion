"""Read-only digest for the self-reflection job: the last N hours of Claude Code
sessions plus the state of the whole memory store.

    python3 -I digest.py [hours=24]

Prints JSON:
- metrics: fixed numbers, comparable day to day (prompts typed by the user, corrections, long replies, tool
  errors, memory audit errors and warnings, recurring lessons, and `memories_appended`: memory files
  with a dated section newer than their own as_of, where a stale summary may overrule a later note;
  `memories_changed`: memory files written in the window; `lessons_unread`: ledger lessons outside the
  Lessons section or with a reused id, which the audit and the index skip without a word;
  `lines_lost_at_install`: lines in the last install's backup that the live files no longer hold,
  listed under memory_store as `lost_at_install`; the backup is looked for in SR_HOME,
  or in the current folder when that is the working folder);
- memory_store: every memory folder with its audit summary, its findings and `changed` (the files
  written in the window: grep the store for the old value of each fact they changed), and the
  paths of the lessons ledger, CLAUDE.md and the installed skills;
- sessions: per session, the prompts (typed by the user or sent by a scheduled
  job) with the time each was sent (`at`, UTC), Claude's final reply to each,
  flagged corrections and tool errors. A turn that a resumed or forked session
  repeats in a second file is counted once. Text injected into a turn before it
  has replied (a skill reload, a hand-back) stays part of that turn; a prompt
  nobody typed that arrives later in a user's session is marked `injected`, and so
  is a background task's notification that arrives after the reply. A
  reply goes to the prompt its record descends from, not to the latest prompt. A turn still running when the digest
  is made is marked `open`: its last text is a progress note, not a final reply,
  so it is left out of the reply-length metrics and counted in `turns_open`.
Text is trimmed; nothing is written anywhere.
"""
import calendar, json, os, sys, time
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]          # skills/mem-fusion/scripts -> repo
sys.path.insert(0, str(REPO))
try:
    from mfl.capture import detect, clean_user_text
except Exception:                       # mem-fusion missing: no correction flags
    detect, clean_user_text = (lambda t: []), (lambda t: t)
import re, subprocess
# Phrasings the hook detector leaves out; a digest can afford a wider net than a live hook.
_EXTRA = re.compile(r"\b(we|you) (don'?t|do not) need\b|\byou need to\b|\bthat'?s not what i\b"
                    r"|\bincorrect(ly)?\b|\b(doesn'?t|does not) make (any )?sense\b|\bredo (it|this|that|the)\b", re.I)
# Prompts that mean work was reported done but not seen working: the user asking
# whether something was run or made, or reporting that a delivered item doesn't work.
_UNVERIFIED = re.compile(r"\bdid you (ever|even|actually)\b"
                         r"|\b(doesn'?t|does not|didn'?t|did not|isn'?t|is not|still not) "
                         r"(load|work|working|show|open|run|render|refresh)", re.I)
def is_correction(text):
    return sorted(set(detect(text)) | ({"extra"} if _EXTRA.search(text) else set())
                  | ({"unverified"} if _UNVERIFIED.search(text) else set()))

HOURS = float(sys.argv[1]) if len(sys.argv) > 1 else 24
since = time.time() - HOURS * 3600
root = Path.home() / ".claude/projects"
cut = lambda s, n: s if len(s) <= n else s[:n] + "…"

# Tool errors that are a permission refusal: in an unattended run each one is a lost turn
# that a better-worded job prompt would have avoided, unlike a network or tool fault.
_REFUSED = re.compile(r"requires approval|requested permissions|was blocked|haven'?t granted|denied by", re.I)

sessions, m = [], dict(sessions=0, prompts=0, prompts_user=0, corrections=0, tool_calls=0, tool_errors=0,
                       tool_errors_refused=0, reply_words_median=0, replies_over_150_words=0,
                       linked_replies_over_100_words=0, replies_ending_in_question=0, turns_open=0)
OPEN_WINDOW = 1800      # seconds: a transcript written this recently and ending mid-tool is still running
words = []
seen_turns = set()      # a resumed or forked session repeats earlier turns in a new file: count each once
for f in sorted(root.glob("*/*.jsonl")):
    if f.stat().st_mtime < since or "scratchpad" in f.parent.name:
        continue
    turns, cur, errs, calls, mid_tool, owner = [], None, [], 0, False, {}
    for line in f.open():
        try:
            d = json.loads(line)
        except ValueError:
            continue
        ts = d.get("timestamp", "")
        if ts and calendar.timegm(time.strptime(ts[:19], "%Y-%m-%dT%H:%M:%S")) < since:
            continue
        if d.get("isSidechain"):
            continue
        c = (d.get("message") or {}).get("content")
        # Where the transcript stands: waiting on a tool (a call sent, or its result just
        # back) or at rest after a text reply. Other record types leave it unchanged.
        if d.get("type") == "assistant" and isinstance(c, list) and c:
            mid_tool = isinstance(c[-1], dict) and c[-1].get("type") == "tool_use"
        elif d.get("type") == "user":
            mid_tool = isinstance(c, list) and any(
                isinstance(b, dict) and b.get("type") == "tool_result" for b in c)
        uid, par = d.get("uuid"), d.get("parentUuid")
        # Only prompts the user typed can be corrections; scheduled (sdk) prompts and
        # injected text are instructions, not feedback.
        human = (d.get("origin") or {}).get("kind") == "human" or d.get("promptSource") == "typed"
        # A prompt is a string, or, when typed while a turn is running or sent with an
        # attachment, a list of text blocks; the list form is trusted only when typed.
        raw = None
        if d.get("type") == "user":
            if isinstance(c, str):
                raw = c
            elif human and isinstance(c, list) and c and all(
                    isinstance(b, dict) and b.get("type") == "text" for b in c):
                raw = "\n".join(b.get("text", "") for b in c)
        # The turn a record belongs to is the one its parent belongs to. Two processes
        # writing one session file interleave their lines, so "the latest prompt" is not
        # always the prompt a reply answers. Records with no known parent fall back to it.
        mine = owner[par] if par in owner else cur
        # A background task's notification that arrives after the reply opens a turn of
        # its own; otherwise the reply to it overwrites the reply to the user's prompt.
        event = (raw is not None and not human and mine is not None and bool(mine["reply"])
                 and ((d.get("origin") or {}).get("kind") == "task-notification"
                      or raw.lstrip().startswith("<task-notification")))
        if raw is not None and (event or not raw.lstrip().startswith("<")):
            text = "(task notification)" if event else clean_user_text(raw).strip()
            if not text:
                continue
            if not human and mine is not None and not mine["reply"]:
                # Text injected before the turn has replied (a skill reload, a hand-back)
                # is part of that turn, not a new prompt: the reply stays with the ask.
                if uid:
                    owner[uid] = mine
                continue
            # A prompt nobody typed is a scheduled job's, unless the session already has a
            # typed prompt: then it was injected mid-session and its reply goes to the user.
            by = "user" if human else "injected" if any(t["by"] == "user" for t in turns) else "scheduled"
            cur = {"at": ts[:16], "prompt": cut(text, 600), "by": by,
                   "correction": is_correction(text) if human else [], "reply": ""}
            if uid:
                owner[uid] = cur
            key = (ts, text[:200])
            if ts and key in seen_turns:
                cur["dup"] = True                       # already counted from another file
            else:
                seen_turns.add(key)
                turns.append(cur)
            continue
        if uid:
            owner[uid] = mine
        if mine is not None and mine.get("dup"):
            continue                                    # tool calls and errors of a repeated turn
        elif d.get("type") == "user" and isinstance(c, list):
            for b in c:
                if isinstance(b, dict) and b.get("type") == "tool_result" and b.get("is_error"):
                    errs.append(cut(str(b.get("content")), 200))
        elif d.get("type") == "assistant" and isinstance(c, list):
            for b in c:
                if b.get("type") == "tool_use":
                    calls += 1
                elif b.get("type") == "text" and mine is not None and b.get("text", "").strip():
                    mine["reply"] = b["text"]           # last text of the turn = final reply
    if not turns or turns[0]["prompt"].startswith("SELF-REFLECTION JOB"):   # the job's own runs
        continue
    # The last turn is still running if the file ends mid-tool and was written moments ago;
    # an old file that ends mid-tool was interrupted, and its last text is all there will be.
    if mid_tool and cur is turns[-1] and time.time() - f.stat().st_mtime < OPEN_WINDOW:
        cur["open"] = True
    for t in turns:
        n = len(t["reply"].split())
        t["reply_words"] = n
        full, t["reply"] = t["reply"], cut(t["reply"], 900)
        if t.get("open"):               # a progress note, not a final reply: not measured
            m["turns_open"] += 1
            continue
        words.append(n)
        m["replies_over_150_words"] += n > 150
        # A reply that links to its result and still runs long is restating what the link holds.
        m["linked_replies_over_100_words"] += n > 100 and "http" in full
        # A reply that ends by asking sends the user back for a turn; most are a step
        # the assistant could have taken. Scheduled runs have nobody to ask.
        m["replies_ending_in_question"] += t["by"] != "scheduled" and full.rstrip().endswith("?")
    m["sessions"] += 1
    m["prompts"] += len(turns)
    # With none typed by the user, the day says nothing about rules for replying to them.
    m["prompts_user"] += sum(t["by"] == "user" for t in turns)
    m["corrections"] += sum(bool(t["correction"]) for t in turns)
    m["tool_calls"] += calls        # added here so the job's own run, skipped above, is not counted
    m["tool_errors"] += len(errs)
    m["tool_errors_refused"] += sum(bool(_REFUSED.search(e)) for e in errs)
    sessions.append({"project": f.parent.name, "session": f.stem[:8], "turns": turns, "tool_errors": errs[:15]})
if words:
    m["reply_words_median"] = sorted(words)[len(words) // 2]

# The whole memory store, not just today's sessions: every project's memory folder,
# the full ledger, CLAUDE.md and the skills. The audit gives the comparable numbers.
AUDIT = REPO / "skills/mem-fusion/scripts/audit_memory.py"
store = {"ledger": str(Path.home() / ".claude/mem-fusion/lessons.md"),
         "claude_md": str(Path.home() / ".claude/CLAUDE.md"),
         "skills": sorted(str(p.parent) for p in (Path.home() / ".claude/skills").glob("*/SKILL.md")),
         "memory_dirs": []}
m.update(memory_files=0, audit_errors=0, audit_warnings=0, lessons_recurring=0, memories_appended=0, memories_changed=0)
_ASOF = re.compile(r"^\s*as_of:\s*(\d{4}-\d{2}-\d{2})", re.M)
_SECTION_DATE = re.compile(r"^(?:#+ |- |\*\*)\D{0,80}?(\d{4}-\d{2}-\d{2})")
def appended_after(p):
    """Newest date that opens a section or bullet later than the file's own as_of, or None.
    A memory whose summary says one thing while a dated note below it says another
    sends the next session the stale version: later facts belong in the summary."""
    text = p.read_text(errors="replace")
    a = _ASOF.search(text)
    if not a:
        return None
    lines = text.splitlines()
    later = [d for l in lines if (s := _SECTION_DATE.match(l)) and (d := s.group(1)) > a.group(1)]
    # A dated bullet as the file's last line was appended, even when the session also
    # moved as_of to the same day: the line it changed above still says the old thing.
    tail = next((l for l in reversed(lines) if l.strip()), "")
    if (s := re.match(r"^- \D{0,20}?(\d{4}-\d{2}-\d{2})", tail)):
        later.append(s.group(1))
    return max(later) if later else None
for d in sorted(root.glob("*/memory")):
    files = [p for p in d.glob("*.md") if p.name != "MEMORY.md"]
    if not files:
        continue
    appended = [(p.name, x) for p in files if (x := appended_after(p))]
    m["memories_appended"] += len(appended)
    # Files written in the window: a fact changed in one of them may still be stated the
    # old way in another, so these are where the review starts its search for stale copies.
    cutoff = time.time() - HOURS * 3600
    changed = sorted(p.name for p in files if p.stat().st_mtime > cutoff)
    m["memories_changed"] += len(changed)
    out = subprocess.run([sys.executable, "-I", str(AUDIT), "--memory-dir", str(d)],
                         capture_output=True, text=True).stdout
    summ = next((l for l in out.splitlines() if l.startswith("Summary:")), "")
    kv = dict(x.split("=", 1) for x in summ.split()[1:] if "=" in x)
    # Ledger findings ("lessons.md ...") are about the one shared ledger, not this folder:
    # count them with the first folder only. Audited against a second folder, every rule_home
    # that lives in the first reads as "not in the memory directory", which inflated the
    # warning count without anything being wrong.
    level, ledger_dupes = "", {"ERROR": 0, "WARN": 0}
    for l in out.splitlines():
        if not l.startswith(" "):
            level = l.split(" ", 1)[0]
        elif store["memory_dirs"] and l.strip().startswith("lessons.md") and level in ledger_dupes:
            ledger_dupes[level] += 1
    m["memory_files"] += len(files)
    m["audit_errors"] += int(kv.get("errors", 0)) - ledger_dupes["ERROR"]
    m["audit_warnings"] += int(kv.get("warnings", 0)) - ledger_dupes["WARN"]
    m["lessons_recurring"] = int(kv.get("recurring", 0))
    first = not store["memory_dirs"]
    store["memory_dirs"].append({"dir": str(d), "files": len(files), "changed": changed, "audit": summ,
                                 "findings": [l.strip() for l in out.splitlines() if l.startswith("  ")
                                              and (first or not l.strip().startswith("lessons.md"))][:40]
                                 + [f"{n}: a section dated {x} is newer than the file's as_of; fold it into the "
                                    f"current-state text and correct the lines it overrules" for n, x in appended]})
# Lessons the audit and the index never read: a `### L-` block under any `## ` heading other
# than Lessons (a session appending at the end of the file lands below a trailing Review log),
# and an id used twice. Both are silent: the lesson exists in the file but is never recalled.
_LHEAD = re.compile(r"^###\s+(L-\d+)\b")
store["ledger_findings"], seen_ids, section = [], set(), ""
try:
    ledger_lines = Path(store["ledger"]).read_text(errors="replace").splitlines()
except OSError:
    ledger_lines = []
for n, l in enumerate(ledger_lines, 1):
    if l.startswith("## "):
        section = l[3:].strip().lower()
    elif (h := _LHEAD.match(l)):
        if not section.startswith("lessons"):
            store["ledger_findings"].append(f"line {n}: {h.group(1)} sits under '## {section}', so it is never "
                                            f"read; move it under '## Lessons'")
        if h.group(1) in seen_ids:
            store["ledger_findings"].append(f"line {n}: {h.group(1)} is used twice; give the later one the next id")
        seen_ids.add(h.group(1))
m["lessons_unread"] = len(store["ledger_findings"])
# Text the last install may have erased. The runner backs up each live file just before it
# replaces it, so a heading, bold paragraph, bullet or table row that is in the newest backup
# and not in the live file was dropped either on purpose (the run rewrote it) or because a
# session saved it after the stage was copied. Only a reader can tell which: list them.
# The working folder is SR_HOME, else the current folder when it is one, else the default.
_here = Path.cwd()
SR_HOME = Path(os.environ.get("SR_HOME") or (_here if (_here / "PROMPT.md").exists() and (_here / "logs").is_dir()
                                             else Path.home() / ".local/share/mem-fusion/self-reflection"))
squash = lambda s: " ".join(s.split())
lost, backups = [], sorted((p for p in SR_HOME.glob("logs/backup-*") if p.is_dir()), key=lambda p: p.stat().st_mtime)
if backups:
    for b in sorted(backups[-1].rglob("*.md")):
        live = Path("/") / b.relative_to(backups[-1])
        try:
            now, before = squash(live.read_text(errors="replace")), b.read_text(errors="replace")
        except OSError:
            continue
        gone = [cut(squash(l), 160) for l in before.splitlines()
                if l.startswith(("#", "**", "- ", "|")) and squash(l)[:50] not in now]
        m["lines_lost_at_install"] = m.get("lines_lost_at_install", 0) + len(gone)
        if gone:
            lost.append({"file": str(live), "missing": len(gone), "lines": gone[:12]})
m.setdefault("lines_lost_at_install", 0)
store["lost_at_install"] = {"backup": str(backups[-1]) if backups else "", "files": lost}
print(json.dumps({"window_hours": HOURS, "metrics": m, "memory_store": store, "sessions": sessions}, indent=1))
