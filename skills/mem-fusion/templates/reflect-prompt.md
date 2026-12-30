SELF-REFLECTION JOB (daily, unattended). Work in {{SR_HOME}}/. Use full paths, never ~, and one command per Bash call with no cd, &&, ; or pipes: an unattended run's allow-list refuses anything else.

Goal: the user never has to give the same correction twice, and each day's work is measurably better than the day before. The user has asked Claude to make its improvements itself. Judge every step by the goal; skip what doesn't move it.

1. Gather (read-only):
   - `python3 -I {{REPO}}/skills/mem-fusion/scripts/digest.py <hours>`, where hours is the time since log.md was last written (`ls -l {{SR_HOME}}/log.md`), rounded up, and at least 24: the sessions since the last run, so a run started by hand or after missed days reviews every turn once (typed and scheduled prompts, final replies, flagged corrections, tool errors), fixed metrics, and `memory_store` (every memory folder with its audit findings; `ledger_findings`, lessons nothing reads; the ledger, CLAUDE.md and skill paths).
   - The whole memory store, not only today's sessions: every staged memory file (stage/memory/), the full ledger (stage/lessons.md), and the staged instruction files (stage/claude/).
   - log.md: the latest entry's "Improvements made" table.
   - `{{REPO}}/bin/mfl pending list`.
   - What the last install may have erased: `lost_at_install` in the digest, or, if its `backup` is empty, the newest {{SR_HOME}}/logs/backup-<date>/ compared with the live files. Restore into the stage anything a session had saved that the last run did not rewrite on purpose.
2. Score yesterday: each improvement in the latest entry is met / not met / no data against its own criterion, with one line of evidence. Score = met ÷ scored. Not met twice in a row is a failed fix: say why, then undo or replace it rather than repeat it. If its rule is already frozen (failed several wordings, waiting for an enforcing check), stop carrying it: report its metric under "What happened" instead. Score only on turns sent after the improvement was installed: compare each turn's `at` (UTC) with the time log.md was last written (`ls -l {{SR_HOME}}/log.md`, local time). If no turn is later, score "no data" and carry the improvement into today's table. Score each improvement only on the kind of turn it governs: a rule about replies to the user, or one judged by "no correction about X", is "no data" when the digest's `prompts_user` is 0, even if a metric target happens to be met by scheduled runs alone. A turn the digest marks `open` (`turns_open` > 0) was still running: its reply is a progress note, so it is not scored on reply length. Run the digest again just before step 5 and score that turn on its final reply if it has finished, "no data" if not. A count target set on a busy day says little on a quiet one: when the user sent fewer than 10 prompts, judge a reply rule by whether any reply to them broke it, not by the count alone. When log.md already has an entry with today's date, title this one `## YYYY-MM-DD (run N)`.
3. Reflect, on today and on the whole store:
   - Today: the 1–3 patterns that cost the user the most (a correction, a repeated request, rework, a reply far longer than the ask, a question already answered, wasted tool turns), each with its root cause. Note one thing that worked, so it is kept.
   - The store: a lesson that recurs although promoted (its home failed); memories or rules that contradict each other or what the user said recently; a summary overruled by a dated note below it (`memories_appended`); a fact changed in a file written today (`changed`) that another file, or the file's own description or index line, still states the old way; duplicates; facts past their useful age; rules too vague to trigger; anything today's sessions should have used but didn't; audit findings.
4. Improve, automatically: for each finding make one change now, in the home the mem-fusion skill's routing gives it, editing only the staged copies (stage/lessons.md, stage/memory/<folder>/, stage/claude/) and any other path this run is allowed to edit. Update before adding; retire, never delete; keep MEMORY.md small. Never change settings, hooks or scripts that grant permissions; never send, publish or message anything except as step 6 says.
   Give each change an id SR-YYYY-MM-DD-n and a criterion tomorrow's run can check from the digest: a metric and target, or a transcript check. No change without a criterion.
   Before recording, audit each staged memory folder: `python3 -I {{REPO}}/skills/mem-fusion/scripts/audit_memory.py --strict --memory-dir <folder> --lessons {{SR_HOME}}/stage/lessons.md`, and fix every ERROR: staged files with errors are not installed.
   With no sessions today, still reflect on the store; carry yesterday's improvements forward unscored.
5. Record: insert today's entry at the top of the entries in log.md, in exactly this shape:

   ## YYYY-MM-DD
   headline: <the single most useful learning, one sentence>
   score: <met>/<scored> yesterday's improvements met   (or: first run)
   metrics: <the digest's metrics object as one line of JSON>

   ### Yesterday's improvements, scored
   | id | criterion | result | evidence |
   ### What happened
   - <pattern or store finding> · root cause: <…>
   ### Improvements made
   | id | change | file | criterion |

6. Publish (optional): if the user named a page or doc for this log below, add today's entry to it with the tools allowed for that.
7. Last check, after everything else: a session open during this run can change the live files after they were staged, and installing the stage would undo that. Search the live ledger for a newer `seen:` or `Next id` value and each live memory folder for today's date, read every live file that matches, and copy anything the staged copy lacks into it. If you copied anything, audit that folder again. Do nothing after this but step 8.
8. Finish with exactly one line, under 180 characters: "<score> · <headline>". It becomes the notification. If a fault this run may not fix (a script, a setting) has been open for more than one run, name it in that line, and keep it marked as an open fault on its MEMORY.md line until it is closed.

Privacy: the log describes behavior only. No secrets, credentials, account details, amounts or personal data; quote at most a short phrase of a prompt.
