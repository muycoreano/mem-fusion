#!/usr/bin/env python3
"""Read-only audit of Claude's memory directory and the lessons ledger.

Reports problems; never changes a file. Standard library only, so it runs
under `python3 -I`.

    python3 -I audit_memory.py                 full report
    python3 -I audit_memory.py --brief         active lessons + one-line health summary
    python3 -I audit_memory.py --strict        exit 1 if any ERROR is found
    python3 -I audit_memory.py --dump-lessons  lessons as JSON, one object per chunk,
                                               for whatever builds the vector index

Checks
  memory files  frontmatter (name, description, metadata.type), name vs filename,
                Why / How-to-apply structure, length, age per type, figures with
                no as-of date, privacy heuristics (line and category only; the
                matched value is never printed)
  MEMORY.md     pointers to missing files, files with no pointer, duplicate or
                over-long pointer lines, index size
  [[links]]     targets that do not exist, files nothing links to
  duplicates    pairs of memories with heavily overlapping wording
  lessons.md    stable ids (L-0001), required fields, as_of and date, status
                (active|promoted|retired), 1-3 short triggers, superseded_by,
                rule_home pointers that no longer resolve, recurring lessons,
                retire candidates, privacy heuristics, review cadence
"""
import argparse
import datetime as dt
import json
import math
import os
import re
import sys
from pathlib import Path

VALID_TYPES = ("user", "feedback", "project", "reference")
# Days after which a memory of each type is worth rechecking. Project state and
# external references drift fastest; preferences and facts about the user slowest.
STALE_DAYS = {"project": 60, "reference": 180, "user": 365, "feedback": 365}
INDEX_NAME = "MEMORY.md"
INDEX_MAX_LINES = 150       # the index is loaded every session; keep it small
POINTER_MAX_CHARS = 200
DESCRIPTION_MAX_CHARS = 200
BODY_MAX_LINES = 40         # longer usually means more than one fact
DUPLICATE_THRESHOLD = 0.45  # Jaccard overlap of content words
DUPLICATES_REPORTED = 100   # strongest pairs listed; the rest are counted
PREFIX_CAP = 6              # rarest words per memory used to find duplicate candidates
ACTIVE_LESSONS_MAX = 25
RETIRE_AFTER_DAYS = 90      # an active lesson unseen this long: promote or retire
RECHECK_AFTER_DAYS = 180    # a lesson whose as_of is this old: confirm it still holds
REVIEW_EVERY_DAYS = 35
LESSON_FIELDS = ("date", "as_of", "status", "seen", "triggers", "what_went_wrong",
                 "root_cause", "rule", "rule_home", "superseded_by")
LESSON_OPTIONAL = ("open_item", "origin", "guard")   # origin: where it was recorded, when not in Claude Code
# guard: `<Tool> ~ <regular expression>`, or `<Tool>|<Tool> ~ ...`. The tool call the rule is about.
GUARD = re.compile(r"^([\w.-]+(?:\s*\|\s*[\w.-]+)*)\s+~\s+(\S.*)$")
GUARD_PATTERN_MAX = 300   # characters; a long expression is a slow one, and the hook runs on every tool call
LESSON_STATUSES = ("active", "promoted", "retired")
TRIGGERS_MAX = 3
TRIGGER_MAX_WORDS = 8
TRIGGER_MAX_CHARS = 60

ISO_DATE = re.compile(r"(?<!\d)(20\d{2})-(\d{2})-(\d{2})(?!\d)")
ANY_DATE = re.compile(r"(?<!\d)20\d{2}-\d{2}-\d{2}(?!\d)|(?<!\d)\d{1,2}/\d{1,2}/20\d{2}(?!\d)")
WIKILINK = re.compile(r"\[\[([^\]|#]+)(?:[|#][^\]]*)?\]\]")
POINTER = re.compile(r"\[([^\]]+)\]\(([^)\s]+\.md)\)")
FIGURE = re.compile(r"\$\s?\d|\d\s?%|\b\d{1,3}(?:,\d{3})+\b")
PRIVACY = (
    ("dollar amount", re.compile(r"\$\s?\d")),
    ("account-number-like digits", re.compile(r"\b\d{8,}\b|[xX*•]{2,}\d{3,4}\b")),
    ("dose-like quantity", re.compile(r"\b\d+(?:\.\d+)?\s?(?:mg|mcg|ug|IU|mL|ml|units?)\b")),
)
STOPWORDS = set("""about after again also another because been before being both could does
each every from have into just more most much must never only other over same should some
such than that their them then there these they this those through under until very were what
when where which while will with without would your user claude related apply memory skill
skills file files""".split())


class Report:
    def __init__(self):
        self.items = []

    def add(self, severity, where, message):
        self.items.append((severity, where, message))

    def count(self, severity):
        return sum(1 for s, _, _ in self.items if s == severity)


def read_text(path):
    return path.read_text(encoding="utf-8", errors="replace")


def unquote(value):
    value = value.strip()
    if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
        value = value[1:-1].replace('\\"', '"')
    return value


def split_frontmatter(text):
    """Return (frontmatter dict or None, body, body's first line number).

    Handles the two-level `key: value` YAML these files use; that is all the
    memory format needs, and it keeps the script free of third-party imports.
    """
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return None, text, 1
    end = next((i for i in range(1, len(lines)) if lines[i].strip() == "---"), None)
    if end is None:
        return None, text, 1
    data, parent = {}, None
    for raw in lines[1:end]:
        if not raw.strip() or raw.lstrip().startswith("#") or ":" not in raw:
            continue
        indent = len(raw) - len(raw.lstrip())
        key, _, value = raw.strip().partition(":")
        key, value = key.strip(), value.strip()
        if indent == 0:
            if value:
                data[key], parent = unquote(value), None
            else:
                data[key], parent = {}, key
        elif parent is not None and isinstance(data.get(parent), dict):
            data[parent][key] = unquote(value)
    return data, "\n".join(lines[end + 1:]), end + 2


def parse_day(text):
    m = ISO_DATE.search(text or "")
    if not m:
        return None
    try:
        return dt.date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
    except ValueError:
        return None


def latest_day(text, today):
    """Latest ISO date in the text that is not in the future."""
    days = []
    for m in ISO_DATE.finditer(text):
        try:
            day = dt.date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        except ValueError:
            continue
        if day <= today + dt.timedelta(days=1):
            days.append(day)
    return max(days) if days else None


def content_words(text):
    return {w for w in re.findall(r"[a-z][a-z0-9'-]{3,}", text.lower()) if w not in STOPWORDS}


def privacy_hits(text, first_line=1):
    """Yield (line number, category). The matched text is deliberately dropped."""
    for offset, line in enumerate(text.splitlines()):
        for label, pattern in PRIVACY:
            if pattern.search(line):
                yield first_line + offset, label


def group_hits(hits):
    grouped = {}
    for line, label in hits:
        grouped.setdefault(label, []).append(line)
    return grouped


# ---------------------------------------------------------------- memory dir

def audit_memory(memory_dir, today, report):
    files = sorted(p for p in memory_dir.glob("*.md") if p.name != INDEX_NAME)
    stems = {p.stem for p in files}
    parsed, inbound, outbound = {}, {p.stem: 0 for p in files}, {p.stem: 0 for p in files}

    for path in files:
        text = read_text(path)
        front, body, body_line = split_frontmatter(text)
        parsed[path.stem] = (front or {}, body)
        where = path.name
        if front is None:
            report.add("ERROR", where, "no frontmatter block (--- name / description / metadata.type ---)")
            front, has_front = {}, False
        else:
            has_front = True
        name = front.get("name")
        if not has_front:
            pass
        elif not name:
            report.add("ERROR", where, "frontmatter has no name")
        elif name != path.stem:
            report.add("WARN", where, f"name '{name}' differs from the filename; [[links]] resolve by filename")
        description = front.get("description")
        if not has_front:
            pass
        elif not description or not isinstance(description, str):
            report.add("ERROR", where, "frontmatter has no description (it decides whether the memory is recalled)")
        elif len(description) > DESCRIPTION_MAX_CHARS:
            report.add("WARN", where, f"description is {len(description)} chars; keep it to one line under {DESCRIPTION_MAX_CHARS}")
        metadata = front.get("metadata") if isinstance(front.get("metadata"), dict) else {}
        mtype = metadata.get("type")
        if has_front and mtype not in VALID_TYPES:
            report.add("ERROR", where, f"metadata.type is {mtype!r}; expected one of {', '.join(VALID_TYPES)}")

        if not body.strip():
            report.add("ERROR", where, "empty body")
        if mtype in ("feedback", "project"):
            missing = [tag for tag in ("**Why:**", "**How to apply:**") if tag not in body]
            if missing:
                report.add("INFO", where, f"no {' / '.join(missing)} section; the reason is what lets a rule be applied to new cases")
        body_lines = [l for l in body.splitlines() if l.strip()]
        if len(body_lines) > BODY_MAX_LINES:
            report.add("INFO", where, f"{len(body_lines)} lines; probably more than one fact, consider splitting")

        for target in WIKILINK.findall(body):
            target = target.strip()
            if target in stems:
                if target != path.stem:
                    inbound[target] += 1
                    outbound[path.stem] += 1
            else:
                report.add("ERROR", where, f"broken link [[{target}]]")

        if FIGURE.search(body) and not ANY_DATE.search(body):
            report.add("WARN", where, "contains figures but no as-of date")

        modified = parse_day(metadata.get("modified", ""))
        in_text = latest_day(body + " " + str(description or ""), today)
        if modified:
            day, basis = modified, "metadata.modified"
        elif in_text:
            day, basis = in_text, "latest date in text"
        else:
            day, basis = dt.date.fromtimestamp(path.stat().st_mtime), "file mtime"
        age = (today - day).days
        limit = STALE_DAYS.get(mtype, 180)
        if age > limit:
            report.add("WARN", where, f"{age} days old ({basis}); {mtype or 'untyped'} memories get rechecked after {limit}")

        # metadata.public: true declares the memory holds only public data (market prices,
        # published figures), so the personal-data heuristics are skipped for it.
        if str(metadata.get("public", "")).lower() not in ("true", "yes"):
            for label, lines in group_hits(privacy_hits(body, body_line)).items():
                report.add("WARN", where, f"privacy: {label} on line(s) {', '.join(map(str, lines))}; "
                                          "point to the domain skill instead of storing the value")

    audit_index(memory_dir, files, stems, report)

    isolated = [stem for stem, count in sorted(inbound.items()) if count == 0 and outbound[stem] == 0]
    if len(files) > 1 and isolated:
        shown = ", ".join(isolated[:10]) + (f" and {len(isolated) - 10} more" if len(isolated) > 10 else "")
        report.add("INFO", "memory", f"{len(isolated)} isolated (no [[links]] in or out): {shown}")

    words = {s: content_words(" ".join([s, str(parsed[s][0].get("description", "")), parsed[s][1]])) for s in parsed}
    pairs = sorted(similar_pairs(words, DUPLICATE_THRESHOLD), key=lambda x: -x[2])
    for a, b, overlap in pairs[:DUPLICATES_REPORTED]:
        report.add("WARN", f"{a}.md + {b}.md", f"wording overlaps {overlap:.0%}; likely the same fact twice, consider merging")
    if len(pairs) > DUPLICATES_REPORTED:
        report.add("WARN", "memory", f"{len(pairs) - DUPLICATES_REPORTED} more likely-duplicate pairs not listed; "
                                     "merge the ones above and rerun")
    return len(files)


def similar_pairs(sets, threshold):
    """Pairs with Jaccard >= threshold, without comparing every pair.

    Prefix filtering: order each set's words rarest-first. Two sets can only reach
    the threshold if they share a word within their first len - ceil(t*len) + 1
    words, so only those words are indexed and only pairs sharing one are verified.
    Every reported pair is verified exactly; the cap below trades a little recall for speed.
    """
    df = {}
    for ws in sets.values():
        for w in ws:
            df[w] = df.get(w, 0) + 1
    order = {k: sorted(ws, key=lambda w: (df[w], w)) for k, ws in sets.items() if ws}
    index, out = {}, []
    for k in sorted(order, key=lambda k: len(order[k])):
        ws = order[k]
        # The exact prefix is about half the words, and common words make candidate lists
        # grow with the corpus. Near-duplicates share their rarest words, so index only the
        # PREFIX_CAP rarest: near-linear at any size, at the cost of rarely missing a pair.
        prefix = min(len(ws) - math.ceil(threshold * len(ws)) + 1, PREFIX_CAP)
        cands = set()
        for w in ws[:prefix]:
            cands.update(index.get(w, ()))
        for c in cands:
            a, b = sets[k], sets[c]
            if min(len(a), len(b)) < threshold * max(len(a), len(b)):
                continue   # Jaccard can't reach the threshold
            overlap = len(a & b) / len(a | b)
            if overlap >= threshold:
                out.append((*sorted((k, c)), overlap))
        for w in ws[:prefix]:
            index.setdefault(w, []).append(k)
    return sorted(out)


def audit_index(memory_dir, files, stems, report):
    index = memory_dir / INDEX_NAME
    if not index.exists():
        report.add("ERROR", INDEX_NAME, "missing; without it no memory is surfaced at session start")
        return
    text = read_text(index)
    lines = text.splitlines()
    if len(lines) > INDEX_MAX_LINES:
        report.add("WARN", INDEX_NAME, f"{len(lines)} lines; the index is loaded every session, keep it under {INDEX_MAX_LINES}")
    seen = {}
    for number, line in enumerate(lines, 1):
        for _title, target in POINTER.findall(line):
            stem = Path(target).stem
            if "/" in target or stem not in stems:
                report.add("ERROR", INDEX_NAME, f"line {number} points to {target}, which does not exist")
            if stem in seen:
                report.add("WARN", INDEX_NAME, f"line {number} repeats the pointer to {target} (first on line {seen[stem]})")
            seen.setdefault(stem, number)
        if len(line) > POINTER_MAX_CHARS:
            report.add("WARN", INDEX_NAME, f"line {number} is {len(line)} chars; a pointer is one short line")
    unlisted = [p for p in files if p.stem not in seen]
    if unlisted:
        # Not an error: mem-fusion recalls every memory on matching prompts. MEMORY.md is the
        # small set loaded every session, so at scale most memories are deliberately unlisted.
        report.add("INFO", INDEX_NAME, f"{len(unlisted)} of {len(files)} memories have no pointer; they are recalled "
                                       "by mem-fusion when relevant. List only what every session needs")
    for label, hit_lines in group_hits(privacy_hits(text)).items():
        report.add("WARN", INDEX_NAME, f"privacy: {label} on line(s) {', '.join(map(str, hit_lines))}")


# ------------------------------------------------------------------- lessons
# One lesson = one self-contained block = one chunk for the derived vector
# index. The heading carries the stable id; every other fact is a field.

LESSON_HEAD = re.compile(r"^###\s+(L-\d+)\s*[·|]\s*([\w/-]+)\s*[·|]\s*(.+?)\s*$")
LESSON_ID = re.compile(r"^L-\d{4}$")
FIELD = re.compile(r"^\s*-\s+\*\*([a-z_]+):\*\*\s*(.*)$")


def split_triggers(value):
    return [t.strip().strip("\"'“”").strip() for t in value.split(";") if t.strip()]


def parse_guard(text):
    """A guard line as ({"tools": [...], "pattern": "..."}, problems), where problems is a list of
    (severity, message). The first item is None when the guard cannot be used."""
    m = GUARD.match(text.strip())
    if not m:
        return None, [("ERROR", "guard must be '<Tool> ~ <regular expression>', e.g. 'Bash ~ git push .*--force'")]
    tools, pattern = [t.strip() for t in m.group(1).split("|")], m.group(2).strip()
    if len(pattern) > GUARD_PATTERN_MAX:
        return None, [("ERROR", f"guard expression is {len(pattern)} characters; keep it under {GUARD_PATTERN_MAX}")]
    try:
        compiled = re.compile(pattern, re.IGNORECASE)
    except re.error as e:
        return None, [("ERROR", f"guard expression does not compile: {e}")]
    problems = [("WARN", "guard expression matches the empty string, so it fires on every call of its tool")] \
        if compiled.search("") else []
    return {"tools": tools, "pattern": pattern}, problems


def parse_lessons(text):
    lessons, current, section, last_key = [], None, "", None
    review_days = []
    fenced = False
    for number, line in enumerate(text.splitlines(), 1):
        if line.lstrip().startswith("```"):
            fenced = not fenced
            continue
        if fenced:
            continue
        if line.startswith("## "):
            section, current = line[3:].strip().lower(), None
            continue
        if line.startswith("### ") and section.startswith("lessons"):
            head = LESSON_HEAD.match(line)
            current = {"id": head.group(1) if head else f"line {number}", "bad_header": head is None,
                       "domain": head.group(2) if head else "", "title": head.group(3) if head else "",
                       "fields": {}, "line": number, "lines": [line]}
            lessons.append(current)
            last_key = None
            continue
        if section.startswith("review log"):
            cells = [c.strip() for c in line.strip().strip("|").split("|")]
            if line.strip().startswith("|") and cells and parse_day(cells[0]):
                review_days.append(parse_day(cells[0]))
            continue
        if current is None:
            continue
        field = FIELD.match(line)
        if field:
            last_key = field.group(1)
            current["fields"][last_key] = field.group(2).strip()
            current["lines"].append(line)
        elif line.startswith((" ", "\t")) and line.strip() and last_key:
            current["fields"][last_key] += " " + line.strip()  # indented continuation
            current["lines"].append(line)
        elif line.strip():
            current = None  # anything else ends the block: one lesson, one chunk
    return lessons, review_days


def audit_lessons(path, memory_dir, today, report):
    stats = {"active": 0, "promoted": 0, "retired": 0, "recurring": 0, "open": 0,
             "last_review": None, "rules": [], "chunks": []}
    if not path.exists():
        report.add("INFO", path.name, "no lessons ledger found; skipping")
        return stats
    text = read_text(path)
    where = path.name
    lessons, review_days = parse_lessons(text)
    memory_stems = {p.stem for p in memory_dir.glob("*.md")} if memory_dir.is_dir() else set()
    all_ids = [l["id"] for l in lessons if not l["bad_header"]]
    seen_ids = set()
    for lesson in lessons:
        tag = f"{where} {lesson['id']}"
        if lesson["bad_header"]:
            report.add("ERROR", tag, "heading does not match '### L-0000 · domain · title'")
            continue
        if not LESSON_ID.match(lesson["id"]):
            report.add("ERROR", tag, "id must be L- plus four digits (L-0001); ids are index keys, so they never change or get reused")
        if lesson["id"] in seen_ids:
            report.add("ERROR", tag, "duplicate lesson id")
        seen_ids.add(lesson["id"])
        fields = lesson["fields"]
        for name in LESSON_FIELDS:
            if not fields.get(name):
                report.add("ERROR", tag, f"missing field '{name}'")
        unknown = sorted(set(fields) - set(LESSON_FIELDS) - set(LESSON_OPTIONAL))
        if unknown:
            report.add("WARN", tag, f"unknown field(s): {', '.join(unknown)}")

        for name in ("date", "as_of"):
            value = fields.get(name)
            if value:
                day = parse_day(value)
                if day is None or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
                    report.add("ERROR", tag, f"{name} must be exactly YYYY-MM-DD")
                elif day > today:
                    report.add("ERROR", tag, f"{name} is in the future")
        date, as_of = parse_day(fields.get("date", "")), parse_day(fields.get("as_of", ""))
        if date and as_of and as_of < date:
            report.add("ERROR", tag, "as_of is earlier than date")

        status = fields.get("status", "")
        if status and status not in LESSON_STATUSES:
            report.add("ERROR", tag, f"status is '{status}'; expected one of {', '.join(LESSON_STATUSES)}")

        triggers = split_triggers(fields.get("triggers", ""))
        if fields.get("triggers"):
            if not 1 <= len(triggers) <= TRIGGERS_MAX:
                report.add("ERROR", tag, f"{len(triggers)} triggers; give 1 to {TRIGGERS_MAX}, separated by ';'")
            for trigger in triggers:
                if len(trigger.split()) > TRIGGER_MAX_WORDS or len(trigger) > TRIGGER_MAX_CHARS:
                    report.add("WARN", tag, f"trigger of {len(trigger.split())} words; keep each a short phrase "
                                            f"(up to {TRIGGER_MAX_WORDS} words) worded like a prompt or task")
                elif len(trigger.split()) < 2:
                    report.add("WARN", tag, "one-word trigger; too vague to match a prompt reliably")

        superseded = fields.get("superseded_by", "")
        if superseded and superseded != "none":
            if not LESSON_ID.match(superseded):
                report.add("ERROR", tag, "superseded_by must be 'none' or a lesson id")
            elif superseded == lesson["id"] or superseded not in all_ids:
                report.add("ERROR", tag, f"superseded_by {superseded} is not another lesson in this ledger")
            elif status != "retired":
                report.add("WARN", tag, "superseded_by is set but status is not retired; two live lessons would both be injected")

        seen_text = fields.get("seen", "")
        seen_match = re.match(r"(\d+)\b", seen_text)
        if seen_text and not seen_match:
            report.add("ERROR", tag, "seen must start with a count, e.g. '1 (last 2026-12-06)'")
        seen = int(seen_match.group(1)) if seen_match else 1
        last_seen = parse_day(seen_text) or date

        guard = None
        if fields.get("guard"):
            guard, problems = parse_guard(fields["guard"])
            for severity, message in problems:
                report.add(severity, tag, message)

        stats["chunks"].append({
            "id": lesson["id"], "domain": lesson["domain"], "title": lesson["title"], "guard": guard,
            "status": status, "as_of": fields.get("as_of", ""), "date": fields.get("date", ""),
            "superseded_by": None if superseded in ("", "none") else superseded,
            "triggers": triggers, "rule": fields.get("rule", ""),
            "rule_home": fields.get("rule_home", ""), "text": "\n".join(lesson["lines"]),
        })
        if status not in ("active", "promoted"):
            if status == "retired":
                stats["retired"] += 1
            continue
        stats[status] += 1
        stats["rules"].append((lesson["id"], lesson["domain"], fields.get("rule", "")))
        if fields.get("open_item"):
            stats["open"] += 1
        if seen >= 2:
            stats["recurring"] += 1
            if status == "active":
                report.add("WARN", tag, f"seen {seen} times and still only in the ledger; promote the rule to a permanent home")
            else:
                report.add("INFO", tag, f"seen {seen} times; if it recurred after promotion, its home is not being read at the point of use")

        home = fields.get("rule_home", "")
        has_home = False
        for target in WIKILINK.findall(home):
            has_home = True
            if memory_stems and target.strip() not in memory_stems:
                report.add("WARN", tag, f"rule_home [[{target.strip()}]] is not in the memory directory")
        for raw in re.findall(r"`([~/][^`\s]+)`", home):
            has_home = True
            if not Path(raw).expanduser().exists():
                report.add("WARN", tag, f"rule_home {raw} does not exist")
        if status == "promoted" and home and not has_home:
            report.add("ERROR", tag, "promoted, but rule_home names no memory ([[name]]) or file path (`~/...`)")
        if as_of and (today - as_of).days > RECHECK_AFTER_DAYS:
            report.add("INFO", tag, f"as_of is {(today - as_of).days} days old; confirm it still holds, then update as_of or retire")
        if last_seen and (today - last_seen).days > RETIRE_AFTER_DAYS and status == "active" and not fields.get("open_item"):
            report.add("INFO", tag, f"not seen for {(today - last_seen).days} days; promote or retire")

    if stats["active"] > ACTIVE_LESSONS_MAX:
        report.add("WARN", where, f"{stats['active']} active lessons; promote or retire down to {ACTIVE_LESSONS_MAX}")
    for label, hit_lines in group_hits(privacy_hits(text)).items():
        report.add("WARN", where, f"privacy: {label} on line(s) {', '.join(map(str, hit_lines))}; "
                                  "the ledger describes mistakes, not values (and it will be embedded)")
    if review_days:
        stats["last_review"] = max(review_days)
        gap = (today - stats["last_review"]).days
        if gap > REVIEW_EVERY_DAYS:
            report.add("WARN", where, f"last self-review was {gap} days ago; the monthly review is due")
    else:
        report.add("INFO", where, "review log is empty; no self-review recorded yet")
    return stats


# ---------------------------------------------------------------------- main

def default_lessons():
    env = os.environ.get("MFL_LESSONS")
    return Path(env) if env else Path.home() / ".claude" / "mem-fusion" / "lessons.md"


def default_memory_dir():
    env = os.environ.get("MFL_MEMORY_DIR")
    if env:
        return Path(env)
    home = Path.home()
    return home / ".claude" / "projects" / str(home).replace("/", "-") / "memory"


def main(argv=None):
    parser = argparse.ArgumentParser(description="Read-only audit of Claude's memory directory and lessons ledger.")
    parser.add_argument("--memory-dir", type=Path, default=default_memory_dir())
    parser.add_argument("--lessons", type=Path, default=default_lessons())
    parser.add_argument("--today", help="YYYY-MM-DD, for testing age checks")
    parser.add_argument("--brief", action="store_true", help="active lessons and a one-line summary only")
    parser.add_argument("--strict", action="store_true", help="exit 1 if any ERROR is found")
    parser.add_argument("--dump-lessons", action="store_true", help="print lessons as JSON chunks and exit")
    args = parser.parse_args(argv)

    today = parse_day(args.today) if args.today else dt.date.today()
    if today is None:
        parser.error("--today must be YYYY-MM-DD")
    memory_dir = args.memory_dir.expanduser()
    report = Report()
    memory_count = 0
    if memory_dir.is_dir():
        memory_count = audit_memory(memory_dir, today, report)
    else:
        report.add("ERROR", str(memory_dir), "memory directory not found")
    stats = audit_lessons(args.lessons.expanduser(), memory_dir, today, report)

    errors, warnings, infos = (report.count(s) for s in ("ERROR", "WARN", "INFO"))
    review = f"{(today - stats['last_review']).days}d ago" if stats["last_review"] else "never"
    metrics = (f"date={today} memories={memory_count} errors={errors} warnings={warnings} info={infos} "
               f"lessons_active={stats['active']} promoted={stats['promoted']} retired={stats['retired']} "
               f"recurring={stats['recurring']} open_items={stats['open']} last_review={review}")

    if args.dump_lessons:
        print(json.dumps(stats["chunks"], indent=2, ensure_ascii=False))
        return 1 if (args.strict and errors) else 0
    if args.brief:
        print(f"Lessons to apply ({stats['active'] + stats['promoted']} live; full ledger: {args.lessons}):")
        for lesson_id, domain, rule in stats["rules"]:
            print(f"- {lesson_id} [{domain}] {rule}")
        print(f"Memory health: {metrics}")
        if errors or stats["recurring"]:
            print("Run the full audit and fix what it reports before relying on memory.")
    else:
        print(f"Memory audit (read-only) | {memory_dir}")
        print(f"Lessons ledger           | {args.lessons}")
        for severity in ("ERROR", "WARN", "INFO"):
            rows = [(w, m) for s, w, m in report.items if s == severity]
            if rows:
                print(f"\n{severity} ({len(rows)})")
                for where, message in rows:
                    print(f"  {where}: {message}")
        if not report.items:
            print("\nNo findings.")
        print(f"\nSummary: {metrics}")
    return 1 if (args.strict and errors) else 0


if __name__ == "__main__":
    sys.exit(main())
