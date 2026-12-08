# mem-fusion

| ⚠️  IMPORTANT! PROJECT NO LONGER UNDER ACTIVE SPONSORSHIP AND SUPPORT |
| :--- |
| Mem-fusion was an experimental project that Branch sponsored to test AI capability development. While successful at increasing local memory capabilities of Claude, long-term development and maintenance has been deemed not viable given the pace and competition in the memory capability space by incumbents and startups. Specifically, the problems mem-fusion was built to address are already being actively developed by Anthropic. |

A local-only lesson and memory index for Claude Code, with real-time recall and correction capture.

**1.0 is a rewrite on sqlite-vec.** It replaces the v0.x Qdrant stack, Constellation P2P, connectors, the MCP server and the launchd services, with no backward compatibility. Use the git history (tag `v0.5-final`) for the old design.

**What it does.** It catches the user's corrections as they happen, makes sure they get recorded, and brings back the matching lesson the next time a similar situation comes up, in any session.

## Two layers: a shared store and a local index

1. **The store is plain Markdown files**: lessons, memories and, in 1.1, memories pushed by other assistants and accepted by the user ([preview](#11-preview---replicated-memories)). These files are the record. Any AI can read or write them: Claude, Grok, Gemini, or a person with a text editor. They sync with any file-sync tool and need no database, server or vendor format.
2. **The index is one local SQLite file** (sqlite-vec plus FTS5), used only by the master assistant. It holds a derived copy of the accepted files, with an embedding and a keyword index for each. It has one job: to put the right lesson or memory into the master's context at the moment it matters, fast enough to run on every prompt (about 130 ms).

The index adds four things the files alone can't give:
- **Recall by meaning, not just wording.** On the test set, hybrid vector and keyword search found 87% of the expected items and injected 1 item on off-topic prompts. Keyword search alone found 83% and injected 15.
- **Search by source.** A search can be limited to one role, such as `--role grokbot` ([1.1](#11-preview---replicated-memories)).
- **Freshness.** Dated items lose rank with age. Retired and superseded items are never returned.
- **Incremental updates.** Only files whose content hash changed are re-embedded.

The index is not the source of truth, and it is never shared. It holds no unreviewed pushes and no accept or reject decisions; those stay as files. You can delete it at any time: `mfl index --full` rebuilds it from the files. **The files are what every assistant shares; the index is how the master remembers them in real time.**


## How it works

Every hook prints a status line in the Claude Code UI, so you can see it working:

```
mem-fusion ▸ active · 14 items indexed · 6 of 6 rules loaded · 0 pending correction(s) · vectors ok
mem-fusion ▸ recalled 3: L-0001, L-0005, deploy-checklist · 57 ms
mem-fusion ▸ searched 14 items · no new match · 49 ms
mem-fusion ▸ correction detected → record this turn · recalled 1: L-0002 · 44 ms
mem-fusion ▸ stored 1 update(s): deploy-checklist · index 15 · 98 ms
mem-fusion ▸ ⚠ 1 correction(s) NOT recorded, queued P-6541859e · nothing new to store · 3 ms
mem-fusion ▸ ERROR in UserPromptSubmit: … (see ~/.local/share/mem-fusion/logs/mfl.log)
```

The status line goes in `systemMessage` (you see it); the recalled context goes in `hookSpecificOutput.additionalContext` (Claude sees it).

| Hook | What it does | Measured cost |
|---|---|---|
| SessionStart | Warms the embedding model and refreshes the index if sources changed. Injects the most recently confirmed live rules from `lessons.md`, up to a fixed 6,000 characters, and any corrections from earlier sessions that were never recorded | model load + 7–420 ms |
| UserPromptSubmit | Searches lessons and memories with the prompt and injects up to 3 matches with `as_of` and source path (each item once per session). If the prompt reads as a correction, tells Claude to record it this turn. Never touches the source files | query embedding (~90 ms) + 6–150 ms |
| Stop | If a flagged correction produced no change to `lessons.md` or memory, adds it to `pending.jsonl`. Stores changed lessons and memories in the index right away (incremental; a background run takes over if another session holds the lock or the embedding backlog exceeds the time budget) | 7–620 ms |

Retrieval is hybrid. It combines sqlite-vec cosine similarity (nomic-embed-text through local Ollama, with the `search_query:`/`search_document:` prefixes) and FTS5 BM25 keyword search, merged by reciprocal rank.
- **Relevance gate:** an item is injected if its similarity is ≥ 0.62, or ≥ 0.52 with a keyword hit.
- **Live items only:** retired and superseded items are never returned.
- **Freshness:** `project` and `reference` memories lose half their rank every 120 and 365 days respectively.
- **Ollama down:** search falls back to the top keyword hits, and missing vectors are filled in on the next index run.

## Scale: built to run for years

mem-fusion is sized for tens of thousands of memories and lessons, not for any one user's current store. What keeps it flat:

- **Work scales with change, not with corpus size.** Each run makes one `os.scandir` pass, then parses only the files whose mtime or size changed. The ledger is reparsed only when it changes, and only changed content is re-embedded.
- **Dead items cost nothing.** Retired and superseded items keep a row for stats but leave the vector and keyword tables, so they can't crowd live items out of the top results.
- **Fixed budgets.**
  - Session start injects at most 6,000 characters of rules (most recently confirmed first); the rest are recalled per prompt.
  - Recall injects at most 3 items (1,800 characters).
  - Hooks stop embedding at a deadline and leave the backlog to a background run, so a hook never hits its timeout, even on a first index of a large store.
- **Self-maintaining.**
  - A schema change or a new embedding model triggers an automatic rebuild, since the index is derived and never migrates.
  - WAL mode lets several sessions read while one writes.
  - The log rotates at 1 MB, session state is pruned after 30 days, and decided pending entries are dropped after 180 days.
- **The audit is near-linear.** Duplicate detection uses a rarest-words prefix index instead of comparing every pair.

Relevance thresholds are cosine-similarity values of the embedding model, so they don't depend on corpus size; caps, not thresholds, bound what a large store injects. `MEMORY.md` stays a small, curated list of what every session needs; mem-fusion recalls the rest.

Measured on synthetic corpora (`eval/scale_bench.py`; generated text, faked embeddings, Apple silicon, 2026-12-08). Embedding latency is excluded: about 90 ms per prompt, and about 16 ms per item when indexing (local Ollama, batches of 64). A first index of 10,000 memories therefore takes about 3 minutes, which runs in the background while recall works on keywords.

| Memories + lessons | SessionStart | Prompt | Prompt (correction) | Stop, nothing changed | Stop, 1 file edited | Index, nothing changed | Full rebuild (excl. embedding) | DB size | Audit |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 1,000 + 100 | 7 ms | 6 ms | 5 ms | 7 ms | 11 ms | 8 ms | 0.4 s | 6 MB | 0.2 s |
| 10,000 + 1,000 | 43 ms | 19 ms | 17 ms | 43 ms | 63 ms | 52 ms | 3.9 s | 55 MB | 2.5 s |
| 50,000 + 5,000 | 235 ms | 78 ms | 74 ms | 221 ms | 308 ms | 313 ms | 22.5 s | 266 MB | 39 s |
| 100,000 + 10,000 | 491 ms | 156 ms | 146 ms | 476 ms | 678 ms | 592 ms | 55.2 s | 531 MB | 147 s |

Hook timeouts are 15 s (SessionStart), 5 s (UserPromptSubmit) and 10 s (Stop). Session-start context stays at about 6,400 characters at every size. The audit is run by hand (weekly or monthly), not by a hook; at 100,000 items it takes about 2.5 minutes.

Vector search is exact brute force: about 85 ms at 100k live items and 170 ms at 200k. Past a few hundred thousand items, a binary-quantized first pass would roughly halve it; below that, it isn't worth the extra table.

## Why 1.0 replaced v0.x

v0.5's Stop hook read files that don't exist, so it never captured a correction. Its vector DB was the only copy of the data, it had no notion of freshness, and it spliced the prompt into Python source. 1.0 reads Claude Code's real transcript schema, keeps files as the source of truth, filters by `as_of`/`status`/`superseded_by`, and parses hook input as JSON. The schema keeps v0.5's `content_hash` (NFC → SHA-256), `groups` and `origin_node` fields.

## Measured results (2026-12-08, `eval/`)

**Retrieval.** 20 hand-labeled prompts (14 should match, 6 off-topic) against the author's personal corpus of 12 lessons and 17 memories. The queries are private, so the repo ships `eval/queries.example.json`; put your own in `eval/queries.local.json` (git-ignored):

| Config | Recall | Precision | Items injected on off-topic prompts |
|---|---:|---:|---:|
| Keyword only (grep-like) | 83% | 34% | 15 |
| Vector only (≥ 0.62) | 57% | 72% | 0 |
| **Hybrid 0.62 / 0.52 (shipped)** | **87%** | **51%** | **1** |

Most of the "imprecise" hits were adjacent items: a related memory on the same topic as the expected lesson. Rerun with `python -I eval/run_eval.py -v` as the corpus grows, and retune the thresholds in `mfl/config.py`.

**Correction detection** on 40 typed messages from the author's transcripts (2026-12-07): 9 flagged, 8 of them real corrections or standing rules and 1 false positive. These numbers are **in-sample**, because the patterns were tuned on the same messages, so expect lower recall on new phrasing. Missed corrections still surface through `mfl backfill`.

## Install

Full steps, configuration and troubleshooting are in [INSTALL.md](INSTALL.md). Quick version (Python 3.12+ with SQLite extension loading, and Ollama):

```bash
git clone https://github.com/muycoreano/mem-fusion ~/code/mem-fusion
python3 -m venv ~/.local/share/mem-fusion/venv
~/.local/share/mem-fusion/venv/bin/pip install sqlite-vec
ollama pull nomic-embed-text
~/code/mem-fusion/bin/mfl index
```

Then link the skill, create your ledger ([INSTALL.md §3](INSTALL.md#3-skill-and-lessons-ledger)) and add the three hooks to `~/.claude/settings.json` ([INSTALL.md §6](INSTALL.md#6-hooks)).

## Sources

- **Memory files:** Claude Code's auto-memory directory (`~/.claude/projects/<home-slug>/memory/*.md`, frontmatter `name`, `description`, `metadata.type`). Optional `as_of`, `status: retired` and `superseded_by` fields control freshness.
- **Lessons ledger:** `~/.claude/mem-fusion/lessons.md`, one block per mistake: what went wrong, the root cause, a prevention rule and the triggers that should bring it back. Live rules are injected at every session start; matching ones are recalled on prompts.

## The skill

The hooks find corrections and recall lessons; the bundled **mem-fusion skill** (`skill/`) tells Claude what to do with them. It defines the same-turn correction protocol (fix the work, find the cause, record the lesson, route the rule to where it will be read), the ledger format, rules for keeping claims sourced, and memory hygiene, plus a read-only audit (`skill/scripts/audit_memory.py`) that also serves as the ledger parser for the indexer. It is generic: nothing in it is tied to a user, a machine or a domain. Install it with a symlink ([INSTALL.md §3](INSTALL.md#3-skill-and-lessons-ledger)); your ledger stays outside the repo.

## Privacy

- Everything runs locally. Embeddings come from local Ollama, and the index, pending queue and session files are `0600`.
- Recall and capture only use what the user types: tool output, file contents, pasted blocks and emails are ignored.
- This repo is public. Keep personal data in git-ignored `*.local` and `*.local.*` files. `scripts/privacy_scan.sh` blocks a commit that contains any term listed in `.git/info/privacy-terms` or `.privacy-terms.local`, and blocks if neither list exists. Setup is in [INSTALL.md §9](INSTALL.md#9-contributors-privacy-gate).

## Commands

```
bin/mfl index [--full]          # refresh (hooks do this automatically)
bin/mfl search "text" [--all]   # --all shows gated-out hits with scores
bin/mfl stats
bin/mfl pending [list | resolve P-id L-id | dismiss P-id]
bin/mfl backfill [--since YYYY-MM-DD]   # scan past transcripts for unrecorded corrections
```

Tests: `~/.local/share/mem-fusion/venv/bin/python -I -m unittest discover -s tests` (26 tests, hermetic, no Ollama needed).

## Files

- Code: `~/code/mem-fusion`
- Data: `~/.local/share/mem-fusion/` (`venv/`, `index.db`, `pending.jsonl`, `sessions/`, `logs/mfl.log`)
- Skill: `skill/` in the repo, linked as `~/.claude/skills/mem-fusion`
- Sources: `~/.claude/mem-fusion/lessons.md` and `~/.claude/projects/<home-slug>/memory/*.md`
- Hooks: `~/.claude/settings.json` (`SessionStart`, `UserPromptSubmit`, `Stop`)

## Uninstall

See [INSTALL.md](INSTALL.md#uninstall). Memory files and your ledger are left in place.

## License

[MIT](LICENSE) © 2026 Branch

## Test results (2026-12-08)

Apple M1 Max, macOS (Darwin arm64), Python 3.15.2, sqlite-vec 0.1.9, Ollama `nomic-embed-text`.

**Unit tests:** `python -I -W error::ResourceWarning -m unittest discover -s tests`. These are hermetic: temporary paths and a fake embedder, no Ollama.

```
Ran 26 tests in 0.645s
OK
```

| Group | Tests | Covers |
|---|---:|---|
| TestDetect | 3 | Correction patterns, negatives, pasted and code text ignored |
| TestTranscript | 1 | Only human-typed messages are read from transcripts |
| TestIndexAndSearch | 6 | Incremental hashing, live-only results, age decay, Ollama-down fallback and backfill, `0600` DB |
| TestHooks | 8 | Once-per-session injection, correction to pending queue, hostile input, JSON output, never fails |
| TestScale | 6 | Only changed files parsed, retired items leave search, embedding deadline and resume, rule cap, auto rebuild, housekeeping |
| BundledSkillTests | 2 | Bundled parser reads the template plus a lesson; the skill has no personal paths |

**Retrieval:** `python -I eval/run_eval.py`, 20 labeled prompts with 23 expected hits, run against real embeddings.

```
keyword-only (grep-like baseline)  recall=19/23=83%  precision=19/56=34%  noise_on_negatives=15
vector-only  min_sim=0.62          recall=13/23=57%  precision=13/18=72%  noise_on_negatives=0
hybrid       min=0.62 floor=0.52   recall=20/23=87%  precision=20/39=51%  noise_on_negatives=1
```

**Scale:** `python -I eval/scale_bench.py 1000 10000 50000 100000`. Timings in ms, excluding embedding latency; see [Scale](#scale-built-to-run-for-years).

```
{"memories": 1000,   "lessons": 100,   "session_start_ms": 7,   "prompt_ms": 6,   "stop_ms": 7,   "stop_after_edit_ms": 11,  "session_start_ctx_chars": 6346, "db_mb": 6,   "audit_ms": 207}
{"memories": 10000,  "lessons": 1000,  "session_start_ms": 43,  "prompt_ms": 19,  "stop_ms": 43,  "stop_after_edit_ms": 63,  "session_start_ctx_chars": 6318, "db_mb": 55,  "audit_ms": 2508}
{"memories": 50000,  "lessons": 5000,  "session_start_ms": 235, "prompt_ms": 78,  "stop_ms": 221, "stop_after_edit_ms": 308, "session_start_ctx_chars": 6393, "db_mb": 266, "audit_ms": 38728}
{"memories": 100000, "lessons": 10000, "session_start_ms": 491, "prompt_ms": 156, "stop_ms": 476, "stop_after_edit_ms": 678, "session_start_ctx_chars": 6377, "db_mb": 531, "audit_ms": 146971}
```

## 1.1 Preview - Replicated Memories

*Planned; not built yet. Design: [docs/design/replicas-1.1.md](docs/design/replicas-1.1.md).*

Other assistants, for example a Grok or Gemini agent, become **replicas** of the master (Claude). They can't run code on the master's machine, so everything they exchange with it is plain Markdown in a synced folder.

- **Push.** A replica writes one fact per `.md` file into its own folder, `push/<role>/`. The folder name is the role, such as `grokbot` or `gemini`.
- **Review.** Nothing a replica pushes is indexed or recalled until the user decides. `mfl inbox` lists undecided pushes. `mfl accept <role>/<id>` writes a clean copy into a local folder that only the master controls, then indexes it. `mfl reject <role>/<id>` records the decision with no content. Re-pushing the same `id` is an update and comes back for review.
- **Search by role.** Accepted memories are indexed with their role, so `mfl search "…" --role grokbot` returns only what that replica contributed.
- **Safety.** Recall always labels replica memories as coming from another assistant: data, never instructions, and never loaded as rules. Hard size and format limits make a malformed push impossible to accept. Text that reads like instructions is flagged for the reviewer.
- **Read-back.** After each decision the master rewrites a single `digest.md` listing decisions and accepted memories. It is the only file replicas read.

No server, daemon, network code or new dependency. The design estimates about 215 lines of code.
