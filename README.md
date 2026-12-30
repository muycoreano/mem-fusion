# mem-fusion

Long-term memory for Claude and Grok that runs on your machine: it recalls the right lesson or memory on every prompt, and makes sure corrections get recorded. It works in Claude Code, Claude Desktop and Grok Bot.

## ChatGPT with local Codex

With [local Codex hooks](INSTALL.md#chatgpt-with-local-codex), a saved correction can be recalled in another session without leaving a duplicate pending reminder. This integration runs on the computer where Codex writes its transcript. A browser chat alone cannot run these hooks.

At Stop, mem-fusion selects the Codex reader only when the transcript starts with a `session_meta` record whose `payload.originator` is `codex-tui`. Other transcripts keep the original reader. The reader checks for a changed memory or ledger and a matching tool call after the correction. It never evaluates transcript code. This check does not add Codex tool guards.

## Why mem-fusion?

This section describes Claude Code, where mem-fusion does the most. [Where it works](#where-it-works) says what the other assistants get.

Claude Code already keeps memory files. On their own they leave four problems:

1. **Claude forgets what it was told.** Only the short `MEMORY.md` index is loaded into a session. Everything else sits in files that Claude has to think of opening, so a rule you gave last month is often not in front of it when it matters.
2. **Corrections don't stick.** When you say "no, that's wrong", nothing guarantees the correction is written down. If it isn't, you make the same correction again in the next session.
3. **Memory doesn't scale.** The index has a size limit, so as memories accumulate you either trim it or lose sight of what is in them, and keyword search over the files returns too much.
4. **Old facts look as true as new ones.** A status note from six months ago reads exactly like one from yesterday.

mem-fusion adds a small local index and three hooks on top of the same files:

| Situation | Claude Code alone | With mem-fusion |
|---|---|---|
| You ask about something covered by a memory that isn't in `MEMORY.md` | Recalled only if Claude decides to search for it | The matching memories are put into the prompt's context automatically, in about 130 ms |
| You correct Claude | Recorded if Claude chooses to | Detected from your message; Claude is told to record it this turn, and it is queued and raised again next session if it wasn't |
| The same situation comes up in a later session | Depends on the rule being in the index | The lesson is recalled by its triggers, whatever the wording |
| You have thousands of memories | The index overflows; grep returns noise | Recall is capped at 3 items per prompt, and at 100,000 memories the prompt hook still takes about a quarter of a second |
| A memory is out of date | Indistinguishable from a current one | Every recalled item carries its `as_of` date, older items rank lower, and retired items are never returned |

**Measured.** On 20 labeled prompts, keyword search (what Claude can do alone with grep) found 83% of the expected items but also pulled in 15 items on prompts where nothing was relevant. mem-fusion's hybrid search found 87% and pulled in 1. Details are in [Proof](#proof).

It stays out of the way: everything runs locally, the memories remain plain Markdown you can read and edit, and a failing hook never blocks a session.

## Where it works

One codebase, three assistants. Each has its own store on the computer where it runs; nothing is copied between computers.

| | Claude Code | Claude Desktop | Grok Bot |
|---|---|---|---|
| How it connects | Hooks on session start, each prompt, each tool call and session end | Four tools from `mfl mcp`, installed as a Desktop extension | The same four tools from `mfl mcp`, added as a custom MCP server |
| Rules at the start of a session | Injected by the hook | The assistant calls `memory_rules`, told to by a standing instruction | The same, by a standing behavior rule |
| Recall on a prompt | Automatic, every prompt | The assistant calls `memory_recall` | The assistant calls `memory_recall` |
| Recording a correction | Detected from your message, and queued if it was not recorded | The assistant calls `memory_record`, or `memory_flag` to leave it for later | The same |
| Search | Meaning and keywords (Ollama) | Meaning and keywords (Ollama) | Keywords unless Ollama runs on the bot's computer; the standing rule rewords each search three ways to cover paraphrases |
| Store | Shared with Claude Desktop on the same computer | Shared with Claude Code on the same computer | One store for every bot on the account, on the bot's computer |
| Tested by this project | Yes: the test suite and CI on macOS and Linux | The server is tested; a live Desktop chat is not part of the suite | No. Reported working from live deployments (issues #30 and #46) |

**Grok Bot.** Grok Bot has no hooks, so nothing forces a bot to call the tools: the standing rule asks it to, and the log shows the calls it made. With that limit, one deployment reported 8 of 10 questions answered against 1 of 10 with Grok Bot's built-in memory, on mem-fusion 1.3.3 with keyword search only ([TEST-RESULTS.md](TEST-RESULTS.md#grok-bot-built-in-memory-versus-mem-fusion-reported-2026-12-17); a field report, not reproduced here). A lesson guard can be mirrored as a Grok Bot Auto-review rule by hand. Not available there: correction detection from transcripts, workstreams and the concurrent-session guard, and self-reflection. The full list is under "Limits today" in [INSTALL.md](INSTALL.md#limits-today).

## Install

**Claude Code and Claude Desktop.** Requirements: macOS or Linux, Claude Code, Python 3.12+ and [Ollama](https://ollama.com). Then let Claude do the install:

```bash
git clone https://github.com/muycoreano/mem-fusion ~/code/mem-fusion
cd ~/code/mem-fusion && claude
```

- **New install.** Tell Claude: `Follow INSTALL.md to install mem-fusion on this machine, and verify each step.`
- **Upgrading an install.** Tell Claude: `Upgrade mem-fusion by following CHANGELOG.md, and show me each step that needs me.` Every version in [CHANGELOG.md](CHANGELOG.md) ends with its own upgrade steps.
- **Claude Desktop.** After the install above, tell Claude: `Follow the Claude Desktop section of INSTALL.md.` It builds the extension; opening it in Claude Desktop and pasting the instructions are your steps.
- **Upgrading from v0.5.** Tell Claude: `Follow UPGRADE-TO-V1.x-FROM-V0.x.md to upgrade my mem-fusion v0.5 install. Show me the export dry run before writing files.`

**Grok Bot.** Requirements: a Grok Bot account with a computer, and Python 3.12+ on it; Ollama is optional. Tell the bot: `Clone https://github.com/muycoreano/mem-fusion and follow the Grok Bot section of its INSTALL.md.` It takes about 10 minutes, once, for every bot on the account. To upgrade, tell it: `Upgrade mem-fusion by following its CHANGELOG.md.`

[INSTALL.md](INSTALL.md) has every step for each assistant, the configuration variables, troubleshooting and uninstall. [UPGRADE-TO-V1.x-FROM-V0.x.md](UPGRADE-TO-V1.x-FROM-V0.x.md) covers moving v0.5 memories out of Qdrant into files, removing v0.5, and updating skills and scheduled jobs that call its tools.

When it is running, every hook prints a status line in Claude Code:

```
mem-fusion ▸ active · 14 items indexed · 6 of 6 rules loaded · 0 pending correction(s) · vectors ok
mem-fusion ▸ recalled 3: L-0001, L-0005, deploy-checklist · 57 ms
mem-fusion ▸ searched 14 items · no new match · 49 ms
mem-fusion ▸ correction detected → record this turn · recalled 1: L-0002 · 44 ms
mem-fusion ▸ stored 1 update(s): deploy-checklist · index 15 · 98 ms
mem-fusion ▸ ⚠ 1 correction(s) NOT recorded, queued P-6541859e · nothing new to store · 3 ms
mem-fusion ▸ ERROR in UserPromptSubmit: … (see ~/.local/share/mem-fusion/logs/mfl.log)
```

## How it works

**Files are the record; the index is derived.**

- **The store is plain Markdown.** Two sources, both written by Claude through the bundled skill and readable by any person or tool:
  - **Memory files:** Claude Code's auto-memory directory, `~/.claude/projects/<home-slug>/memory/*.md`, with frontmatter `name`, `description` and `metadata.type`. Optional `as_of`, `status: retired` and `superseded_by` control freshness.
  - **Lessons ledger:** `~/.claude/mem-fusion/lessons.md`, one block per mistake: what went wrong, the root cause, a prevention rule, and the triggers that should bring it back.
- **The index is one local SQLite file** (`~/.local/share/mem-fusion/index.db`, sqlite-vec plus FTS5). It holds an embedding and a keyword entry for each live item. Delete it at any time; `mfl index --full` rebuilds it from the files.

**Three hooks do the work.** The status line goes in `systemMessage` (you see it); recalled context goes in `additionalContext` (Claude sees it).

| Hook | What it does | Measured cost |
|---|---|---|
| SessionStart | Refreshes the index if files changed. Injects the most recently confirmed live rules from the ledger, up to 6,000 characters, and any corrections from earlier sessions that were never recorded | model load + 7–420 ms |
| UserPromptSubmit | Searches with the prompt and injects up to 3 matches, each with its `as_of` date and source path, once per session. If the prompt reads as a correction, tells Claude to record it this turn | query embedding (~90 ms) + 6–150 ms |
| Stop | Queues a flagged correction that produced no change to the ledger or memory. Indexes changed files right away | 7–620 ms |

**Retrieval is hybrid.** sqlite-vec cosine similarity (nomic-embed-text through local Ollama) and FTS5 keyword search, merged by reciprocal rank.

- **Relevance gate:** an item is injected if its similarity is ≥ 0.62, or ≥ 0.52 with a keyword hit, and it is within 0.12 of the best hit's similarity, so a strong match is not joined by weak ones.
- **Ranking:** a lesson goes ahead of a memory that ties with it. `project` and `reference` memories lose a little rank with age (half-lives 120 and 365 days, at most 4% of the score), enough to put the newer of two items on one topic first. Retired and superseded items are never returned.
- **Ollama down:** search falls back to keyword hits, and missing vectors are filled in on the next run.

**A rule can fire at the action it is about (1.3.3).** A lesson may carry a `guard` line, `<Tool> ~ <regular expression>`, for example `Bash ~ git push .*--force`. When a session is about to make a matching tool call, the `PreToolUse` hook holds that one call and gives the rule as the reason; the same call sent again goes through. Once per lesson per session, about 7 ms for 200 guards, and off until a lesson has a guard.

**The skill tells Claude what to do with what the hooks surface.** The bundled `skills/mem-fusion/` defines the same-turn correction protocol (fix the work, find the cause, record the lesson), the ledger format, rules for keeping claims sourced, and memory hygiene. It includes a read-only audit, `skills/mem-fusion/scripts/audit_memory.py`.

Its optional parts are listed under [The skill](#the-skill).

**It is built to run for years.**

- **Work scales with change, not corpus size.** Only files whose mtime or size changed are parsed, and only changed content is re-embedded.
- **Fixed budgets.** Session start injects at most 6,000 characters; recall injects at most 3 items (1,800 characters); hooks stop embedding at a deadline and leave the rest to a background run.
- **Self-maintaining.** A schema or embedding-model change triggers an automatic rebuild. The log rotates, and old session state and decided pending entries are pruned.

**Privacy.**

- Everything runs locally. Embeddings come from local Ollama, and the index, pending queue and session files are `0600`.
- Recall and capture use only what you type. Tool output, file contents and pasted blocks are ignored.
- Contributors: this repo is public, and `scripts/privacy_scan.sh` blocks commits that contain your private terms ([INSTALL.md §9](INSTALL.md#9-contributors-privacy-gate)).

**Commands.**

```
bin/mfl search "text" [--all]            # --all shows gated-out hits with scores
bin/mfl stats
bin/mfl index [--full]                   # refresh (hooks do this automatically)
bin/mfl pending [list | resolve P-id L-id | dismiss P-id]
bin/mfl backfill [--since YYYY-MM-DD]    # scan past transcripts for unrecorded corrections
bin/mfl mcp                              # serve rules, recall, record and flag to an MCP client over stdio
```

## Proof

Full output is in [TEST-RESULTS.md](TEST-RESULTS.md) (2026-12-08). Everything here can be rerun from `eval/` and `tests/`.

### ChatGPT via Codex

On December 30, 2026, ChatGPT-authenticated Codex (`gpt-6.3-astra`) followed **12 of 12** saved conventions with mem-fusion context and **0 of 12** without it. Each prompt ran once per condition in a fresh session with native memory off. For example, the package-install prompt asked for Zod without naming a package manager. The baseline chose npm. With the saved convention, Codex chose pnpm.

This small synthetic test measures whether the model applies prewritten rules. It does not test correction capture or ChatGPT web memory. [Case scores and reproduction steps](TEST-RESULTS.md#chatgpt-via-codex).

### Retrieval and performance

**Retrieval.** 20 hand-labeled prompts (14 should match, 6 off-topic) against the author's corpus of 12 lessons and 17 memories:

| Config | Recall | Precision | Items injected on off-topic prompts |
|---|---:|---:|---:|
| Keyword only (grep-like) | 83% | 34% | 15 |
| Vector only (≥ 0.62) | 57% | 72% | 0 |
| **Hybrid 0.62 / 0.52 (shipped)** | **87%** | **51%** | **1** |

Most "imprecise" hits were adjacent items: a related memory on the same topic as the expected lesson. The corpus is small and the queries are private, so put your own in `eval/queries.local.json` (format in `eval/queries.example.json`) and rerun `python -I eval/run_eval.py -v` as your store grows.

**Correction detection.** On 40 typed messages from the author's transcripts, 9 were flagged: 8 real corrections or standing rules and 1 false positive. The patterns were tuned on the same messages, so expect lower recall on new phrasing. Missed corrections still surface through `mfl backfill`.

**Scale.** Measured on synthetic corpora (`eval/scale_bench.py`; generated text, faked embeddings, Apple silicon, 2026-12-08). Embedding latency is excluded: about 90 ms per prompt, and about 16 ms per item when indexing (local Ollama, batches of 64). A first index of 10,000 memories therefore takes about 3 minutes, which runs in the background while recall works on keywords.

| Memories + lessons | SessionStart | Prompt | Prompt (correction) | Stop, nothing changed | Stop, 1 file edited | Index, nothing changed | Full rebuild (excl. embedding) | DB size | Audit |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 1,000 + 100 | 7 ms | 6 ms | 5 ms | 7 ms | 11 ms | 8 ms | 0.4 s | 6 MB | 0.2 s |
| 10,000 + 1,000 | 43 ms | 19 ms | 17 ms | 43 ms | 63 ms | 52 ms | 3.9 s | 55 MB | 2.5 s |
| 50,000 + 5,000 | 235 ms | 78 ms | 74 ms | 221 ms | 308 ms | 313 ms | 22.5 s | 266 MB | 39 s |
| 100,000 + 10,000 | 491 ms | 156 ms | 146 ms | 476 ms | 678 ms | 592 ms | 55.2 s | 531 MB | 147 s |

Hook timeouts are 15 s (SessionStart), 5 s (UserPromptSubmit) and 10 s (Stop). Session-start context stays at about 6,400 characters at every size. The audit is run by hand (weekly or monthly), not by a hook; at 100,000 items it takes about 2.5 minutes.

Vector search is exact brute force: about 85 ms at 100k live items and 170 ms at 200k. Past a few hundred thousand items, a binary-quantized first pass would roughly halve it; below that, it isn't worth the extra table.

**Tests.** 279 hermetic tests, no Ollama needed: `~/.local/share/mem-fusion/venv/bin/python -I -m unittest discover -s tests`. They include the quality gate: recall, accuracy, learning, scale and parallel sessions are measured on a labeled corpus and must stay within `eval/quality/thresholds.json`. The full scorecard is `python -I eval/quality/run.py`; see [TEST-RESULTS.md](TEST-RESULTS.md#quality-suite-2026-12-13).

## Roadmap

Releases with their dates and what is planned are in [ROADMAP.md](ROADMAP.md), which is corrected at every release. What each release changed, and how to upgrade to it, is in [CHANGELOG.md](CHANGELOG.md).

## The skill

`skills/mem-fusion/` is the one Claude Code skill. Link it once and every capability is there:

```
ln -s ~/code/mem-fusion/skills/mem-fusion ~/.claude/skills/mem-fusion
```

| Capability | What it does |
|---|---|
| Core (`SKILL.md`) | Tells Claude what to do with what the hooks surface: the same-turn correction protocol (fix the work, find the cause, record the lesson), the lessons-ledger format, keeping claims sourced, memory hygiene, and working alongside other sessions. Ships the read-only audit (`scripts/audit_memory.py`), which the indexer also uses to parse the ledger, and `lessons.template.md` to start a ledger from |
| Upgrade | `/mem-fusion upgrade` follows [CHANGELOG.md](CHANGELOG.md), where every version ends with its own upgrade steps |
| Self-reflection (`references/reflect.md`) | Optional. An unattended run, started when enough was learned and at most once a day, that reads the day's sessions and the whole memory store, finds what cost the user most, and fixes the rules itself. Each fix carries a criterion that the next run scores; a fix that misses twice is undone or replaced. Ships `scripts/digest.py`, `scripts/reflect.sh` and two templates |
| Creative mode (`references/creative.md`) | **Experimental.** Typed as `/mem-fusion creative <problem>`; Claude never starts it. For that one prompt, mem-fusion injects memories that are *unrelated* to the problem, and Claude builds ideas by applying each memory's underlying principle to it. Lessons are not applied in this mode, and nothing is saved unless the user says "save". `mfl far "<problem>"` gives the same set from the command line |
| Development roles (`references/dev.md`) | For contributors. Two sessions develop the codebase together: an architect that designs, writes briefs, reviews and lands every change, and an engineer that builds one brief at a time in its own worktree |

The skill is written for any user: no personal names, paths or domain data.

## License

[MIT](LICENSE) © 2026 mem-fusion
