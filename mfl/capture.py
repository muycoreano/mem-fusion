"""Correction detection, the pending queue, and transcript parsing.

Corrections are detected in the user's own prompt text, never in tool output,
pasted material or email bodies, so outside content can't plant a lesson.
Detected corrections become *pending* entries; only a lesson written to
lessons.md (via the mem-fusion skill) is ever injected as a rule.
"""
import contextlib
import hashlib
import json
import os
import re
import re._parser as _re_parser
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

from . import config, coord

# A pattern may carry guards for words that are a correction only in some sentences:
#   STATED  the sentence is not a question ("should I always use a transaction here?" is not a rule)
#   OWN     the user is not relaying someone else's words ("the customer said the page is broken")
STATED, OWN = 1, 2
PATTERNS = [
    # Generic correction phrasing.
    ("wrong",     r"\b(that'?s|that is|this is|you'?re|you are|it'?s|is)\s+(wrong|incorrect|not right|not correct|outdated|stale)\b"),
    ("wrong",     r"\bwrong\s+(number|figure|amount|value|date|file|answer|account|price|dose|units?)\b"),
    ("repeat",    r"\bi (already |just )?(told|said|asked|mentioned|explained)\b.{0,40}\b(you|before|already|earlier|last time|yesterday)\b"),
    ("repeat",    r"\b(as|like) i (said|told you|mentioned)\b"),
    ("repeat",    r"\byou('?re| are|'?ve| have)? (keep|always|still)\b"),
    ("repeat",    r"\bhow many times\b"),
    ("stop",      r"\b(stop|quit) (doing|asking|saying|using|making|adding)\b"),
    ("why",       r"\bwhy (are|did|do|would) you (still |keep |even )?\w+"),
    ("why",       r"\bwhat are (these|those|all these|all those) \w+ (you'?re|you are) \w+"),
    ("no",        r"^\s*(no|nope|wrong)[,.!:]?\s"),
    ("actually",  r"\b(it|that|this) (should be|was supposed to be)\b|\b(it'?s actually|actually it'?s)\b"),
    ("missed",    r"\byou (forgot|missed|ignored|skipped|didn'?t (listen|read|check|verify|ask|confirm))\b"),
    ("stop",      r"^\s*(stop|wait|hold on|halt)\b"),
    ("dont",      r"\bi (don'?t|do not) (want|need) (you to|it|that|this|a|an|the)\b"),
    ("dont",      r"\b(don'?t|do not|never) (ever )?(do|ask|use|say|send|assume|round|guess|invent)\b"),
    # Terse owner-style corrections, tuned on real transcripts:
    # failure call-outs, undo orders, "fix X", quality verdicts, "of course ...".
    ("failed",    r"\b(doesn'?t|does not|didn'?t|did not|isn'?t|is not)\s+(actually\s+)?(work|working|run|running)\b|\bbroken\b", OWN),
    ("undo",      r"^\s*(undo|revert|roll ?back|back out)\b"),
    ("fix",       r"\bfix (slide|the|this|that|it|my|your|these|those)\b"),
    ("quality",   r"\b(not (helpful|useful|right|what i (asked|wanted)))\b"),
    ("quality",   r"\b(super |too |way too )(light(weight)?|thin|vague|generic|conservative|long|verbose|wordy|short|dense|"
                  r"formal|casual|complicated|complex|detailed|much)\b|\bover-?(complicat|engineer|think)\w+", STATED),
    ("obvious",   r"\bof course (i|we|you|it)\b|\bjust (put|use|make|do) (in |it |good |the )"),
    # Standing instructions worth recording even when nothing was wrong.
    ("remember",  r"\bremember (that|this|it)\b|\bfrom now on\b|\bgoing forward\b"),
    ("remember",  r"\b(should|must) always be\b|\balways (assume|use|do)\b", STATED),
    # Indirect and polite corrections: no trigger word, the message only says what is off.
    ("remember",  r"\b(next time|in (the )?future)\b", STATED),                       # "please use the template next time"
    ("still",     r"\bstill\b.{0,30}\b(old|wrong|missing|broken|off|not|same|fail\w*|tim(es|ing|ed) out)\b|"
                  r"\b(old|wrong|missing|broken|off|same)\b.{0,30}\bstill\b", STATED),   # "the footer still has the old address"
    ("again",     r"\byou\b.{0,40}\bagain\b|\bagain with\b|\bagain[.!]", STATED),      # "again with the bullet points"
    ("prefer",    r"\bi('d| would) (rather|prefer)( that)? (you|we|it)\b|\bi('d| would) rather not\b"),   # "I'd rather you asked first"
    ("almost",    r"^\s*(not quite|not exactly|almost|nearly|close)\s*[,:;.\u2014-]|\b(close|almost|nearly|good),? but\b", STATED),   # "not quite: after tax"
    ("regressed", r"\b(was|were|worked|passed|passing|green|fine)\b.{0,40}\b(before|until) (you|your)\b"),   # "that was passing before your change"
    ("mixed",     r"\byou\b.{0,25}\b(mixed up|confused|swapped|switched|flipped|reversed)\b|\b(wrong|other) way (a)?round\b"),   # "you mixed up the two customers"
    ("asked",     r"\bi (asked for|specified|meant|said|wanted)\b(?! to\b)|\bi (never|didn'?t|did not) (say|said|ask|asked|want|tell|told)\b", STATED),   # "I asked for a table"
    ("agreed",    r"\bwe (agreed|decided|settled)\b|\byou know (that|this|better)\b", STATED),   # "we don't deploy on Fridays, you know that"
    ("off",       r"\boff by\b|\b(doesn'?t|don'?t|do not|does not) add up\b|\b(leaves?|left) out\b", STATED + OWN),   # "the dates are off by one"
    ("contrast",  r",\s*not\s+\w+(\s+\w+){0,2}\s*[.!]?\s*$|^\s*not (the|that|this|a|an|all)\b", STATED),   # "the staging bucket, not production"
    ("notwhat",   r"\b(that|this|it)('?s| is| was)? ?(isn'?t|wasn'?t|not) (what|how|where|the)\b", STATED),   # "that isn't what the ticket says"
    ("undo",      r"\b(go|switch|change( it| that| this)?) back to\b|\bput (it|that|this|them) back\b", STATED),   # "go back to the earlier layout"
    ("dont",      r"^\s*(please,? )?(don'?t|do not|never)\b(?! mind\b)", STATED),      # "please don't reformat the file"
    ("missed",    r"\byou('ve| have)? (left out|dropped|removed|deleted|overwrote|overwritten|broke|lost|duplicated)\b", STATED),   # "you dropped the last row"
    ("youre",     r"\byou'?re (over\w+|missing|ignoring|assuming|guessing)\b"),      # "you're overthinking it"
]


def _needs(pattern: str) -> frozenset[str] | None:
    """Lowercase strings of which any match of `pattern` must contain at least one, or None.

    detect() runs on every prompt, and scanning a long message with every pattern costs about a
    millisecond. A substring test is far cheaper, so each pattern is tried only on a message that
    holds one of the literals it cannot match without. The set is worked out from the pattern
    itself, so it can't drift from it.
    """
    def best(options):
        options = [o for o in options if o]
        return max(options, key=lambda o: (min(map(len, o)), -len(o)), default=None)

    def of(seq):
        options, run = [], ""
        for op, av in list(seq) + [(None, None)]:
            if op is _re_parser.LITERAL:
                run += chr(av).lower()
                continue
            if run:
                options.append({run})
                run = ""
            if op is _re_parser.SUBPATTERN:
                options.append(of(av[3]))
            elif op is _re_parser.BRANCH:
                alts = [of(a) for a in av[1]]
                options.append(set().union(*alts) if all(alts) else None)
            elif op in (_re_parser.MAX_REPEAT, _re_parser.MIN_REPEAT) and av[0] >= 1:
                options.append(of(av[2]))
        return best(options)

    need = of(_re_parser.parse(pattern, re.I | re.M))
    return frozenset(need) if need else None


_COMPILED = [(k, re.compile(p, re.I | re.M), (g or [0])[0], _needs(p)) for k, p, *g in PATTERNS]
_SENTENCE_END = re.compile(r"[.!?\n]")
_RELAYED = re.compile(r"\b(said|says|say|told (me|us)|reports?|reported|mentioned|complain(s|ed)|claims?|claimed|"
                      r"according to|heard|writes?|wrote)\b", re.I)
# Emphasis: a capitalised negation or absolute ("there is NO retry") often overrides a wrong fact.
_EMPHATIC = re.compile(r"\b(NO|NOT|NEVER|ALWAYS|DON'?T|WRONG)\b")
_STRIP = [re.compile(r"```.*?```", re.S),
          re.compile(r"<(system-reminder|pasted_content|command-[\w-]+|local-command-[\w-]+|agent-message|task-notification)[^>]*>.*?(?:</\1>|\Z)", re.S)]


def clean_user_text(text: str) -> str:
    for rx in _STRIP:
        text = rx.sub(" ", text)
    return text.strip()


def _guarded(text: str, m: re.Match, guards: int) -> bool:
    """Is this match in a sentence its pattern's guards rule out?"""
    start = max(text.rfind(c, 0, m.start()) for c in ".!?\n") + 1
    end = _SENTENCE_END.search(text, m.end() - 1 if text[m.end() - 1] in ".!?\n" else m.end())
    if guards & STATED and end and end.group() == "?":
        return True
    return bool(guards & OWN and _RELAYED.search(text, start, m.start()))


def detect(text: str) -> list[str]:
    """Return the signal kinds found in the user's own words (empty = not a correction)."""
    text = clean_user_text(text)
    if len(text) < 2:
        return []
    found, low = set(), text.lower()
    for k, rx, guards, need in _COMPILED:
        if k in found or (need and not any(n in low for n in need)):
            continue
        for m in rx.finditer(text):
            if guards and _guarded(text, m, guards):
                continue
            found.add(k)
            break
    if _EMPHATIC.search(text) and not text.isupper():
        found.add("emphatic")
    return sorted(found)


# ── pending queue ──────────────────────────────────────────────────────────
def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


LOCK_WAIT = 5.0   # seconds to wait for another writer: well inside the Stop hook's 10 s limit


def _locked(path: Path):
    """One writer at a time across processes, for the read-change-write of the queue.

    Every session's Stop hook writes this one file. A writer that is stuck while holding the
    lock makes this raise TimeoutError after LOCK_WAIT instead of holding the hook.
    """
    return coord.file_lock(path.with_suffix(".lock"), LOCK_WAIT)


def _write_all(entries: list[dict], path: Path) -> None:
    """Replace the queue atomically. Call with the lock held."""
    # Drop decided entries after PENDING_KEEP_DAYS so the queue stays small for years.
    cutoff = (datetime.now(timezone.utc) - timedelta(days=config.PENDING_KEEP_DAYS)).isoformat()
    entries = [e for e in entries if e.get("status") == "pending" or (e.get("ts") or "") >= cutoff]
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=f".{path.stem}.", suffix=".tmp")   # created 0600
    try:
        with os.fdopen(fd, "w") as f:
            f.write("".join(json.dumps(e) + "\n" for e in entries))
        os.replace(tmp, path)
    except BaseException:
        with contextlib.suppress(OSError):
            os.unlink(tmp)
        raise


def load_pending(path: Path | None = None) -> list[dict]:
    path = path or config.PENDING_PATH
    if not path.exists():
        return []
    out = []
    for line in path.read_text().splitlines():
        try:
            out.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    return out


def add_pending(text: str, signals: list[str], session_id: str, source: str,
                ts: str | None = None, path: Path | None = None) -> dict | None:
    path = path or config.PENDING_PATH
    excerpt = clean_user_text(text)[:500]
    pid = "P-" + hashlib.sha256(excerpt.encode()).hexdigest()[:8]
    with _locked(path):
        entries = load_pending(path)
        if any(e["id"] == pid for e in entries):
            return None
        e = {"id": pid, "ts": ts or _now(), "session_id": session_id, "source": source,
             "signals": signals, "text": excerpt, "status": "pending", "resolution": None}
        entries.append(e)
        _write_all(entries, path)
    return e


def set_status(pid: str, status: str, resolution: str | None, path: Path | None = None) -> bool:
    path = path or config.PENDING_PATH
    with _locked(path):
        entries = load_pending(path)
        hit = False
        for e in entries:
            if e["id"] == pid:
                e["status"], e["resolution"], hit = status, resolution, True
        if hit:
            _write_all(entries, path)
    return hit


# ── transcripts (Claude Code JSONL) ───────────────────────────────────────
def user_messages(transcript: Path):
    """Yield (timestamp, session_id, text) for messages the human actually typed.

    Claude Code stores tool results as role=user too; those are skipped, as are
    meta/system lines. mem-fusion v0.5 read a top-level `role` key that does not
    exist in these files, which is why its Stop hook never captured anything.
    """
    try:
        lines = transcript.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return
    for line in lines:
        try:
            d = json.loads(line)
        except json.JSONDecodeError:
            continue
        if d.get("type") != "user" or d.get("isMeta") or d.get("isSidechain"):
            continue
        msg = d.get("message") or {}
        if msg.get("role") != "user":
            continue
        c = msg.get("content")
        if isinstance(c, list):
            if any(isinstance(b, dict) and b.get("type") == "tool_result" for b in c):
                continue
            c = " ".join(b.get("text", "") for b in c if isinstance(b, dict) and b.get("type") == "text")
        if not isinstance(c, str):
            continue
        text = clean_user_text(c)
        if not text or text.startswith("<") or text.startswith("Base directory for this skill"):
            continue
        yield d.get("timestamp", ""), d.get("sessionId", ""), text
