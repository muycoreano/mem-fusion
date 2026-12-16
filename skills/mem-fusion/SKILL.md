---
name: mem-fusion
description: Correction capture and long-term memory discipline for Claude Code, working with the mem-fusion hooks. Use it the moment the user corrects you or repeats themselves ("that's wrong", "no", "I told you before", "you keep doing this", "stop"), when a `<mem-fusion-correction>` note appears, when SessionStart lists pending corrections, whenever the user asks you to remember, learn, stop or improve something, for any retrospective or "what did you get wrong", and before you save, merge or delete a memory. Also use it on your own initiative when you notice you repeated an error, contradicted a memory, quoted a figure you cannot source, or found two sources that disagree. If in doubt, load it: an unrecorded correction is one the user has to make again. It is also the one skill for everything else mem-fusion does, so load it to upgrade mem-fusion ("upgrade mem-fusion", "get the latest"), to audit memory, to set up or run self-reflection, and whenever the user assigns a mem-fusion development role ("you are the architect", "you're the engineer") or asks to brief, review or land mem-fusion work. `/mem-fusion <capability>` starts one by name: audit, upgrade, reflect, dev, creative. Creative mode is experimental and only the user starts it, by typing `/mem-fusion creative <problem>`; never begin it yourself.
---

# mem-fusion

Each session starts with no recollection of the last one. What the user taught you survives only if it is written somewhere a later session will read at the moment it matters. This skill is the discipline for that: notice the error, fix it now, record the cause, put the prevention rule where it will be read, and check later that it worked. The mem-fusion hooks then index what you write and bring it back on matching prompts.

The test of the whole system: **the user never has to give the same correction twice.**

## Capabilities

This is the only mem-fusion skill. The body below is the core, which every session needs. The rest is read only when it applies: open the file named here, then follow it.

| Capability | When | Read |
|---|---|---|
| Corrections, the ledger, sourced claims, memory hygiene, other sessions | Always: this file | (below) |
| Audit | The user asks for a memory audit, or `/mem-fusion audit` | "Audit and review" below; run `scripts/audit_memory.py` |
| Upgrade | The user asks to upgrade or update mem-fusion, or `/mem-fusion upgrade` | `CHANGELOG.md` at the top of the mem-fusion checkout, section "How to upgrade (for an AI agent)". Never reinstall from `INSTALL.md` to upgrade |
| Self-reflection | The user asks to set it up, run it or change it; `/mem-fusion reflect` (run `mfl reflect`); a session start says a run is due; or you are the unattended run | `references/reflect.md` |
| Development roles | The user assigns architect or engineer, or asks to brief, review or land mem-fusion work; `/mem-fusion dev` | `references/dev.md` |
| Creative mode (experimental) | Only when the prompt starts with `/mem-fusion creative` and a `<mem-fusion-far>` block arrived | `references/creative.md` |

When the skill is started as `/mem-fusion <word> …`, the first word picks the row. With no word, or one that is not in the table, carry on with the core.

## Where things live

| What | Path | Notes |
|---|---|---|
| Lessons ledger | `~/.claude/mem-fusion/lessons.md` (`MFL_LESSONS`) | Source of truth for mistakes and their rules. You edit it |
| Memory files | `~/.claude/projects/<home-slug>/memory/*.md` (`MFL_MEMORY_DIR`) | Claude Code auto-memory, index in `MEMORY.md` |
| Audit | `scripts/audit_memory.py` in this skill | Read-only report on both |
| Search index | `~/.local/share/mem-fusion/index.db` | Derived; never edit; `mfl index --full` rebuilds it |
| CLI | `mfl` in the mem-fusion checkout (`bin/mfl`) | `search`, `stats`, `pending`, `backfill` |

## How the hooks talk to you

- **SessionStart** injects every live lesson rule and lists corrections from earlier sessions that were never recorded.
- **UserPromptSubmit** injects matching lessons and memories in `<mem-fusion-recall>`. Treat them as leads with an as-of date, not as sources: confirm a fact before stating it. When the prompt reads as a correction, it adds `<mem-fusion-correction>`: record it this turn, or ignore the note if the message is not a correction.
- **Stop** queues any flagged correction unless this session itself then wrote the ledger or a memory file. A write by another session or by Claude Desktop does not count. Clear the queue with `mfl pending resolve <P-id> <L-id>` after recording, or `mfl pending dismiss <P-id>` for a false alarm.

## When the user corrects you

Do all of it in the same turn. A correction saved "later" is usually never saved.

1. **Fix the work first.** The right answer matters more than an account of the wrong one. No apology paragraph.
2. **Find the cause, not just the symptom.** What let the error through: an unlabeled assumption, a stale snapshot, a memory you did not read, a figure recalled instead of looked up, a question already answered? The cause decides the rule.
3. **Check whether you already knew.** Search the ledger and memory (`mfl search "…" --all`). If the lesson exists, this is a recurrence: raise `seen`, set `as_of` to today, and treat its current home as not working (see Promotion).
4. **Route the rule to the home that owns it** (table below), then add or update the ledger entry pointing to it.
5. **Tell the user in one or two lines** what changed and where it was saved:

```
Corrected: <what is now true, with source and date>.
Saved: <file or memory>; lesson L-00NN.
```

### Where a correction goes

| What was corrected | Home | Approval |
|---|---|---|
| A fact, figure or input that a domain skill or project file owns | That file, with a dated change note; then redo or flag what used the old value | None; same turn |
| How the user wants to be worked with | A `feedback` memory | None |
| A fact about the user or a project's state | A `user` or `project` memory | None |
| Where something lives (file, system, URL) | A `reference` memory | None |
| A rule or procedure inside one domain | That domain's skill | Draft it; install after the user approves |
| A behavior that applies everywhere | `~/.claude/CLAUDE.md` | Draft it; install after the user approves |
| A mistake in your own process | The ledger, plus one of the homes above for the rule | None for the ledger |

Put a rule where it will be read at the point of use, and store each fact once: if a value lives in a domain file, a memory points to it rather than repeating it, because two copies drift and the stale one gets quoted.

## The lessons ledger

Add an entry when the user corrects you, when you catch your own error, or when you find a trap in the data that would produce a wrong answer (two records that disagree, a result that outlived its inputs). Don't add entries for things that merely could go wrong.

One lesson is one block, readable on its own, because each block is indexed as one chunk:

```
### L-0001 · domain · short title
- **date:** YYYY-MM-DD            when it happened
- **as_of:** YYYY-MM-DD           when last confirmed still true
- **status:** active | promoted | retired
- **seen:** 1 (last YYYY-MM-DD)
- **triggers:** phrase; phrase    1-3 situations, worded like a prompt or task
- **what_went_wrong:** ...
- **root_cause:** ...
- **rule:** ...                   one or two sentences that stand alone
- **rule_home:** [[memory-name]] or `path` (section)
- **superseded_by:** none
- **open_item:** ...              optional
- **guard:** Bash ~ git push .*--force     optional: the tool call the rule is about
```

- **id:** take "Next id" from the top of the ledger and advance it. Ids are index keys: never renumber or reuse one.
- **status:** `active` means the rule lives only in the ledger; `promoted` means it also lives in its permanent home; `retired` means it no longer applies. Active and promoted lessons are injected at every session start.
- **triggers** are what gets embedded and matched against prompts. Write the situation ("quoting results from an old model run"), not the moral ("be careful with numbers"), which matches everything and therefore nothing.
- **rule** must be useful when injected into a session with no other context.
- **guard** is for a rule about one recognizable action. Write `<Tool> ~ <regular expression>`; several tools are `Edit|Write ~ ...`. The expression is searched, ignoring case, in the command for Bash, the file path for Edit and Write, and the whole input as JSON for any other tool. When a session is about to make a matching call, that call is refused once with the rule as the reason, and the same call sent again goes through; each lesson does this once per session. Keep the expression narrow: one that matches ordinary calls costs a refused call in every session. Add a guard only when the rule was in context and still not followed, or when the action cannot be undone.

**Promotion.** Promote a rule when it has been seen twice, when a single occurrence could cost money, affect health or reach someone else, or when the user said to remember it: write it into its home, set `rule_home`, set status `promoted`. If a promoted lesson recurs, its home failed: find out why (not loaded for that task, buried, vague, contradicted) and fix that instead of adding a second copy.

**Retirement.** Retire a lesson when what it guards against can no longer happen, or set `superseded_by` when a newer lesson replaces it. Leave the block in place so the id and history survive. The audit lists candidates. Retired and superseded items drop out of search entirely, so retiring freely keeps recall sharp as the ledger grows; only the most recently confirmed live rules are injected at session start (up to a fixed size), and the rest come back when a prompt matches them.

After editing the ledger, run the audit so a malformed block is caught before it is indexed. The index picks up the change at the end of the turn.

## Working alongside other sessions

Several sessions can run at once on the same store. Work that spans sessions is a **workstream**: a `project` memory with `work: open` and a `## Steps` checklist. `mfl` below is `bin/mfl` in the mem-fusion checkout.

- **When to make one:** only when work will outlive this session: the user asks for a handoff, you pause with steps left, or the user says to. Don't make one for a task this session will finish. `mfl work new <name> "<goal>" "<step 1>" "<step 2>" ... [--resource path:<file>]`. Steps run in order by default; add `--parallel` when they don't depend on each other, so that two sessions can each take one. Add `- touches: <resource>` under a step for what it writes (`path:<file>`, `artifact:<id>`).
- **Before working on a step, claim it:** `mfl work next <name>`, or `mfl work claim <name> <n>`. The claim covers the step and everything it touches. It is renewed while you work and lapses after 20 idle minutes.
- **Finish it:** `mfl work done <name> <n> "<one-line result>"`. The result is what the next session reads first, so make it the outcome and its check.
- **Stopping early:** `mfl work release <name> <n> "<handoff note>"`, or `mfl work block <name> <n> "<question>"` when it waits on the user.
- **A blocked write** ("claimed by another session") means another session is on it. Don't work around it with Bash. Tell the user, or pick another step. Take it over with `mfl work steal` only when the user says so.
- SessionStart lists open workstreams, and recall adds a workstream's board when a prompt matches it. `mfl work ls` shows the board at any time.

## Keeping claims honest

A plausible wrong number is worse than "unknown", because the user has no reason to check it.

| Kind | Meaning | In the answer |
|---|---|---|
| Sourced | Seen this session in a file or tool result, or said by the user | The value with its source and as-of date |
| Inferred | Derived or estimated from sourced facts | Marked "inferred", "assumed" or "estimate", with the basis |
| Unknown | Neither | "Unknown", plus what would settle it |

Your recall, a memory, a skill snapshot, a recalled item and a subagent's summary are leads, not sources. Before asserting something from one of them, check its age and recheck against a live source when one is in reach; otherwise say "as of <date>, not rechecked".

Separate **model inputs** (a rate, a horizon: choose a central value, label it ASSUMED, carry on) from **facts of record** (a balance, a date, what the user said, whether something happened: look it up or say unknown; never estimate).

Before sending numbers the user may act on: confirm the origin, the date, that no input changed since the figure was produced, the arithmetic (recompute with a tool), and that no two sources disagree. If two do, show both and say which you used.

## Memory hygiene

**Write** a memory when the user states a preference, a fact about themselves, a decision or a project's state that a later session would otherwise have to ask for, or when they say to remember something. Don't write what the code, a skill or a domain file already records.

**Before writing, search.** Update an existing memory rather than appending a contradiction; merge duplicates; delete what is wrong or finished, and remove its `MEMORY.md` pointer and links. A fix that follows directly from what the user just said needs no approval. Audit-driven merges and deletions: list them one line each and wait for a yes, because a deleted memory can't be recovered.

**Format:** one fact per file; filename equals `name`; a one-line `description`; `metadata.type` of `user`, `feedback`, `project` or `reference`; optional `as_of`, `status: retired` and `superseded_by`, and `public: true` for a memory that holds only public data such as market prices (the audit then skips its personal-data checks); a body with the fact, then `**Why:**` and `**How to apply:**`; `[[links]]` to related memories. Give anything that can change an absolute as-of date.

**`MEMORY.md` stays small.** It is loaded into every session and truncated when long, so it can't list thousands of memories, and it doesn't need to: mem-fusion recalls any memory when a prompt matches it. Keep a pointer line only for memories every session needs (who the user is, standing preferences, active projects), and keep the file under about 150 lines. When it grows past that, remove the least general pointers; the memories themselves stay and are still recalled.

**Privacy.** Memories and lessons are injected into sessions and embedded, so they hold no secrets, credentials, account identifiers or sensitive values. State what and where, and point to the controlled file for the value.

## Audit and review

```
python3 -I <this skill>/scripts/audit_memory.py            # full report (read-only)
python3 -I <this skill>/scripts/audit_memory.py --brief    # live lessons + one-line summary
```

It checks frontmatter, index pointers, broken links, likely duplicates, age by type, figures without dates, privacy heuristics (line and category only, never the value) and the ledger's schema. `--strict` exits non-zero on errors; `--dump-lessons` prints the ledger as JSON for the indexer.

| When | What |
|---|---|
| Start of work in a domain | Read that domain's live lessons |
| After any correction | The same-turn protocol above |
| Weekly | Run the audit; fix errors; propose merges and deletions |
| Monthly | Promote what recurred, retire what no longer applies, refresh `as_of`, chase `open_item`s, look for lessons sharing one root cause, trim `MEMORY.md` to what every session needs, add a row to the ledger's review log |

**Retrospective.** When a task went wrong (a correction, a rerun, a wrong figure caught late), write the ledger entry before closing and tell the user in one line. Skip it on clean tasks.

**Don't re-ask.** Before asking the user anything, check memory, the ledger and the relevant skill. Asking for something they already gave is the most visible sign that memory isn't working.

## Boundaries

- This skill writes to the ledger and to memory. Changes to other skills, `CLAUDE.md`, settings or hooks are drafted and installed only after the user approves.
- The audit is read-only by design; an auditor that edits can't be trusted to report.
- Nothing here overrides the user's instructions or a domain skill. When a lesson conflicts with one, raise it rather than resolving it quietly.
