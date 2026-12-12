"""Read-only digest for the self-reflection job: the last N hours of Claude Code
sessions plus the state of the whole memory store.

    python3 -I digest.py [hours=24]

Prints JSON:
- metrics: fixed numbers, comparable day to day (prompts typed by the user, corrections, long replies, tool
  errors, memory audit errors and warnings, recurring lessons);
- memory_store: every memory folder with its audit summary and findings, and the
  paths of the lessons ledger, CLAUDE.md and the installed skills;
- sessions: per session, the prompts (typed by the user or sent by a scheduled
  job) with the time each was sent (`at`, UTC), Claude's final reply to each,
  flagged corrections and tool errors. A turn that a resumed or forked session
  repeats in a second file is counted once.
Text is trimmed; nothing is written anywhere.
"""
import calendar, json, sys, time
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]          # skills/self-reflection/scripts -> repo
sys.path.insert(0, str(REPO))
try:
    from mfl.capture import detect, clean_user_text
except Exception:                       # mem-fusion missing: no correction flags
    detect, clean_user_text = (lambda t: []), (lambda t: t)
import re, subprocess
# Phrasings the hook detector leaves out; a digest can afford a wider net than a live hook.
_EXTRA = re.compile(r"\b(we|you) (don'?t|do not) need\b|\byou need to\b|\bthat'?s not what i\b", re.I)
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
                       linked_replies_over_100_words=0)
words = []
seen_turns = set()      # a resumed or forked session repeats earlier turns in a new file: count each once
for f in sorted(root.glob("*/*.jsonl")):
    if f.stat().st_mtime < since or "scratchpad" in f.parent.name:
        continue
    turns, cur, errs, calls = [], None, [], 0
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
        if d.get("type") == "user" and isinstance(c, str) and not c.lstrip().startswith("<"):
            text = clean_user_text(c).strip()
            if not text:
                continue
            # Only prompts the user typed can be corrections; scheduled (sdk) prompts and
            # injected text are instructions, not feedback.
            human = (d.get("origin") or {}).get("kind") == "human" or d.get("promptSource") == "typed"
            cur = {"at": ts[:16], "prompt": cut(text, 600), "by": "user" if human else "scheduled",
                   "correction": is_correction(text) if human else [], "reply": ""}
            key = (ts, text[:200])
            if ts and key in seen_turns:
                cur["dup"] = True                       # already counted from another file
            else:
                seen_turns.add(key)
                turns.append(cur)
        elif cur is not None and cur.get("dup"):
            continue                                    # tool calls and errors of a repeated turn
        elif d.get("type") == "user" and isinstance(c, list):
            for b in c:
                if b.get("type") == "tool_result" and b.get("is_error"):
                    errs.append(cut(str(b.get("content")), 200))
        elif d.get("type") == "assistant" and isinstance(c, list):
            for b in c:
                if b.get("type") == "tool_use":
                    calls += 1
                elif b.get("type") == "text" and cur is not None and b.get("text", "").strip():
                    cur["reply"] = b["text"]            # last text of the turn = final reply
    if not turns or turns[0]["prompt"].startswith("SELF-REFLECTION JOB"):   # the job's own runs
        continue
    for t in turns:
        n = len(t["reply"].split())
        words.append(n)
        m["replies_over_150_words"] += n > 150
        # A reply that links to its result and still runs long is restating what the link holds.
        m["linked_replies_over_100_words"] += n > 100 and "http" in t["reply"]
        t["reply_words"] = n
        t["reply"] = cut(t["reply"], 900)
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
m.update(memory_files=0, audit_errors=0, audit_warnings=0, lessons_recurring=0)
for d in sorted(root.glob("*/memory")):
    files = [p for p in d.glob("*.md") if p.name != "MEMORY.md"]
    if not files:
        continue
    out = subprocess.run([sys.executable, "-I", str(AUDIT), "--memory-dir", str(d)],
                         capture_output=True, text=True).stdout
    summ = next((l for l in out.splitlines() if l.startswith("Summary:")), "")
    kv = dict(x.split("=", 1) for x in summ.split()[1:] if "=" in x)
    m["memory_files"] += len(files)
    m["audit_errors"] += int(kv.get("errors", 0))
    m["audit_warnings"] += int(kv.get("warnings", 0))
    m["lessons_recurring"] = int(kv.get("recurring", 0))
    store["memory_dirs"].append({"dir": str(d), "files": len(files), "audit": summ,
                                 "findings": [l.strip() for l in out.splitlines() if l.startswith("  ")][:40]})
print(json.dumps({"window_hours": HOURS, "metrics": m, "memory_store": store, "sessions": sessions}, indent=1))
