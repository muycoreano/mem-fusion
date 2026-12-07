# mem-fusion

| ⚠️  IMPORTANT! PROJECT NO LONGER UNDER ACTIVE SPONSORSHIP AND SUPPORT |
| :--- |
| Mem-fusion was an experimental project that Branch sponsored to test AI capability development. While successful at increasing local memory capabilities of Claude, long-term development and maintenance has been deemed not viable given the pace and competition in the memory capability space by incumbents and startups. Specifically, the problems mem-fusion was built to address are already being actively developed by Anthropic. |

A local-only lesson and memory index for Claude Code, with real-time recall and correction capture.

**1.0 is a rewrite on sqlite-vec.** It replaces the v0.x Qdrant stack, Constellation P2P, connectors, the MCP server and the launchd services, with no backward compatibility. Use the git history (tag `v0.5-final`) for the old design.

**What it does.** It catches the user's corrections as they happen, makes sure they get recorded, and brings back the matching lesson the next time a similar situation comes up, in any session. Files stay the source of truth: the lessons ledger and Claude's memory files. The SQLite index is derived from them and can be deleted and rebuilt at any time.

## How it works

Every hook prints a status line in the Claude Code UI, so you can see it working:

```
mem-fusion ▸ active · 14 items indexed · 6 rules loaded · 0 pending correction(s) · vectors ok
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
| SessionStart | Refreshes the index if sources changed and warms the embedding model. Injects all live rules from `lessons.md` and any corrections from earlier sessions that were never recorded | ~140 ms |
| UserPromptSubmit | Searches lessons and memories with the prompt and injects up to 3 matches with `as_of` and source path (each item once per session). If the prompt reads as a correction, tells Claude to record it this turn | ~130 ms |
| Stop | If a flagged correction produced no change to `lessons.md` or memory, adds it to `pending.jsonl`. Stores changed lessons and memories in the index right away (incremental; falls back to a background run if another session holds the lock) | 3–100 ms |

Retrieval is hybrid. It combines sqlite-vec cosine similarity (nomic-embed-text through local Ollama, with the `search_query:`/`search_document:` prefixes) and FTS5 BM25 keyword search, merged by reciprocal rank.
- **Relevance gate:** an item is injected if its similarity is ≥ 0.62, or ≥ 0.52 with a keyword hit.
- **Live items only:** retired and superseded items are never returned.
- **Freshness:** `project` and `reference` memories lose half their rank every 120 and 365 days respectively.
- **Ollama down:** search falls back to the top keyword hits, and missing vectors are filled in on the next index run.

## What changed from v0.5

| v0.5 issue | Here |
|---|---|
| The Stop hook read `~/.claude/sessions/*.jsonl` (no such files) and a top-level `role` key (absent), so it never captured anything | Reads Claude Code's real transcript schema (`type` plus `message.role`) and skips tool results, meta lines and pasted blocks |
| The prompt was spliced into Python source (`"""${PROMPT}"""`) | The prompt is parsed from stdin JSON in Python. Tested with hostile input |
| No freshness: cosine similarity only, dedup only on identical text | `as_of`, `status` and `superseded_by` filters, age decay, `as_of` shown on every injected item |
| No correction capture | Pattern detection (including terse, emphatic styles), a this-turn nudge, and a pending queue as backstop |
| Qdrant + Ollama + launchd services; the vector DB was the only copy | One SQLite file (`0600`); files are canonical; only Ollama is needed |
| File-write hook stored the first 300 characters of new files | Removed. Nothing is captured from tool output, files or email |
| Session-start query built from the cwd name and git info (useless from `~`) | Injects the live rules instead |

The schema keeps v0.5's `content_hash` (NFC → SHA-256), `groups` (default `["personal"]`) and `origin_node`, so Constellation sync can be added later.

## Measured results (2026-12-06, `eval/`)

**Retrieval.** 20 hand-labeled prompts (14 should match, 6 off-topic) against the author's personal corpus of 6 lessons and 7 memories. The queries are private, so the repo ships `eval/queries.example.json`; put your own in `eval/queries.local.json` (git-ignored):

| Config | Recall | Precision | Items injected on off-topic prompts |
|---|---:|---:|---:|
| Keyword only (grep-like) | 91% | 46% | 8 |
| Vector only (≥ 0.62) | 57% | 76% | 0 |
| **Hybrid 0.62 / 0.52 (shipped)** | **87%** | **53%** | **1** |

Most of the "imprecise" hits were adjacent items: a related memory on the same topic as the expected lesson. Rerun with `python -I eval/run_eval.py -v` as the corpus grows, and retune the thresholds in `mfl/config.py`.

**Correction detection** on 39 typed messages from the author's transcripts (2026-12-06): 6 of 6 real corrections and standing rules flagged, plus 1 false positive. These numbers are **in-sample**, because the patterns were tuned on the same messages, so expect lower recall on new phrasing. Missed corrections still surface through `mfl backfill`.

## Install

Requires macOS or Linux, Python 3.12+ with SQLite extension loading, and [Ollama](https://ollama.com).

```bash
git clone https://github.com/muycoreano/mem-fusion ~/code/mem-fusion
python3 -m venv ~/.local/share/mem-fusion/venv
~/.local/share/mem-fusion/venv/bin/pip install sqlite-vec
ollama pull nomic-embed-text
~/code/mem-fusion/bin/mfl index
```

Then add one hook entry per event to `~/.claude/settings.json` (merge with any existing `hooks`):

```json
{"hooks": {
  "SessionStart":     [{"hooks": [{"type": "command", "timeout": 15, "command": "~/.local/share/mem-fusion/venv/bin/python -I ~/code/mem-fusion/bin/mfl hook SessionStart"}]}],
  "UserPromptSubmit": [{"hooks": [{"type": "command", "timeout": 5,  "command": "~/.local/share/mem-fusion/venv/bin/python -I ~/code/mem-fusion/bin/mfl hook UserPromptSubmit"}]}],
  "Stop":             [{"hooks": [{"type": "command", "timeout": 10, "command": "~/.local/share/mem-fusion/venv/bin/python -I ~/code/mem-fusion/bin/mfl hook Stop"}]}]
}}
```

Paths are set in `mfl/config.py`, and each can be overridden with an `MFL_*` environment variable.

## Sources

- **Memory files:** Claude Code's auto-memory directory (`~/.claude/projects/<home-slug>/memory/*.md`, frontmatter `name`, `description`, `metadata.type`). Optional `as_of`, `status: retired` and `superseded_by` fields control freshness.
- **Lessons ledger** (optional): a markdown ledger of past mistakes. It's read through an external parser that prints JSON for `--dump-lessons`, one object per lesson with `id, domain, title, status (active|promoted|retired), as_of, date, superseded_by, triggers[], rule`. Set `MFL_LESSONS` and `MFL_AUDIT` to point at yours. Without a parser, lessons are skipped and only memory files are indexed.

## Privacy

- Everything runs locally. Embeddings come from local Ollama, and the index, pending queue and session files are `0600`.
- Recall and capture only use what the user types: tool output, file contents, pasted blocks and emails are ignored.
- This repo is public. Keep personal data in git-ignored `*.local.*` files. `scripts/privacy_scan.sh` blocks a commit that contains any term listed in `.privacy-terms.local` or `.git/info/privacy-terms`, and blocks if neither list exists. Install it with `ln -s ../../scripts/privacy_scan.sh .git/hooks/pre-commit`.

## Commands

```
bin/mfl index [--full]          # refresh (hooks do this automatically)
bin/mfl search "text" [--all]   # --all shows gated-out hits with scores
bin/mfl stats
bin/mfl pending [list | resolve P-id L-id | dismiss P-id]
bin/mfl backfill [--since YYYY-MM-DD]   # scan past transcripts for unrecorded corrections
```

Tests: `~/.local/share/mem-fusion/venv/bin/python -I -m unittest discover -s tests` (18 tests, hermetic, no Ollama needed).

## Files

- Code: `~/code/mem-fusion`
- Data: `~/.local/share/mem-fusion/` (`venv/`, `index.db`, `pending.jsonl`, `sessions/`, `logs/mfl.log`)
- Sources: `~/.claude/skills/make-claude-better/lessons.md` and `~/.claude/projects/<home-slug>/memory/*.md`. The lesson parser is that skill's `scripts/audit_memory.py --dump-lessons`.
- Hooks: `~/.claude/settings.json` (`SessionStart`, `UserPromptSubmit`, `Stop`)

## Uninstall

Remove the three `mfl hook` entries from `~/.claude/settings.json` (or disable them in `/hooks`), then run `rm -rf ~/.local/share/mem-fusion`. Nothing else is touched. Optionally run `ollama rm nomic-embed-text`.
