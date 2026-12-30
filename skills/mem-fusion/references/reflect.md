# Self-reflection

mem-fusion makes sure a correction is recorded and brought back when it matters. Self-reflection closes the loop: when enough has been learned, at most once a day, it checks whether the recorded rules actually changed behavior, and changes them when they didn't. Every improvement carries a criterion, and the next run scores it. An improvement that misses twice is undone or replaced, not repeated.

Part of the mem-fusion skill. It is optional and needs the hooks installed. Use this file when the user asks to set up, run or change self-reflection, and during the run itself.

## The loop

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
- `memories_changed`, and `changed` under each memory folder: the memory files written in the window. A session that changes a fact usually updates the file it is working in and leaves the old value standing in others (a renamed file, a retired process, a rule that removed a state). For each fact those files changed, grep the whole store, the ledger and the instructions for the old value and rewrite every line that still states it. Start with each changed file's own summary: its `description`, the date on its "Current state" heading and its line in MEMORY.md are written once and rarely revisited, so they keep the old version, status or list after the body has moved on (a description naming the release before last; "no pull requests open" while one waits). Then check the files that link to it.
- `lessons_unread`, and `ledger_findings` under `memory_store`: lessons in the ledger that nothing reads, because the block sits under a heading other than "## Lessons" or reuses an id. The audit and the recall index skip them without a warning, so a lesson recorded the day of a correction can stay invisible to every later session. The usual cause is layout: a session appends a lesson at the end of the file, and a section that ends the file (a review log) captures it. Move each block under Lessons, give a reused id the next free one, and keep the Lessons section last in the file so appends land inside it. Target: 0.
- `lines_lost_at_install`, and `lost_at_install` under `memory_store`: headings, bold paragraphs, bullets and table rows that are in the newest install backup and no longer in the live file. Most are lines the run rewrote on purpose. Read them for the other kind: something a session saved while the run was going, which the install then erased (a decision, a handoff, an index pointer). Nothing else shows that loss, because the store reads as consistent afterwards and every later session is told the older version. Restore each one from the backup. The digest looks for backups in `SR_HOME`, or in the current folder when it holds PROMPT.md and `logs/`; if `backup` comes back empty, compare the newest `logs/backup-<date>/` with the live files by hand.

A good criterion names one of these with a target ("replies_over_150_words ≤ 2"), or a check a reader of the transcripts can settle ("no correction about X"). Pick the narrowest metric the change can move: a fix to job prompts is judged by `tool_errors_refused`, not by all tool errors, which include network faults no rule prevents.

Every turn in the digest carries the time it was sent (`at`). An improvement is scored only on turns sent after it was installed, which is the time the previous entry was written, not its date: a run made just after midnight leaves a full day of turns to score that evening. Turns that a resumed or forked session repeats in a second transcript file are counted once. A reply is paired with the prompt its transcript record descends from, so two processes writing one session file do not swap replies, and text injected before a turn has replied (a skill reload, a hand-back) stays inside that turn instead of taking its reply. A background task's notification that arrives after the reply (an artifact or job watcher firing) opens its own `injected` turn, so the answer to it does not overwrite the reply to the user's prompt. A prompt typed while a turn is running is stored as a list of text blocks and is read like any other.

When a rule has failed under several wordings while it was in context every time, another wording is not a fix. Say so in the entry, stop editing the rule, and name the check that would enforce it where the reply or action is made (a hook, a test, a gate), even when installing that check is outside what the run may change. Once that is said, stop carrying the rule as an improvement too: a frozen rule re-scored "not met" every day drags the score down without anything left to change, and hides whether the day's actual changes worked. Move it to a watched metric named in "What happened" (its value and trend each day) until the check exists, and score it again only when something new is installed.

An improvement is also scored only on the kind of turn it governs. A rule about how Claude replies to the user, or one judged by the absence of a correction, is "no data" on a day when `prompts_user` is 0: scheduled jobs running cleanly cannot show that it held, and counting it as met inflates the score. A rule about job prompts is scored on the scheduled turns.

A turn still running when the digest is made is marked `open` and counted in `turns_open`. Its last text is a progress note, not a final reply, so it is left out of the reply-length metrics; without this, a long build in progress reads as a short reply and a brevity rule scores "met" on it. The run makes the digest again just before recording and scores the turn then, or "no data" if it is still open.

A count target ("≤ 2 long replies") fits the day it was set on. On a day with few prompts from the user, one broken reply can be every reply and still pass the count, so on such days a reply rule is judged by whether any reply broke it.

## Why staged copies

An unattended Claude Code run can't write under `~/.claude`. So `reflect.sh` copies the files the run may change (the ledger, every non-empty memory folder, and any `SR_TARGETS` such as `CLAUDE.md` or a skill) into `stage/`. Claude edits those, and after the run `reflect.sh`:
1. audits every staged memory folder with the ledger;
2. if the audit passes, backs up each live file it will replace to `logs/backup-<date>/`;
3. installs what changed.

A staged set with audit errors is not installed, and the run exits 2. Every change can be reverted from the backup.

The stage is a snapshot. A session open during the run can add to a live memory or raise a lesson's count after it was staged, and installing the stage would undo that. So the run's very last action, after recording and publishing, is to search the live ledger and memory folders for anything written that day and copy what the staged copies lack into them. Done earlier, the check misses whatever a session saves while the log is being written. It narrows the gap and does not close it: a file saved between the check and the install is still overwritten, which is why the next run compares the backup with the live files (`lost_at_install`). Closing it belongs in the runner, outside what a run may change: keep an untouched copy of the stage, and at install skip or merge any live file that no longer matches it.

## Install

```
mkdir -p ~/.local/share/mem-fusion/self-reflection
~/code/mem-fusion/skills/mem-fusion/scripts/reflect.sh     # first run creates PROMPT.md and log.md there, then runs
```

`PROMPT.md` in the working folder is yours to edit: add what this user cares about, the files the run may change, and where to publish the log (step 6). The runner fills `{{SR_HOME}}` and `{{REPO}}`.

Configuration, all optional:

| Variable | Default | Meaning |
|---|---|---|
| `SR_HOME` | `~/.local/share/mem-fusion/self-reflection` | Working folder: PROMPT.md, log.md, logs/ |
| `SR_TARGETS` | `CLAUDE.md` | Files under `~/.claude` the run may change besides the ledger and memory (always included), staged and installed |
| `SR_EDIT` | none | Other paths it may edit in place, as permission globs |
| `SR_TOOLS` | none | Extra tools to allow, e.g. a docs connector's read and update tools to publish the log |

## When a run starts

**If nothing was learned, there is nothing to reflect on.** A run reviews what the store took in since the last one, so what starts it is the number of memories and lessons that are new or changed since then. Nothing is scheduled: a clock runs on a day that taught nothing and waits until evening on a day with eleven corrections. Time is only a limit, one start per calendar day.

`MFL_REFLECT`, set where the hooks get their environment, chooses what happens when that count reaches the threshold:

| `MFL_REFLECT` | When a run is due |
|---|---|
| `off` (default) | Nothing. A run happens only when someone starts it |
| `ask` | The next session start tells the assistant how many items are new; the assistant tells the user and runs `mfl reflect` on their word |
| `auto` | The run starts by itself, detached, when a session ends (or at the next session start if one was never closed). The hook's status line says so |

| Variable | Default | Meaning |
|---|---|---|
| `MFL_REFLECT_THRESHOLD` | `5` | New or changed memories and lessons that make a run due |
| `MFL_REFLECT_CMD` | the bundled `scripts/reflect.sh` | The program a run starts: your own wrapper, for example one that sets the `SR_*` variables |

What counts: each live memory or lesson whose content differs from the baseline the last successful run saved, once, however often it changed. A lesson that recurred counts through its `as_of`, which moves to the day it recurred. Workstream memories, retired and superseded items and the pending-correction queue do not count. The run's own edits are in the new baseline, so they never count toward the next run. The first check after turning a mode on saves a baseline and starts nothing. A run that fails is not tried again that day and is due again the next.

The default is `off` because a run spends model tokens and changes rules with nobody watching.

By hand, always:

```
~/code/mem-fusion/bin/mfl reflect            # start a run now, whatever the mode and the count
~/code/mem-fusion/bin/mfl reflect --status   # the mode, what is new or changed, the last start and its result
```

`mfl reflect` runs in the foreground and counts as that day's start. If a run is already going it starts nothing and exits 1. The digest window is the time since the last log entry, so nothing is skipped or reviewed twice whenever a run starts.

## Boundaries

- The run changes only the staged files, its own log and prompt, and any paths named in `SR_EDIT`. It never changes settings, hooks or the scripts that grant its permissions. It never sends, publishes or messages anything except where `PROMPT.md` says to publish the log.
- A fault the run finds but may not fix (a script, a setting) needs an owner, or it stays broken while each run records it again. A note inside a long memory is not enough: a session that is already open never rereads it. Put it on that memory's line in MEMORY.md, marked as an open fault with where the fix is described, and name it in the notification line on every run until it is closed. Then remove the marker.
- Memories and lessons are retired, never deleted.
- The log describes behavior only: no secrets, account details, amounts or personal data.
- When a reflection conflicts with what the user said, the user wins. Record the conflict instead of resolving it quietly.
