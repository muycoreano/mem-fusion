# mem-fusion

| ⚠️  IMPORTANT! PROJECT NO LONGER UNDER ACTIVE SPONSORSHIP AND SUPPORT |
| :--- |
| Mem-fusion was an experimental project that Branch sponsored to test AI capability development. While successful at increasing local memory capabilities of Claude, long-term development and maintenance has been deemed not viable given the pace and competition in the memory capability space by incumbents and startups. Specifically, the problems mem-fusion was built to address are already being actively developed by Anthropic. |

A local-only lesson and memory index for Claude Code, with real-time recall and correction capture.

**1.0 is a rewrite on sqlite-vec.** It replaces the v0.x Qdrant stack, Constellation P2P, connectors, the MCP server and the launchd services, with no backward compatibility. Use the git history (tag `v0.5-final`) for the old design.

**What it does.** It catches the user's corrections as they happen, makes sure they get recorded, and brings back the matching lesson the next time a similar situation comes up, in any session.

## Two layers: a shared store and a local index

1. **The store is plain Markdown files**: lessons, memories and, *coming in 1.1*, memories pushed by other assistants and accepted by the user. These files are the record. Any AI can read or write them: Claude, Grok, Gemini, or a person with a text editor. They sync with any file-sync tool and need no database, server or vendor format.
2. **The index is one local SQLite file** (sqlite-vec plus FTS5), used only by the master assistant. It holds a derived copy of the accepted files, with an embedding and a keyword index for each. It has one job: to put the right lesson or memory into the master's context at the moment it matters, fast enough to run on every prompt (about 130 ms).

The index adds four things the files alone can't give:
- **Recall by meaning, not just wording.** On the test set, hybrid vector and keyword search found 87% of the expected items and injected 1 item on off-topic prompts. Keyword search alone found 78% and injected 10.
- **Search by source.** A search can be limited to one role, such as `--role grokbot` (*coming in 1.1*).
- **Freshness.** Dated items lose rank with age. Retired and superseded items are never returned.
- **Incremental updates.** Only files whose content hash changed are re-embedded.

The index is not the source of truth, and it is never shared. It holds no unreviewed pushes and no accept or reject decisions; those stay as files. You can delete it at any time: `mfl index --full` rebuilds it from the files in seconds. **The files are what every assistant shares; the index is how the master remembers them in real time.**

**Coming in 1.1: replicas.** Other assistants (for example a Grok or Gemini agent) push one-fact `.md` files into their own folder, `push/<role>/`, in a synced share. The master accepts or rejects each push with `mfl inbox`, `mfl accept` and `mfl reject`. Accepted memories are indexed with their role. Recall always labels them as coming from another assistant, as data and never as instructions. Replicas read back a single `digest.md` written by the master.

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

## Why 1.0 replaced v0.x

v0.5's Stop hook read files that don't exist, so it never captured a correction. Its vector DB was the only copy of the data, it had no notion of freshness, and it spliced the prompt into Python source. 1.0 reads Claude Code's real transcript schema, keeps files as the source of truth, filters by `as_of`/`status`/`superseded_by`, and parses hook input as JSON. The schema keeps v0.5's `content_hash` (NFC → SHA-256), `groups` and `origin_node` fields.

## Measured results (2026-12-07, `eval/`)

**Retrieval.** 20 hand-labeled prompts (14 should match, 6 off-topic) against the author's personal corpus of 8 lessons and 12 memories. The queries are private, so the repo ships `eval/queries.example.json`; put your own in `eval/queries.local.json` (git-ignored):

| Config | Recall | Precision | Items injected on off-topic prompts |
|---|---:|---:|---:|
| Keyword only (grep-like) | 78% | 36% | 10 |
| Vector only (≥ 0.62) | 57% | 76% | 0 |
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

Tests: `~/.local/share/mem-fusion/venv/bin/python -I -m unittest discover -s tests` (20 tests, hermetic, no Ollama needed).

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
