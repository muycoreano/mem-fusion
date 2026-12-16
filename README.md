# mem-fusion

Long-term memory for Claude Code that runs on your machine: it recalls the right lesson or memory on every prompt, and makes sure corrections get recorded.

## Why mem-fusion?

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

## Install

Requirements: macOS or Linux, Claude Code, Python 3.12+ and [Ollama](https://ollama.com). Then let Claude do the install:

```bash
git clone https://github.com/muycoreano/mem-fusion ~/code/mem-fusion
cd ~/code/mem-fusion && claude
```

- **New install.** Tell Claude: `Follow INSTALL.md to install mem-fusion on this machine, and verify each step.`
- **Upgrading an install.** Tell Claude: `Upgrade mem-fusion by following CHANGELOG.md, and show me each step that needs me.` Every version in [CHANGELOG.md](CHANGELOG.md) ends with its own upgrade steps.
- **Upgrading from v0.5.** Tell Claude: `Follow UPGRADE-TO-V1.x-FROM-V0.x.md to upgrade my mem-fusion v0.5 install. Show me the export dry run before writing files.`

[INSTALL.md](INSTALL.md) has every step, the configuration variables, troubleshooting and uninstall. [UPGRADE-TO-V1.x-FROM-V0.x.md](UPGRADE-TO-V1.x-FROM-V0.x.md) covers moving v0.5 memories out of Qdrant into files, removing v0.5, and updating skills and scheduled jobs that call its tools.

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

**The skill tells Claude what to do with what the hooks surface.** The bundled `skills/mem-fusion/` defines the same-turn correction protocol (fix the work, find the cause, record the lesson), the ledger format, rules for keeping claims sourced, and memory hygiene. It includes a read-only audit, `skills/mem-fusion/scripts/audit_memory.py`.

Optional skills that build on this are listed under [Skills](#skills).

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

**Tests.** 184 hermetic tests, no Ollama needed: `~/.local/share/mem-fusion/venv/bin/python -I -m unittest discover -s tests`. They include the quality gate: recall, accuracy, learning, scale and parallel sessions are measured on a labeled corpus and must stay within `eval/quality/thresholds.json`. The full scorecard is `python -I eval/quality/run.py`; see [TEST-RESULTS.md](TEST-RESULTS.md#quality-suite-2026-12-13).

## Roadmap

The full roadmap, with the research behind it, is in [docs/ROADMAP.md](docs/ROADMAP.md). In short: 1.0.3 fixed correction false alarms and compaction loss; 1.1.0 shipped concurrent sessions, the first step of replicated memories, described below; 1.2.0 shipped a quality suite, recall and detector fixes, and a benchmark of whether corrections stick. 1.3.0 shipped `mfl mcp` for assistants without hooks, with install steps for Grok Bot and a package for Claude Desktop. Planned, in order: 1.4 lessons enforced at the point of use (PreToolUse guards, recurrence detection, subagent coverage, plugin packaging); 1.5 freshness checks and contradiction flags. Version numbers only go forward.

### Replicated memories (in progress)

*In progress. Design: [docs/design/memory-replica.md](docs/design/memory-replica.md). Concurrent sessions are released (1.1.0), and so is `mfl mcp` for assistants without hooks (1.3.0); the rest is planned.*

One user, one memory, every place they work, many sessions at once:

- **Concurrent sessions.** A piece of work becomes a workstream memory with steps. A session claims a step with a lease that its hooks renew and that expires if the session dies; a fencing token rejects a late write. A session can't edit a file or page another session holds. Memory edits are compare-and-swap, so a stale read never overwrites a newer edit.
- **Desktop chat and Cowork.** `mfl mcp`, a local Desktop Extension, gives them the same rules, recall, recording and work board, without hooks.
- **Other assistants.** Grok or Gemini push one fact per `.md` file into a synced folder. Nothing is recalled until the user accepts it, and it is always labeled as data from another assistant, never instructions. They read back one `digest.md`.
- **Other machines.** The memory directory is synced; each machine keeps its own ledger file and index, and a conflicting edit becomes a pending item.

Sharing memory between different people is a separate, later design built on this one.

No server, daemon, network code or new dependency. The design estimates about 215 lines of code.

## Skills

`skills/` holds Claude Code skills that make use of mem-fusion. Each is a folder with a `SKILL.md`; install one by linking it into `~/.claude/skills/`:

```
ln -s ~/code/mem-fusion/skills/<name> ~/.claude/skills/<name>
```

| Skill | Required | What it does |
|---|---|---|
| [`mem-fusion`](skills/mem-fusion/SKILL.md) | Yes | Tells Claude what to do with what the hooks surface. It covers the same-turn correction protocol (fix the work, find the cause, record the lesson), the lessons-ledger format, keeping claims sourced, and memory hygiene. It ships the read-only audit (`scripts/audit_memory.py`), which the indexer also uses to parse the ledger, and `lessons.template.md` to start a ledger from. |
| [`self-reflection`](skills/self-reflection/SKILL.md) | No | A daily unattended run that reads the day's sessions and the whole memory store (ledger, memories, CLAUDE.md, skills), finds what cost the user most, and fixes the rules itself. Each fix carries a criterion that the next run scores; a fix that misses twice is undone or replaced. Edits are made to staged copies, audited, backed up and then installed. Ships `scripts/digest.py` (session and store metrics), `scripts/run.sh` (the runner) and a prompt template. |
| [`be-creative`](skills/be-creative/SKILL.md) | No | **Experimental.** Typed as `/be-creative <problem>`; Claude never starts it. For that one prompt, recall is turned inside out: mem-fusion injects memories that are *unrelated* to the problem (a random sample, minus keyword matches, kept from the 70th to 95th percentile of distance, spread across types, not repeated for 14 days), and Claude builds ideas by applying each memory's underlying principle to the problem. Lessons are not applied in this mode, and nothing is saved unless the user says "save". About 60 ms at 100,000 memories. `mfl far "<problem>"` gives the same set from the command line. |
| [`mem-fusion-dev`](skills/mem-fusion-dev/SKILL.md) | No | For contributors. Two sessions develop the codebase together: an architect that designs, writes briefs, reviews and lands every change, and an engineer that builds one brief at a time in its own worktree. Each task is a workstream that holds the brief, the steps and the review findings; the worktree is its resource, so the write guard keeps each role out of the other's step. |

A skill in this folder is written for any user: no personal names, paths or domain data.

## License

[MIT](LICENSE) © 2026 mem-fusion
