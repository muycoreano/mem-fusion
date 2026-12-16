---
name: self-reflection
description: Optional mem-fusion add-on. A daily, unattended self-review in which Claude reads the day's sessions and its whole memory store, finds what cost the user most, fixes the rules itself, and scores each fix the next day against a stated criterion. Use it when the user asks to set up, run, tune or read the self-reflection job or its log, asks "how are you improving", "what did you learn", or wants Claude to review and improve its own work on a schedule.
---

# Self-reflection

mem-fusion makes sure a correction is recorded and brought back when it matters. Self-reflection closes the loop: once a day it checks whether the recorded rules actually changed behavior, and changes them when they didn't. Every improvement carries a criterion, and the next run scores it. An improvement that misses twice is undone or replaced, not repeated.

It is optional and needs the mem-fusion skill and hooks installed.

## The daily loop

| Step | What | Uses |
|---|---|---|
| Gather | The sessions since the last entry (at least 24 hours) and the whole memory store | `scripts/digest.py`: transcripts, the correction detector from `mfl.capture`, the mem-fusion audit on every memory folder |
| Score | Yesterday's improvements against their own criteria | `log.md` |
| Reflect | Today's costliest patterns and their root causes; the store's contradictions, stale facts, duplicates, recurring lessons, rules that never trigger | The ledger, memory, CLAUDE.md, skills |
| Improve | One change per finding, in the home the mem-fusion routing gives it, each with a checkable criterion | Staged copies, audited before install |
| Record | One entry in `log.md`, newest first | |
| Notify | One line: score and headline | Desktop notification |

**Metrics** (from `digest.py`, comparable day to day):
- `prompts_user`: prompts the user typed, out of `prompts` (which also counts scheduled jobs and `injected` prompts: text nobody typed that arrives in a user's session after a reply, such as a background agent's report);
- `replies_ending_in_question`: replies in the user's sessions whose last character is a question mark. Each sends the user back for a turn; read them and count how many asked for a step that was plainly part of the task;
- `corrections`: corrections in prompts the user typed (scheduled prompts are never counted);
- `replies_over_150_words`, `reply_words_median`, and `turns_open`: turns still running, left out of both;
- `linked_replies_over_100_words`: replies that link to their result and still run long, which usually means the reply restates what the link holds;
- `tool_errors`, and `tool_errors_refused`: the share that were permission refusals, each a lost turn in an unattended run that a better-worded job prompt avoids;
- `audit_errors`, `audit_warnings`, `lessons_recurring` across the store;
- `memories_appended`: memory files with a dated section or bullet newer than their own `as_of`, or whose last line is a dated bullet (an append that also moved `as_of` to the same day). Sessions tend to add "- <date>: ..." notes at the bottom while the summary at the top still states the old fact, and the next session acts on the summary. Each one is named in the findings; fix it by rewriting the lines the note overrules and moving `as_of`, not by deleting the note.

A good criterion names one of these with a target ("replies_over_150_words ≤ 2"), or a check a reader of the transcripts can settle ("no correction about X"). Pick the narrowest metric the change can move: a fix to job prompts is judged by `tool_errors_refused`, not by all tool errors, which include network faults no rule prevents.

Every turn in the digest carries the time it was sent (`at`). An improvement is scored only on turns sent after it was installed, which is the time the previous entry was written, not its date: a run made just after midnight leaves a full day of turns to score that evening. Turns that a resumed or forked session repeats in a second transcript file are counted once. A reply is paired with the prompt its transcript record descends from, so two processes writing one session file do not swap replies, and text injected before a turn has replied (a skill reload, a hand-back) stays inside that turn instead of taking its reply. A background task's notification that arrives after the reply (an artifact or job watcher firing) opens its own `injected` turn, so the answer to it does not overwrite the reply to the user's prompt. A prompt typed while a turn is running is stored as a list of text blocks and is read like any other.

When a rule has failed under several wordings while it was in context every time, another wording is not a fix. Say so in the entry, stop editing the rule, and name the check that would enforce it where the reply or action is made (a hook, a test, a gate), even when installing that check is outside what the run may change. Once that is said, stop carrying the rule as an improvement too: a frozen rule re-scored "not met" every day drags the score down without anything left to change, and hides whether the day's actual changes worked. Move it to a watched metric named in "What happened" (its value and trend each day) until the check exists, and score it again only when something new is installed.

An improvement is also scored only on the kind of turn it governs. A rule about how Claude replies to the user, or one judged by the absence of a correction, is "no data" on a day when `prompts_user` is 0: scheduled jobs running cleanly cannot show that it held, and counting it as met inflates the score. A rule about job prompts is scored on the scheduled turns.

A turn still running when the digest is made is marked `open` and counted in `turns_open`. Its last text is a progress note, not a final reply, so it is left out of the reply-length metrics; without this, a long build in progress reads as a short reply and a brevity rule scores "met" on it. The run makes the digest again just before recording and scores the turn then, or "no data" if it is still open.

A count target ("≤ 2 long replies") fits the day it was set on. On a day with few prompts from the user, one broken reply can be every reply and still pass the count, so on such days a reply rule is judged by whether any reply broke it.

## Why staged copies

An unattended Claude Code run can't write under `~/.claude`. So `run.sh` copies the files the run may change (the ledger, every non-empty memory folder, and any `SR_TARGETS` such as `CLAUDE.md` or a skill) into `stage/`. Claude edits those, and after the run `run.sh`:
1. audits every staged memory folder with the ledger;
2. if the audit passes, backs up each live file it will replace to `logs/backup-<date>/`;
3. installs what changed.

A staged set with audit errors is not installed, and the run exits 2. Every change can be reverted from the backup.

The stage is a snapshot. A session open during the run can add to a live memory or raise a lesson's count after it was staged, and installing the stage would undo that. So before it finishes, the run searches the live ledger and memory folders for anything written that day and copies what the staged copies lack into them.

## Install

```
mkdir -p ~/.local/share/mem-fusion/self-reflection
~/code/mem-fusion/skills/self-reflection/scripts/run.sh     # first run creates PROMPT.md and log.md there, then runs
```

`PROMPT.md` in the working folder is yours to edit: add what this user cares about, the files the run may change, and where to publish the log (step 6). The runner fills `{{SR_HOME}}` and `{{REPO}}`.

Configuration, all optional:

| Variable | Default | Meaning |
|---|---|---|
| `SR_HOME` | `~/.local/share/mem-fusion/self-reflection` | Working folder: PROMPT.md, log.md, logs/ |
| `SR_TARGETS` | `CLAUDE.md` | Files under `~/.claude` the run may change besides the ledger and memory (always included), staged and installed |
| `SR_EDIT` | none | Other paths it may edit in place, as permission globs |
| `SR_TOOLS` | none | Extra tools to allow, e.g. a docs connector's read and update tools to publish the log |

Schedule it daily. On macOS, a launchd agent (`~/Library/LaunchAgents/<label>.plist`) with `ProgramArguments` set to `run.sh` and a `StartCalendarInterval` of one evening time; launchd runs a missed job when the machine wakes. Elsewhere, cron:

```
7 21 * * *  SR_HOME=$HOME/.local/share/mem-fusion/self-reflection $HOME/code/mem-fusion/skills/self-reflection/scripts/run.sh
```

Pick an evening time so the day's sessions are in. It can also be run by hand instead of on a schedule: the digest window is the time since the last entry, so nothing is skipped or reviewed twice.

## Boundaries

- The run changes only the staged files, its own log and prompt, and any paths named in `SR_EDIT`. It never changes settings, hooks or the scripts that grant its permissions. It never sends, publishes or messages anything except where `PROMPT.md` says to publish the log.
- Memories and lessons are retired, never deleted.
- The log describes behavior only: no secrets, account details, amounts or personal data.
- When a reflection conflicts with what the user said, the user wins. Record the conflict instead of resolving it quietly.
