# Changelog

Every release of mem-fusion, newest first. Each version has two parts:

- **What changed** (`Added`, `Changed`, `Fixed`, `Removed`).
- **Upgrade to this version:** the exact steps that take an install from the version before it to this one, and how to check the result.

Version numbers only go forward. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## How to upgrade (for an AI agent)

This file is the only upgrade procedure. Do not reinstall from `INSTALL.md` to upgrade, and do not guess steps from the code.

Paths below are the standard install's: the checkout is `~/code/mem-fusion` and the venv is `~/.local/share/mem-fusion/venv`. On a Grok Bot computer read them as `/workspace/mem-fusion` and `/workspace/mem-fusion/.venv`, and load `/workspace/mem-fusion-store/env.sh` first.

1. **Read the installed version before changing anything.**

   ```bash
   grep -oE '[0-9]+\.[0-9]+\.[0-9]+' ~/code/mem-fusion/mfl/__init__.py
   ```

   No checkout: this is a new install, so follow [INSTALL.md](INSTALL.md) instead. No `mfl/__init__.py`, or a version below 1.0: follow [UPGRADE-TO-V1.x-FROM-V0.x.md](UPGRADE-TO-V1.x-FROM-V0.x.md) first, then come back here.

2. **Get the new code.** Stop and tell the user if the checkout has local changes or the pull is not a fast-forward.

   ```bash
   git -C ~/code/mem-fusion status --porcelain
   git -C ~/code/mem-fusion pull --ff-only
   ```

3. **Read this file again from the new checkout**, then list every version above the one you read in step 1. Tell the user the two version numbers and which steps will need them, before running any.

4. **Run each of those versions' "Upgrade to" sections, oldest first.** Do not skip a version. Use the rows for your surface (Claude Code, Claude Desktop, Grok Bot, ChatGPT via Codex) and ignore the others. If a step fails, stop and report it; do not go on to the next version.

5. **A step marked `User:` is the user's.** It changes something only they may change: `settings.json` and hooks, a standing instruction, an installed extension, a scheduled job. Show the exact change and make it only after they say yes, or hand it to them when only they can do it.

6. **Check the result** with the version's "Check" line, then with the three checks every upgrade ends on:

   ```bash
   grep -oE '[0-9]+\.[0-9]+\.[0-9]+' ~/code/mem-fusion/mfl/__init__.py              # the new version
   ~/code/mem-fusion/bin/mfl stats                                    # items as before; the index rebuilds itself if its format changed
   echo '{"session_id":"upgrade-check"}' | ~/.local/share/mem-fusion/venv/bin/python -I ~/code/mem-fusion/bin/mfl hook SessionStart
   ```

   The last prints `mem-fusion ▸ active · N items indexed · …`. On a surface without hooks, call `memory_rules` instead.

7. **Report** to the user: the version before and after, the steps done, the steps waiting on them, and what the checks printed.

Rules that hold in every upgrade:

- Never delete or rewrite the lessons ledger or the memory files. They are the user's and the only copy.
- The index (`index.db`) and the claims file (`coord.db`) are derived. Deleting either is safe and never part of an upgrade unless a step says so.
- There is no unreleased state: every merge to `main` is a release, and its release commit follows the merge at once.

---

## [1.3.15] — 2026-12-30

**ChatGPT support through local Codex.** Codex can share a Markdown store with Claude, recall saved rules and flag corrections that still need attention. This integration requires local hooks. It does not run in a ChatGPT browser chat. [PR #54](https://github.com/muycoreano/mem-fusion/pull/54) · 287 tests.

### Added

- [Setup and troubleshooting for Codex](https://github.com/muycoreano/mem-fusion/blob/v1.3.15/INSTALL.md#chatgpt-with-local-codex), including how to connect to an existing store.
- [Paired benchmark and reproduction steps](https://github.com/muycoreano/mem-fusion/blob/v1.3.15/TEST-RESULTS.md#chatgpt-via-codex). In one run, ChatGPT-authenticated Codex followed 12 of 12 synthetic conventions with mem-fusion context and 0 of 12 without it. All rules fit in the opening context. The comparison measures adherence to supplied rules.

### Fixed

- The Stop hook could queue a correction after Codex had already saved it. For transcripts with a `codex-tui` session header, Stop now matches write destinations to changed files. Reading a file another session changed or writing a similarly named backup leaves the reminder pending. A script that constructs a path dynamically can still leave an extra reminder.

### Upgrade to 1.3.15

From 1.3.14. No index rebuild or data migration is required.

| Surface | Steps |
|---|---|
| ChatGPT via Codex, hooks already configured | Pull the release. Keep the existing hooks and store. |
| Adding Codex to an existing store | After pulling, follow [Connect Codex](https://github.com/muycoreano/mem-fusion/blob/v1.3.15/INSTALL.md#connect-codex). User approval is required before changing hooks. |
| Claude Code, Claude Desktop, Grok Bot | Nothing beyond the pull. |

Check that `mfl/__init__.py` reports 1.3.15. From the checkout, run the isolated Codex tests with the project’s Python environment. All five should pass.

```bash
~/.local/share/mem-fusion/venv/bin/python -I -m unittest discover -s tests -p test_e2e.py -k Codex
```

## [1.3.14] — 2026-12-30

Self-reflection finds text that its own install erased, and names a fault it may not fix until it is closed. Design note for Claude Code's cloud memory. 279 tests.

### Added
- **The self-reflection digest lists lines lost at install** (`skills/mem-fusion/scripts/digest.py`): `lines_lost_at_install`, with the lines under `memory_store.lost_at_install`. A heading, bold paragraph, bullet or table row that is in the newest install backup and no longer in the live file was either rewritten on purpose or saved by a session while the run was going and then erased. Only a reader can tell which, so the run reads the list and restores the second kind.
- **Design: mem-fusion with Claude Code's cloud memory** ([docs/design/cloud-memory.md](docs/design/cloud-memory.md)). When memory is kept on the Claude account, the local folder is moved away and sessions reach notes only through memory tools, so recall, the Stop hook and self-reflection lose their source. The design keeps a local read-only mirror built by a hook that watches those tool calls, a private folder for notes that must not leave the machine, and a notice when the switch happens. Proposed, nothing built.

### Changed
- **The run's check of the live files is its last action** (`templates/reflect-prompt.md` step 7, `references/reflect.md`). Done before the log was written, it missed whatever a session saved meanwhile.
- **A fault the run may not fix gets an owner** (`references/reflect.md` Boundaries, prompt step 8): it is marked as an open fault on its `MEMORY.md` line and named in the notification on every run until it is closed.
- The digest's correction detector also matches "incorrect", "doesn't make sense" and "redo it".

### Upgrade to 1.3.14

From 1.3.13.

| Surface | Steps |
|---|---|
| Claude Code | Nothing beyond the pull. If self-reflection is set up, copy the new prompt steps into your `PROMPT.md` by hand: the run does not replace a prompt you may have edited (compare with `skills/mem-fusion/templates/reflect-prompt.md`) |
| Claude Desktop, Grok Bot | Nothing beyond the pull |

Check: `mfl/__init__.py` holds 1.3.14. `python3 -I skills/mem-fusion/scripts/digest.py 24` prints `lines_lost_at_install`.

## [1.3.13] — 2026-12-26

Self-reflection reports lessons that nothing reads. 279 tests.

### Added
- **The self-reflection digest counts unread lessons** (`skills/mem-fusion/scripts/digest.py`): `lessons_unread`, with each case in `ledger_findings`. A lesson block under any heading other than "## Lessons", or one that reuses an id, is skipped by the audit and by the index without a warning, so it is never recalled. This happens when a session appends a lesson at the end of a ledger whose last section is the review log. The reflection guide says to keep "## Lessons" as the ledger's last section.

### Upgrade to 1.3.13

From 1.3.12.

| Surface | Steps |
|---|---|
| Claude Code | Nothing beyond the pull. If your ledger's last section is not "## Lessons", move the review log above it, so that a lesson added at the end of the file is read |
| Claude Desktop, Grok Bot | Nothing beyond the pull; self-reflection does not run there |

Check: `mfl/__init__.py` holds 1.3.13. `python3 -I skills/mem-fusion/scripts/digest.py 24` prints `lessons_unread`.

## [1.3.12] — 2026-12-26

Grok Bot: how to keep an optional Ollama running across restarts. Documentation only. 279 tests.

### Added
- `INSTALL.md` G5a, "Optional: keep Ollama running across restarts". A Grok Bot computer has no systemd, so `ollama serve` does not come back after a restart and recall falls back to keywords. The section keeps Ollama under `/workspace/ollama`, adds a launcher that starts it only when nothing listens on port 11434, and a `.pth` hook in the venv that runs the launcher when `mfl mcp` starts. Both stay outside the tracked checkout, and `mfl` itself still does not start Ollama. It also describes an optional daily health-check routine. Reported working across a real restart of a Grok Bot computer on 2026-12-26; this project checked the hook's behaviour on macOS and did not run the launcher. (#50)
- G1, G4, G6, G7, G8, G9 and "Limits today" point to G5a; `docs/design/grok-bot.md` §9 notes it.

### Upgrade to 1.3.12

From 1.3.11.

| Surface | Steps |
|---|---|
| Claude Code, Claude Desktop | Nothing beyond the pull |
| Grok Bot | Nothing beyond the pull. Optional, and only where Ollama is installed on the bot's computer: `User:` follow G5a in `INSTALL.md` to add the launcher and the venv hook, and create the health-check routine if wanted |

Check: `mfl/__init__.py` holds 1.3.12.

## [1.3.11] — 2026-12-24

Three follow-ups to section indexing: one long file can no longer crowd others out of a search, a file name can no longer look like a section, and the scorecard measures sectioned recall. 279 tests.

### Fixed
- **A long file could fill a search before other files were looked at.** Search read the best 20 rows by meaning and by keyword, and every section of a file carries the file's description, so a 30-section file matching one word took all 20 keyword places. Search now reads up to 160 rows in one query and stops at the row that brings the 20th file. When the first 20 rows are 20 files, the result is as before. Cost at 37,680 rows: search 59 to 66 ms. A file with more than about 140 matching sections can still crowd the list. (#49, closes #48)
- **A file named like a section** (`plan#2.md`) shared an index key with section 2 of `plan.md`, and each overwrote the other. Section keys are now `memory:<stem>/<n>`; "/" cannot be in a file name.

### Added
- **Two gated scorecard metrics on long memories** (`eval/quality/`): `recall.section_first`, the first hit is the section holding the answer, and `recall.section_shown`, the injected text contains the answer. Both 17 of 18, gated at 0.94. With one row per file, as before 1.3.8, the injected text contained the answer for 13 of 18.

### Upgrade to 1.3.11

From 1.3.10.

| Surface | Steps |
|---|---|
| Claude Code | Nothing beyond the pull. The index format changed again, so the next session start rebuilds it from the files |
| Claude Desktop, Grok Bot | Pull, then restart the `mem-fusion` server. The first call rebuilds the index |

Long memory files count as changed for self-reflection once more, because their section keys changed. With `MFL_REFLECT=auto`, a store with five or more long files starts one run at the next session end.

Check: `mfl/__init__.py` holds 1.3.11. `mfl stats` shows `memories_live` as before and `missing_vectors` 0 once embedding has finished. The test suite reports 279 tests, all passing.

## [1.3.10] — 2026-12-24

The README says where mem-fusion works: Claude Code, Claude Desktop and Grok Bot. Documentation only. 276 tests.

### Changed
- `README.md`: the opening line names Claude and Grok. A new section, "Where it works", compares the three assistants: how each connects, what is automatic and what the assistant must call, how search works without Ollama, which store each uses, and what this project tests itself (Grok Bot support is reported from live deployments, not tested here). Install has a prompt for Claude Desktop and one for Grok Bot.
- The repository's description and topics on GitHub name Claude and Grok, and no longer name parts removed in 1.0.

### Upgrade to 1.3.10

From 1.3.9.

| Surface | Steps |
|---|---|
| Claude Code, Claude Desktop, Grok Bot | Nothing beyond the pull |

Check: `mfl/__init__.py` holds 1.3.10.

## [1.3.9] — 2026-12-24

A field report from a Grok Bot deployment is in the test results. Documentation only. 276 tests.

### Added
- `TEST-RESULTS.md`, "Grok Bot: built-in memory versus mem-fusion": ten questions on one live deployment, 1 pass with the built-in memory and 8 with mem-fusion 1.3.3 in keyword-only mode. Reported in #46 and not reproduced by this project. Its one miss was the 700-character cut that 1.3.6 and 1.3.8 fixed.

### Upgrade to 1.3.9

From 1.3.8.

| Surface | Steps |
|---|---|
| Claude Code, Claude Desktop, Grok Bot | Nothing beyond the pull |

Check: `mfl/__init__.py` holds 1.3.9.

## [1.3.8] — 2026-12-24

A long memory file is indexed by section, so recall returns the part that matched. 276 tests.

### Changed
- **A memory file longer than 700 characters is one index row per section**, each with its own embedding and keyword entry. Before, the file was one row: one embedding stood for all of it, only its first 6,000 characters were embedded, and recall could show one stretch of it. Sections are cut at Markdown headings, then at blank lines, then at line breaks, then at sentence ends; a code block or a table is never split. A file of 700 characters or fewer, and every lesson, is one row as before, and its recall tag is unchanged. (#47, closes #44)
- **Recall shows the matched section** with the file's name and first line: `<memory name="…" section="3/9" heading="…">`. A recall holds at most one section of a file, so a long file cannot take every place; a session gets the file's other sections on later prompts. Tried on a real store with real embeddings: 100 items became 390 rows, the best match's similarity rose on most of 24 queries, and a recall showed 44 distinct sources against 38 before.
- **An edit embeds only the sections whose text changed.** A section that moved, or a file whose date alone changed, keeps its vectors; so does a lesson whose date or status changed.
- Counts are per file: `mfl stats` `items` and `memories_live`, the SessionStart line and "stored N update(s)". `mfl stats` adds `memory_sections_live`, the number of index rows. Creative mode offers a file once, by its first section. Self-reflection counts a changed file once.
- The index is larger: about 4 rows per memory file on a real store. `eval/scale_bench.py --long F` measures it: at 10,000 memories with a third of them long, 37,680 rows, 61 ms per prompt and 159 MB.

### Upgrade to 1.3.8

From 1.3.7.

| Surface | Steps |
|---|---|
| Claude Code | Nothing beyond the pull. The index format changed, so the next session start rebuilds it from the files (seconds for a few hundred memories; embedding finishes in the background on a large store) |
| Claude Desktop, Grok Bot | Pull, then restart the `mem-fusion` server (restart Claude Desktop, or reconnect the connector on Grok Bot). The first call rebuilds the index |

Every item counts as changed for self-reflection once after this upgrade. With `MFL_REFLECT=auto`, the next session end starts one run; tell the user to expect it.

Check: `mfl/__init__.py` holds 1.3.8. `mfl stats` shows `memories_live` as before the upgrade, `memory_sections_live` at or above it, and `missing_vectors` 0 once embedding has finished. The test suite reports 276 tests, all passing.

## [1.3.7] — 2026-12-24

Every version is now a tag and a GitHub release. 253 tests.

### Added
- **`scripts/gh_release.sh <version>`** tags the release commit `v<version>` and publishes the GitHub release, with that version's section of this file as the notes. The newest version is marked Latest. `--notes <version>` prints the notes and changes nothing. Running it twice for one version changes nothing, and it refuses a tag that already names another commit.
- Tags and GitHub releases for every version from 1.0.0 to 1.3.6, each on its release commit. Before this the repository's Releases page showed only `v0.1.0`.

### Changed
- The landing step in the development guide (`skills/mem-fusion/references/dev.md`) ends with the script: a release is not cut until the Releases page shows it.
- Self-reflection guide and prompt: when a memory file changed, check its own description, the date on its "Current state" heading and its line in `MEMORY.md` first, since those keep the old value after the body has moved on.

### Upgrade to 1.3.7

From 1.3.6.

| Surface | Steps |
|---|---|
| Claude Code, Claude Desktop, Grok Bot | Nothing beyond the pull |

A checkout can now be put on an exact version with `git checkout v1.3.7`; upgrades still follow "How to upgrade" above and stay on `main`.

Check: `mfl/__init__.py` holds 1.3.7. `git tag -l 'v1.*'` lists every version in this file. The test suite reports 253 tests, all passing.

## [1.3.6] — 2026-12-17

Recall shows the part of a long memory or lesson that matched, not always its start. 252 tests.

### Fixed
- **A match far down a long item was ranked first and then left out.** Recall cut every item longer than 700 characters to its first 700. It now shows the stretch that holds the most of the query's words, behind the item's own first line (up to 120 characters), in both the prompt hook and the `memory_recall` tool. An item of 700 characters or fewer, an item whose matches are already in its first 700, and an item matched by meaning only (none of the query's words in it) are shown as before. One pass over the text: 0.6 ms for 17,000 characters. Tried on a real store: for a query whose words sat past the cut of a 2,200-character memory, the shown part went from two of the query's words to four. Not yet tried in a live Claude Desktop or Grok Bot session. (#45, part of #44)

### Changed
- Three long items no longer always fit in one recall: each may now be up to about 830 characters and the block limit stays at 1,800.

### Upgrade to 1.3.6

From 1.3.5.

| Surface | Steps |
|---|---|
| Claude Code | Nothing beyond the pull; hooks run the new code on the next prompt |
| Claude Desktop, Grok Bot | Pull, then restart the `mem-fusion` server (restart Claude Desktop, or reconnect the connector on Grok Bot) so `memory_recall` runs the new code |

Check: `mfl/__init__.py` holds 1.3.6. The test suite reports 252 tests, all passing.

---

## [1.3.5] — 2026-12-17

A design note only: how a group's shared memory keeps its index from growing with the group. 239 tests.

### Added
- `docs/design/replicated-memory.md` §15: groups and index growth. Sizing from the scale table, then six measures in order of payoff (index by scope, partition the vector table, a change log instead of a per-file scan, deduplicate on arrival, two-stage vector search, an approximate index), and a note on indexing memories by section. Nothing is built.

### Upgrade to 1.3.5

From 1.3.4.

| Surface | Steps |
|---|---|
| Claude Code, Claude Desktop, Grok Bot | Nothing beyond the pull |

Check: `mfl/__init__.py` holds 1.3.5. The test suite reports 239 tests, all passing.

---

## [1.3.4] — 2026-12-17

Grok Bot: a lesson guard can be mirrored as an Auto-review rule. Documentation only. 239 tests.

### Added
- **Grok Bot: lesson guards as an optional hard gate through Auto-review.** Grok Bot has no PreToolUse hook, so a lesson's `guard` line does nothing there by itself. The Grok Bot section of `INSTALL.md` gains G4a: a guarded lesson listed in `guards.json` can be mirrored as an Auto-review `ask_first` rule whose text starts with `mem-fusion L-00NN:`, so the action it is about waits for the user's approval. No code changed. The differences from the hook are listed there: it asks every time, matches plain language rather than the expression, does not cover direct file-edit tools, and is set up and cleaned up by hand. Not yet tried on a live Grok Bot account. (#43)

### Changed
- **Every merge to `main` is a release with its own number.** The changelog no longer has an `[Unreleased]` section and the roadmap no longer lists work "on main, not yet released": whatever is on `main` has a version. A test checks that the changelog's newest section is the version in `mfl/__init__.py`.

### Upgrade to 1.3.4

From 1.3.3.

| Surface | Steps |
|---|---|
| Claude Code, Claude Desktop | Nothing beyond the pull |
| Grok Bot | Nothing beyond the pull. `User:`, optional: for each guarded lesson you want hard-gated, accept the `ask_first` Auto-review rule the bot proposes as in `INSTALL.md` G4a |

Check: `mfl/__init__.py` holds 1.3.4, and `INSTALL.md` has a section "G4a. Optional: lesson guards as a hard gate through Auto-review". The test suite reports 239 tests, all passing.

---

## [1.3.3] — 2026-12-16

Lesson guards: a rule can be shown at the moment of the tool call it is about. 238 tests.

### Added
- **Lesson guards: a rule shown at the moment of the action it is about.** A lesson may carry one optional line, `- **guard:** <Tool> ~ <regular expression>` (for example `Bash ~ git push .*--force`, or `Edit|Write ~ \.env$`). When a session is about to make a tool call that matches, the PreToolUse hook holds that one call and gives the rule as the reason; the same call sent again goes through. Once per lesson per session; only live lessons; a workstream lease still wins. The expression is searched, ignoring case, in the command (Bash), the file path (Edit, Write, MultiEdit, NotebookEdit) or the whole input as JSON (other tools). The audit rejects an expression that does not compile or is over 300 characters and warns on one that matches everything; a slow expression is cut off after 50 ms and the call allowed. 200 guards add about 7 ms to a tool call. No lesson has a guard until you add one. Tried in a live headless session: the call was held once, the model applied the rule, and the same call then went through. (#29)

### Changed
- The roadmap moved from `docs/ROADMAP.md` and the README to `ROADMAP.md` at the top of the repository. It opens with every release and its date, what is on `main` without a number, and the plan, and it is corrected at every release.

### Upgrade to 1.3.3

From 1.3.2.

| Surface | Steps |
|---|---|
| Claude Code | Run `~/code/mem-fusion/bin/mfl index` once, which writes `guards.json` in the data folder. Nothing changes until a lesson is given a `guard` line. To add one, put `- **guard:** <Tool> ~ <regular expression>` in a lesson whose rule is about one recognizable action, then run the audit; the guard is live after the next index run (the end of the turn) |
| Claude Desktop, Grok Bot | Nothing beyond the pull. There is no PreToolUse hook there, so guards do not fire |

Check: `guards.json` exists in the data folder (`~/.local/share/mem-fusion/` unless `MFL_DATA_DIR` is set) and holds `[]` or one entry per guarded live lesson. The test suite reports 238 tests, all passing.

---

## [1.3.2] — 2026-12-16

Self-reflection starts itself. If nothing was learned there is nothing to reflect on, so what starts a run is the number of memories and lessons that are new or changed since the last one, not a clock. No scheduled job is needed. Off by default. 218 tests.

### Added
- **Self-reflection starts when enough was learned.** With `MFL_REFLECT=auto`, the `SessionEnd` hook (or the next `SessionStart`, for a session that was never closed) starts a run, detached, when `MFL_REFLECT_THRESHOLD` (default 5) memories and lessons are new or changed since the last successful run. At most one start per calendar day. The run's own edits, workstream memories, retired items and the pending queue do not count; a lesson that recurred counts through its `as_of`. `MFL_REFLECT=ask` only tells the assistant a run is due; `off`, the default, does nothing. Design: `docs/design/auto-reflection.md`. (#39)
- **`mfl reflect`** starts a run now, whatever the mode and the count, and counts as that day's start. `mfl reflect --status` shows the mode, the count against the threshold, the items that count, and the last start and how it ended. `mfl stats` shows the count. `/mem-fusion reflect` runs it from a session.
- **`MFL_REFLECT_CMD`**: the program a run starts. The default is the bundled `skills/mem-fusion/scripts/reflect.sh`; point it at your own wrapper if you have one.

### Changed
- The self-reflection text no longer says to schedule it. The runner sets `MFL_REFLECT_RUNNING=1`, so the run's own session never starts another.
- The skill says to set a lesson's `as_of` to today when it recurs, which is also what makes the recurrence count.

### Upgrade to 1.3.2

From 1.3.1.

| Surface | Steps |
|---|---|
| Claude Code, self-reflection not used | Nothing beyond the pull. The default mode is `off` |
| Claude Code, self-reflection run by hand or by a scheduled job | 1. Ask the user which they want: `off` (keep starting it themselves), `ask` or `auto`. 2. `User:` for `ask` or `auto`, add `"MFL_REFLECT": "auto"` (or `"ask"`) to the `env` block of `~/.claude/settings.json`; if the user has their own wrapper script around the runner, also `"MFL_REFLECT_CMD": "<full path to the wrapper>"`. 3. `User:` for `auto`, remove the scheduled job (launchd agent or cron line) that started self-reflection, or two things will start it. 4. Start a new session so the hooks get the setting. The first check saves a baseline and starts nothing |
| Claude Desktop | Nothing beyond the pull |
| Grok Bot | Nothing beyond the pull. There are no hooks there, so nothing starts by itself; `mfl reflect` needs Claude Code and does not apply |

Check: `~/code/mem-fusion/bin/mfl reflect --status` prints the mode and either a count against the threshold or "no baseline yet". With a mode set, end a session and run it again: it prints a count. The test suite reports 218 tests, all passing.

---

## [1.3.1] — 2026-12-16

One skill. Everything mem-fusion asks of an assistant is in `skills/mem-fusion/`, and this file became the upgrade procedure. No change to recall, capture or the store. 190 tests.

### Changed
- **One skill, `mem-fusion`, holds every capability.** `be-creative`, `self-reflection` and `mem-fusion-dev` are no longer separate skills: each is a part of `skills/mem-fusion/`, read only when it is asked for (`references/creative.md`, `references/reflect.md`, `references/dev.md`). One link installs everything. The skill's description covers all of their triggers, and `/mem-fusion <capability>` starts one by name: `audit`, `upgrade`, `creative`, `reflect`, `dev`.
- **`/be-creative <problem>` is now `/mem-fusion creative <problem>`.** The prompt hook answers to the new command only.
- **The self-reflection runner moved** from `skills/self-reflection/scripts/run.sh` to `skills/mem-fusion/scripts/reflect.sh`; `digest.py` sits beside it and the two templates are in `skills/mem-fusion/templates/`.
- `UPGRADE.md` is renamed `UPGRADE-TO-V1.x-FROM-V0.x.md`, which says what it is for: the one-time move from v0.x. Every other upgrade is in this file.
- **`CHANGELOG.md` is the upgrade procedure.** It opens with the steps an AI agent follows to upgrade an install, and every version now ends with an "Upgrade to" section: what to do on each surface, which steps are the user's, and how to check the result. `INSTALL.md` sends an existing install here in place of reinstalling.

### Removed
- `skills/be-creative/`, `skills/self-reflection/` and `skills/mem-fusion-dev/`.

### Upgrade to 1.3.1

From 1.3.0.

| Surface | Steps |
|---|---|
| Claude Code | 1. Remove the links to the three skills that no longer exist, where present: `for s in be-creative self-reflection mem-fusion-dev; do [ -L ~/.claude/skills/$s ] && rm ~/.claude/skills/$s; done`. Only links are removed; a real folder of that name is the user's and is left alone. 2. Make sure the one link is there: `ln -sfn ~/code/mem-fusion/skills/mem-fusion ~/.claude/skills/mem-fusion`. 3. Start a new session, or run `/hooks`, so the skill list reloads |
| Claude Code with self-reflection scheduled | `User:` in the scheduled job and in any wrapper script of the user's, change `skills/self-reflection/scripts/run.sh` to `skills/mem-fusion/scripts/reflect.sh`, and any other path under `skills/self-reflection/` to its new place under `skills/mem-fusion/`. Find them with `grep -rn "skills/self-reflection" ~/Library/LaunchAgents ~/.config 2>/dev/null; crontab -l | grep self-reflection`. The user's own folder with its prompt and log does not move |
| Anyone who typed `/be-creative` | Nothing to change; tell the user the command is now `/mem-fusion creative <problem>` |
| Claude Desktop | Nothing beyond the pull |
| Grok Bot | Nothing beyond the pull. The bot uses the server and its standing rule, not the skill |

Check: `ls -l ~/.claude/skills/ | grep mem-fusion` shows exactly one link, to `skills/mem-fusion`. The test suite reports 190 tests, all passing. `ls ~/code/mem-fusion/skills` shows only `mem-fusion`. `grep -rn "skills/self-reflection\|skills/be-creative\|skills/mem-fusion-dev" ~/Library/LaunchAgents 2>/dev/null` prints nothing. In a new session, `/mem-fusion creative a test problem` shows the status line `mem-fusion ▸ creative (experimental) · N distant memories`.

---

## [1.3.0] — 2026-12-15

Grok Bot compatibility. `mfl mcp` serves the store to an assistant that has no hooks, and Grok Bot is the first surface it was run on: reported working on a Grok Bot computer on 2026-12-14 and re-checked there on 2026-12-15. The same server and a package for Claude Desktop are included; the Desktop package has not yet been observed in Claude Desktop itself. This project does not test on Grok Bot.

### Added
- **`INSTALL.md` asks which assistant is installing.** A new Step 0 at the top asks the assistant reading the file which it is: Grok Bot follows the Grok Bot section and skips the standard install; Claude Code, Claude Desktop or anything else follows the standard install, which is unchanged. If the user says which one it is, that wins; if the reader is unsure, it asks the user. The Grok Bot section now uses `/workspace` paths and adds a shell helper, a JSON-RPC check of the server, how each hook is replaced by the standing rule, `mfl pending list` in the nightly routine, and its own troubleshooting and uninstall; its limits are updated for #33 and #34.
- **`mfl mcp`: Claude Desktop chat on the same store.** A local MCP server, standard library only, with four tools: `memory_rules` (what SessionStart injects), `memory_recall` (what the prompt hook injects, same gate), `memory_record` (a new lesson or memory; it only creates, and refuses anything the audit parser would not read back exactly) and `memory_flag` (queue a correction). What a chat records is recalled in Claude Code on the next prompt, and the other way round. Answers both generations of the protocol. (#23)
- **`desktop/`: the Desktop Extension package.** `desktop/build.py` writes `mem-fusion.mcpb` for this machine; `desktop/INSTRUCTIONS.md` is the text for Settings > Instructions for Claude; `INSTALL.md` has the steps. Not yet observed in Claude Desktop itself. (#24)
- **`mfl mcp` says which surface called.** `MFL_ROLE` in the server's environment (`desktop` in the Desktop package, `mcp` when unset) is stamped as the origin of every lesson, memory and queued correction it writes, in place of the fixed `desktop`; a malformed value stops the server before it answers, and no tool argument can set it. Each tool call writes one log line with the tool, the role, whether it failed and the time taken, never the question or what was recorded. 184 tests. (#31)
- **Install steps for Grok Bot.** `INSTALL.md` has a Grok Bot section: `mfl mcp` as a custom stdio MCP server on the bot's computer, a standing rule in place of hooks, a nightly index and audit, and the limits. Reported working by a live run on 2026-12-14; not tested by this project. `docs/design/grok-bot.md` records the probe answers. (#30) Its standing rule has the bot search three times with the topic reworded, which stands in for semantic search where no embedding model runs. (#35)

### Fixed
- `mfl/__init__.py` reported version 1.1.0 after 1.2.0 shipped.
- **A write by another session hid an unrecorded correction.** Stop treated any change to the ledger or the memory folder after a correction as that correction being recorded, so another session, the Desktop server or a scheduled job writing in that window meant it was never queued. Stop now needs one of the session's own tool calls, read from its transcript, to have written the changed file. With a Desktop client recording in the window, 12 of 12 corrections were hidden before and none after; on real transcripts 132 of 136 genuine shell writes are recognized. 174 tests. (#27)
- **Stop recognizes a recorded correction where file times are coarse.** Some Linux systems stamp files from a coarser clock than the one the correction is timed with, so a write made just after a correction could look older than it and the correction was queued although it had been recorded. A file time may now trail the correction by 20 ms; the session's own write is still required. Reported from one Linux computer, where 11 tests failed; not reproduced by this project. 177 tests. (#32)
- **A keyword match crowded out by near neighbours is injected.** A keyword hit below the vector top 20 now takes the vector rank its similarity would hold there, and is scored on both ranks; scored on the keyword rank alone it lost every slot to three vector-only neighbours. The suite's crowding scenario goes from 27 to 30 of 30; Corrected-Once with 400 unrelated memories from 8 to 9 of 12. (#22)

### Upgrade to 1.3.0

From 1.2.0.

| Surface | Steps |
|---|---|
| Claude Code | Nothing beyond the pull. No hook, setting or link changes |
| Claude Desktop (optional, new) | 1. `python3 ~/code/mem-fusion/desktop/build.py`. 2. `User:` open `desktop/dist/mem-fusion.mcpb` with Claude Desktop and paste `desktop/INSTRUCTIONS.md` into Settings > Instructions for Claude. Full steps: `INSTALL.md`, "Claude Desktop" |
| Grok Bot, new | Follow `INSTALL.md`, "Grok Bot" |
| Grok Bot, already running `mfl mcp` from an earlier checkout | 1. `User:` add `MFL_ROLE=grokbot` to the server entry's environment (G3). 2. `User:` replace each bot's standing rule with the text in G4, which now searches three times |

Check: the test suite reports 184 tests, all passing: `~/.local/share/mem-fusion/venv/bin/python -I -m unittest discover -s tests`. On Desktop or Grok Bot, ask "What are my memory rules?" and find `call tool=memory_rules role=…` in the log.

---

## [1.2.0] — 2026-12-13

Quality and recall. A test suite that gates every change, and the recall and detection fixes it led to. Built by two sessions, an engineer and a reviewing architect, through GitHub issues and pull requests.

### Added
- **Quality suite (`eval/quality/`):** one scorecard for recall, accuracy, learning, scale and parallel sessions on a labeled, invented corpus, replaying recorded `nomic-embed-text` vectors so it needs no Ollama. `thresholds.json` gates each number; `tests/test_quality.py` and `tests/test_e2e.py` run it and the CLI end to end (90 tests), and CI runs both on macOS and Linux for every pull request. Its first run found two defects, tracked as `known` in the thresholds: unrecorded corrections are lost when sessions end together, and SessionStart slows as the store grows.
- `skills/mem-fusion-dev/`: architect and engineer roles for developing mem-fusion in two sessions, coordinated through a workstream and a worktree per task.
- **Corrected-Once benchmark (`eval/corrected_once/`):** twelve synthetic cases run through `claude -p` with no memory, native auto memory, and native plus mem-fusion, at two store sizes. First results are in TEST-RESULTS.md: 1/12, 12/12 and 12/12 on a small store; native 5/12 and mem-fusion 8/12 with 400 unrelated memories.

### Fixed
- **Corrections were lost when sessions ended together.** The pending queue is now read, changed and written under a lock, through its own temp file. Twelve sessions ending at once: 0 lost (was up to 9 of 12). If the lock is busy for 5 s, Stop keeps the correction for the next Stop and carries on. (#9)
- **SessionStart slowed as the store grew.** The workstream board remembers which files it has read (table `work_seen` in `coord.db`) and reads only new or changed ones: about 80 ms at 10,000 memories, was about 370 ms. The first SessionStart on a new store still reads every file once. (#10)
- **One all-zero vector made every search raise.** Such an item is now left out of the vector ranking and can still match by keyword. (#11)
- **A workstream vanished when Claude Code's memory writer moved its `work` key under `metadata`.** The key is now read in either place and closed where it was found. (#12)
- **A stuck process could hang every `mfl work` command.** The workstream lock and the pending-queue lock now share one bounded wait (`coord.file_lock`): a command gives up after 5 s with a plain message, and SessionEnd after 1 s, still releasing its leases. (#15)
- **Recall fell as the store grew.** A memory that matched the prompt by keyword but ranked below the vector top 20 had no similarity, so the relevance gate always dropped it. Its similarity is now read directly. On the Corrected-Once store with 2,000 unrelated memories the prompt hook injects the right correction in 9 of 12 cases, up from 5; the suite's new crowding scenario goes from 0 to 27 of 30. (#19)

### Changed
- **Recall ranks by relevance and injects less that is unrelated.** The lesson boost and the age penalty were worth nine and fifteen ranks; they are now tie-breakers (`LESSON_BOOST` 1.01, `AGE_FLOOR` 0.96), so an older on-topic memory is no longer buried under fresh off-topic lessons. A relative gate (`VEC_REL_MARGIN` 0.12) drops hits much less similar than the best one. On the quality suite: recall 91% to 100% on prompts using the item's words, 52% to 62% on paraphrases, 80% to 100% with an outdated twin; precision 41% to 63%. On a private store: recall unchanged at 20 of 23, precision 45% to 51%. (#14)
- **The correction detector catches indirect and polite corrections** ("please use the template next time", "that was passing before your change", "the staging bucket, not production"). Sixteen new kinds, and two guards: a pattern can be told to ignore questions, or words the user is relaying from someone else. On 60 labeled messages written before the change and never tuned on, recall went from 7% to 87% and precision from 50% to 96%; on 229 real messages the flag rate went from 13% to 14%, both new flags genuine. (#16)
- The quality suite's three `known` notes are removed, so all of its gates fail the run.
- The suite's freshness check now fails when the age adjustment is switched off; the old pair passed either way. 124 tests. (#20)

### Upgrade to 1.2.0

From 1.1.0.

| Surface | Steps |
|---|---|
| Claude Code | Nothing beyond the pull. `coord.db` gains its new table on first use |
| Contributors (optional) | Link the developer skill: `ln -s ~/code/mem-fusion/skills/mem-fusion-dev ~/.claude/skills/mem-fusion-dev` |

Check: `~/code/mem-fusion/bin/mfl pending list` runs, and a session start prints its status line in well under a second.

---

## [1.1.0] — 2026-12-13

Verified live: with the hooks installed, an edit to a file claimed by another session was denied, and a subagent's edit counted as its parent session's.

### Added
- **Concurrent sessions (1.1.0, from `docs/design/memory-replica.md` §5):**
  - **Workstreams:** a `project` memory with `work: open` and a `## Steps` checklist. Steps can name what they need first (`needs:`) and what they write (`touches:`).
  - **`mfl work` commands:** `ls`, `new`, `next`, `claim`, `done`, `release`, `block` and `steal`. A claim takes the step and every resource it touches, or nothing.
  - **Claims:** held in `coord.db` (`mfl/coord.py`) with a 20-minute expiry and a fencing token. The holder is `CLAUDE_CODE_SESSION_ID`, so the model never handles a token, and `done` from a session that lost its claim is refused. Workstream files are written by compare-and-swap; `new` uses exclusive create.
  - **`PreToolUse` guard (`mfl/guard.py`):** denies `Edit`, `Write`, `MultiEdit`, `NotebookEdit` or an artifact write tool on a resource another session holds, naming the holder. It is also the heartbeat. A returning session gets its own lapsed claim back if nobody took it. The check takes 0.5 ms; the whole hook process takes about 42 ms, mostly interpreter start-up.
  - **`SessionEnd`:** releases a closing session's claims.
  - **Board:** SessionStart lists up to five open workstreams, and recall attaches a workstream's board when a prompt matches it.
  - **Tests:** 21 new, including six processes racing for one step (exactly one wins), expiry takeover, and denial through the real hook.
  - **Docs:** the skill gains a "Working alongside other sessions" section, and INSTALL.md the two new hooks and settings.
  - **`mfl work new --parallel`:** steps that don't depend on each other, so several sessions can each take one.
- `docs/design/memory-replica.md`: one design (now 1.1) for memory everywhere, for one user, merging three earlier designs:
  - **Concurrent sessions (new):** work becomes a workstream memory with steps. A session claims a step with a lease that its hooks renew and that expires on its own. A fencing token rejects a late write from an expired holder. A claim takes all the resources a step touches or none. A PreToolUse deny stops edits to a resource another session holds, and memory edits are compare-and-swap. New commands: `mfl work ls|next|claim|done|release|block|new|steal`.
  - **The user's other machines (new):** a second machine keeps a local replica and journals its writes to the share folder. The home machine merges them and turns a conflicting edit into a pending item. Claims across machines are advisory.
  - **Desktop chat and Cowork:** `mfl mcp` gains `work_*` tools and compare-and-swap in `memory_record`.
  - **Grok and Gemini:** these guests stay behind the accept/reject gate and also read the work board in `digest.md`.
  - **Reconciliation:** a table settles every write that can collide.
  - **Sharing between people:** marked as a separate, later design that builds on this one.
  - **Build order:** concurrency comes first, then Desktop, guests and peers.
- `docs/ROADMAP.md`: research-based roadmap (user-reported pain, the memory-tool landscape, what Anthropic is likely to absorb) and the plan for 1.0.3–1.4. The README roadmap section now summarizes it; replicas move to 1.4.
- `/be-creative` (experimental), `skills/be-creative/`: for one prompt, the UserPromptSubmit hook injects distant memories (`mfl/far.py`) instead of recall and turns correction detection off; the skill turns them into ideas by forced connection. `mfl far "<problem>"` from the command line. Settings `MFL_FAR_K`, `MFL_FAR_SAMPLE`, `MFL_FAR_BAND`, `MFL_FAR_COOLDOWN_DAYS`, `MFL_FAR_EXCLUDE`. 13 ms at 10k memories, 59 ms at 100k.
- `skills/self-reflection/`, an optional skill: a daily unattended run that reviews the day's sessions and the whole memory store, makes its own improvements with a criterion for each, and scores them the next day. Staged edits are audited and backed up before install.
- `UPGRADE-TO-V1.x-FROM-V0.x.md`: moving a v0.x install to 1.0. It covers backing up Qdrant, exporting memories to Markdown files with duplicates removed, removing v0.x, and updating skills and scheduled jobs that call the old MCP tools.

### Changed
- `memory-replica.md` reviewed against the code (§0). The changes:
  - workstream steps are a Markdown checklist in the body, because the frontmatter parser has no lists;
  - the session id comes from `CLAUDE_CODE_SESSION_ID`, so the model never handles a token;
  - peers share a synced memory directory, with one ledger per machine, in place of a journal and merge;
  - PreToolUse is the heartbeat, with a 30 ms budget;
  - the Stop conflict queue is dropped;
  - the workstream board is kept out of the guest digest unless shared.
- Roadmap renumbered: replicated memories and concurrent sessions are now 1.1 (released as 1.1.0–1.1.3), and enforcement, the benchmark and trust move to 1.2–1.4.
- Design docs: `concurrent-sessions.md`, `desktop-replica.md` and `replicas-1.1.md` are removed, merged into `memory-replica.md`. README and ROADMAP 1.4 now describe the four build steps and link the merged design.
- The bundled skill moved from `skill/` to `skills/mem-fusion/`. Re-point the link: `ln -sfn ~/code/mem-fusion/skills/mem-fusion ~/.claude/skills/mem-fusion`.
- README reorganized: why mem-fusion, install, how it works, proof, roadmap, license. Install is two prompts to Claude that point at `INSTALL.md` and `UPGRADE-TO-V1.x-FROM-V0.x.md`. Comparisons with v0.x moved here.

### Fixed
- **Second review of the 1.1.0 code (`docs/design/memory-replica.md` §0.1), 13 new tests:**
  - **Lost update:** two sessions changing different steps of one workstream could overwrite each other. Every change now runs under one machine-wide file lock.
  - **Shared resources:** claiming a second step dropped the session's own overlapping claims, and finishing one step released a resource another still needed. A claim is now keyed by resource and step.
  - **Text between steps** was deleted on save; it is kept.
  - **Forged steps:** a result or note with a line break could write a step line; values are forced to one line.
  - **`steal`** no longer skips a step's `needs`, and it removes every claim the previous holder had under the step.
  - **SessionEnd** clears the closing session's `claimed:` lines from the workstream memory.
  - **Guard:** waits 150 ms for a busy database (was 5 s), then allows the call.
  - **Paths:** `path:<dir>` covers the folder's contents without a trailing slash.
  - **Path case:** on a case-insensitive disk, two spellings of one file now match.
  - **Files:** a save keeps the file's mode and leaves no temp file on failure.
  - **Duplicate step numbers** are refused.
  - **`coord.db`** carries a schema version.
- `UPGRADE-TO-V1.x-FROM-V0.x.md` export script:
  - `name` now equals the file name (it swapped `_` for `-`, which made the audit warn on every exported file).
  - A memory with no v0 timestamp gets the oldest date in the export instead of an empty `as_of`. An empty value fell back to the file's mtime and ranked the memory as new.

### Upgrade to 1.1.0

From 1.0.3.

| Surface | Steps |
|---|---|
| Claude Code | 1. Re-point the skill link, which moved from `skill/`: `ln -sfn ~/code/mem-fusion/skills/mem-fusion ~/.claude/skills/mem-fusion`. 2. `User:` add the `PreToolUse` and `SessionEnd` hooks from `INSTALL.md` step 6 to `~/.claude/settings.json`, keeping the three that are there. 3. Open `/hooks` or restart Claude Code |
| Optional | `/be-creative`: `ln -s ~/code/mem-fusion/skills/be-creative ~/.claude/skills/be-creative`. Self-reflection: `ln -s ~/code/mem-fusion/skills/self-reflection ~/.claude/skills/self-reflection`, then its `SKILL.md` for scheduling |

Check: `jq -e '.hooks | keys' ~/.claude/settings.json` lists five events, and `~/code/mem-fusion/bin/mfl work ls` runs.

---

## [1.0.3] — 2026-12-12

### Fixed
- Correction detection ignores subagent hand-backs and task notifications (`<agent-message>`, `<task-notification>`), including frames cut off without a closing tag. They caused 3 of 4 false pending corrections on 2026-12-10.
- After `/compact` or `/clear`, recall works again: SessionStart clears the session's `seen` list, so matching lessons and memories are re-injected instead of skipped as already shown.

### Upgrade to 1.0.3

From 1.0.2. Nothing beyond the pull.

Check: after `/compact`, a prompt that matched a lesson before brings it back.

---

## [1.0.2] — 2026-12-08

Scale: sized for tens of thousands of memories and lessons over years of use. Measured with the new `eval/scale_bench.py` on synthetic corpora up to 100,000 memories.

### Changed
- **Incremental indexing by file state.** A `files` table records each source's mtime and size. One `os.scandir` pass finds changes, and only changed files are parsed. The ledger is reparsed only when it changes.
- **Retired and superseded items leave the search tables**, and their rows stay for stats. Search filters on a new `live` column.
- **Embedding runs in committed batches of 64 under a deadline.** SessionStart stops embedding after 9 s and Stop after 6 s, both counted from hook start; the rest continues in a background run.
- **SessionStart injects at most 6,000 characters of rules**, most recently confirmed first, and says how many were left for per-prompt recall. The status line reads "N of M rules loaded".
- **UserPromptSubmit no longer touches the source files.** Correction tracking compares file mtimes with the flag's timestamp at Stop, instead of fingerprinting every file at prompt time.
- **Memory keys use the file stem**, which is unique within the directory and matches `[[links]]`.
- **Audit:**
  - Duplicate detection uses a rarest-words prefix index, with at most 100 pairs listed.
  - Memories without a `MEMORY.md` pointer are one summary line, not an error each: mem-fusion recalls them.
  - Isolated memories are one summary line.
- **Skill:** keep `MEMORY.md` a small, curated list; retire freely; session start shows recent rules only.

### Added
- **Automatic rebuild** when the schema version (`PRAGMA user_version`) or the embedding model changes. The index is derived and never migrates.
- **WAL journal mode** with a 10 s busy timeout, for concurrent sessions.
- **Housekeeping:**
  - `mfl.log` rotates at 1 MB, keeping 3 files.
  - Session state older than 30 days is pruned.
  - Decided pending entries older than 180 days are dropped.
- `MFL_ROLE`, stored in `origin_node`.

### Removed
- `sources.source_mtimes`, replaced by `sources.scan` and `sources.signature`.

### Upgrade to 1.0.2

From 1.0.1. Nothing beyond the pull: the index notices its format changed and rebuilds itself on the first run.

Check: `~/code/mem-fusion/bin/mfl index` then `~/code/mem-fusion/bin/mfl stats` shows the same item count as before and `missing_vectors 0`.

---

## [1.0.1] — 2026-12-07

### Added
- The mem-fusion skill ships in the repo (`skill/`): correction protocol, lessons ledger format, claim-sourcing rules, memory hygiene, and the read-only audit that doubles as the ledger parser. It is generic, with no user-, machine- or domain-specific content. It is installed as a symlink at `~/.claude/skills/mem-fusion`.
- `skill/lessons.template.md`: an empty ledger to start from.
- `INSTALL.md` §3 covers the skill and ledger setup.

### Changed
- The ledger's default location is now `~/.claude/mem-fusion/lessons.md`, outside the repo. `MFL_AUDIT` defaults to the bundled parser, so mem-fusion no longer depends on a separately installed skill.
- Hook text names the mem-fusion skill and shows paths with `~`.

### Removed
- `MFL_SKILL_DIR`.

### Upgrade to 1.0.1

From 1.0.0.

| Surface | Steps |
|---|---|
| Claude Code | 1. Link the bundled skill as in `INSTALL.md` step 3. 2. Move the ledger to its new default place if it lives elsewhere: `mkdir -p ~/.claude/mem-fusion && mv <old ledger> ~/.claude/mem-fusion/lessons.md` (or keep it where it is and set `MFL_LESSONS`). With no ledger yet, copy the template as in step 3. 3. `User:` remove `MFL_SKILL_DIR` and any `MFL_AUDIT` that points at a separately installed skill from the `env` block of `~/.claude/settings.json` |

Check: `python3 -I ~/.claude/skills/mem-fusion/scripts/audit_memory.py --brief` prints the live lessons and a summary line.

---

## [1.0.0] — 2026-12-07

Rewrite on sqlite-vec, replacing the v0.x Qdrant stack, Constellation P2P, connectors, the MCP server and the launchd services. **Breaking, with no backward compatibility.** v0.x memories in Qdrant are not imported automatically; the sources are now markdown files (Claude Code memory files and a lessons ledger). To move an existing install, see `UPGRADE-TO-V1.x-FROM-V0.x.md`.

### Why the rewrite
- In v0.x the vector database was the only copy of the data. Files are now the source of truth and the index is derived.
- v0.x had no notion of freshness. 1.0 filters by `as_of`, `status` and `superseded_by`.
- The schema keeps v0.5's `content_hash` (NFC → SHA-256), `groups` and `origin_node` fields.

### Added
- One SQLite index: sqlite-vec (768-d cosine) + FTS5, fused by reciprocal rank. It's derived from source files, updated incrementally by content hash, and rebuildable.
- nomic-embed-text with `search_query:` / `search_document:` prefixes. The model is kept warm (`keep_alive` 24h).
- Freshness: retired and superseded items are never returned; `project`/`reference` memories decay by half-life; every injected item carries `as_of`.
- Correction capture: detection on the user's typed text only, a this-turn nudge, a pending queue for corrections not recorded, and `mfl backfill` over past transcripts.
- A visible `mem-fusion ▸` status line from every hook (`systemMessage`).
- `mfl` CLI (index, search, stats, pending, backfill), labeled retrieval eval, 18 hermetic tests, `scripts/privacy_scan.sh` pre-commit gate.

### Removed
- Qdrant, Constellation P2P, connectors (Slack), the MCP server and `/remember` skill, launchd services, `install.sh` and fix scripts, the PostToolUse file-capture hook.

### Fixed (relative to v0.5 behavior)
- The Stop hook never captured anything: it read `~/.claude/sessions/*.jsonl` (no such files) and a top-level `role` key (absent in Claude Code transcripts).
- The UserPromptSubmit hook spliced the prompt into Python source. Prompts are now parsed from stdin JSON.

### Upgrade to 1.0.0

From v0.x: follow [UPGRADE-TO-V1.x-FROM-V0.x.md](UPGRADE-TO-V1.x-FROM-V0.x.md). It exports the memories out of Qdrant into Markdown files, removes v0.x and repoints what called the old tools. There is no in-place upgrade.

A new install starts at [INSTALL.md](INSTALL.md) and needs none of the sections in this file.

---

v0.x history (Qdrant, Constellation, connectors) is in the git tag `v0.5-final`.
