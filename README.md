# mem-fusion

**Local memory for Claude, Grok and ChatGPT.** mem-fusion saves project facts and corrections in Markdown and brings relevant ones into later conversations.

Suppose you tell your assistant to use `pnpm`. In a new session, you ask for the command to add Zod. With the saved rule, the assistant can answer `pnpm add zod` even though you never named the package manager in that session.

[Install](#install) · [How it works](#how-it-works) · [Performance](#proof) · [ChatGPT benchmark](#chatgpt-via-codex)

## Where it works

| Assistant | Setup | How memory reaches the assistant |
|---|---|---|
| **Claude Code** | [Local hooks](INSTALL.md#6-hooks) | Rules load at session start. Each prompt triggers a search. |
| **Claude Desktop** | [Desktop extension](INSTALL.md#claude-desktop) | Standing instructions ask Claude to call the memory tools. |
| **Grok Bot** | [Custom MCP server](INSTALL.md#grok-bot) | The bot calls the memory tools on its own computer. |
| **ChatGPT via Codex** | [Local Codex hooks](INSTALL.md#chatgpt-with-local-codex) | Rules load at session start. Each prompt triggers a search. This requires a local Codex client. |

**Automatic hooks.** Claude Code and Codex ask the assistant to save a correction when they detect one. At the end of the turn, the Stop hook checks for a matching write in that session. If it cannot confirm one, the correction stays on a list for follow-up. ChatGPT browser chats alone cannot run local hooks.

**Tool-based access.** Claude Desktop and Grok Bot use four tools from `mfl mcp`. They call `memory_rules` and `memory_recall` to read, `memory_record` to save and `memory_flag` to leave a reminder. Recall depends on the assistant making the call. See [Grok Bot limitations](INSTALL.md#limits-today).

**Storage.** Claude Code, Claude Desktop and Codex can share the same files on one computer. Grok Bot shares one store across bots on the account. mem-fusion does not sync stores between computers. Recalled text becomes part of the context sent to the assistant.

## Why mem-fusion?

- **Find rules beyond a short index.** Search combines keywords with local Ollama embeddings and falls back to keywords when Ollama is unavailable. Each prompt gets up to three matches.
- **Keep corrections visible.** A lesson records what went wrong, how to avoid it and which situations should bring it back.
- **Check freshness.** Recalled items include a source and an as-of date when available. Older items rank lower and retired entries drop out of search.

On 20 labeled prompts, hybrid search found 87% of expected items and returned one item on unrelated prompts. Keyword search found 83% and returned 15. [Performance results](#proof) cover retrieval, correction detection and scale. [Grok Bot field results](TEST-RESULTS.md#grok-bot-built-in-memory-versus-mem-fusion-reported-2026-12-17) come from a user deployment. Automated tests cover the MCP server, Claude Code hooks and Codex transcript handling. They do not exercise a live Claude Desktop chat.

## Install

For a new install, choose the guide for your assistant. For an existing store, [upgrade in place](CHANGELOG.md#how-to-upgrade-for-an-ai-agent) before adding another client.

| Client | First steps |
|---|---|
| Claude Code | Follow [steps 1–7](INSTALL.md#1-requirements) for Python, Ollama, the skill, the index and the hooks. |
| Claude Desktop | Set up the local store, then [build and open the extension](INSTALL.md#claude-desktop). |
| Grok Bot | Follow the [bot setup](INSTALL.md#grok-bot) on the bot’s computer. Ollama is optional. |
| ChatGPT via Codex | [Connect the three local hooks](INSTALL.md#chatgpt-with-local-codex) and run the isolated correction test. |

For a guided install with Claude Code, run the following and ask Claude to follow `INSTALL.md` and verify each step.

```bash
git clone https://github.com/muycoreano/mem-fusion ~/code/mem-fusion
cd ~/code/mem-fusion && claude
```

If you still use Qdrant, follow the [v0.x migration guide](UPGRADE-TO-V1.x-FROM-V0.x.md) first.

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

**Markdown files are the source of truth.**

- **The store is plain Markdown.** The assistant can update two sources that you can also read and edit directly.
  - **Memory files:** Claude Code's auto-memory directory, `~/.claude/projects/<home-slug>/memory/*.md`, with frontmatter `name`, `description` and `metadata.type`. Optional `as_of`, `status: retired` and `superseded_by` control freshness.
  - **Lessons ledger:** `~/.claude/mem-fusion/lessons.md`, one block per mistake: what went wrong, the root cause, a prevention rule, and the triggers that should bring it back.
- **The index is one local SQLite file** (`~/.local/share/mem-fusion/index.db`, sqlite-vec plus FTS5). It holds an embedding and a keyword entry for each live item. Delete it at any time; `mfl index --full` rebuilds it from the files.

**Three hooks handle recall and corrections.** The hook returns a status line in `systemMessage` and passes recalled text to the assistant in `additionalContext`. The timings below come from the Claude Code tests.

| Hook | What it does | Measured cost |
|---|---|---|
| SessionStart | Refreshes the index if files changed. Injects the most recently confirmed live rules from the ledger, up to 6,000 characters, and any corrections from earlier sessions that were never recorded | model load + 7–420 ms |
| UserPromptSubmit | Searches with the prompt and injects up to 3 matches, each with its `as_of` date and source path, once per session. If the prompt reads as a correction, asks the assistant to record it this turn | query embedding (~90 ms) + 6–150 ms |
| Stop | Checks changed files against this session’s tool calls. Queues unconfirmed corrections and indexes changes | 7–620 ms |

**Retrieval is hybrid.** sqlite-vec cosine similarity (nomic-embed-text through local Ollama) and FTS5 keyword search, merged by reciprocal rank.

- **Relevance gate:** an item is injected if its similarity is ≥ 0.62, or ≥ 0.52 with a keyword hit, and it is within 0.12 of the best hit's similarity, so a strong match is not joined by weak ones.
- **Ranking:** a lesson goes ahead of a memory that ties with it. `project` and `reference` memories lose a little rank with age (half-lives 120 and 365 days, at most 4% of the score), enough to put the newer of two items on one topic first. Retired and superseded items are never returned.
- **Ollama down:** search falls back to keyword hits, and missing vectors are filled in on the next run.

**Claude Code can check a rule before a tool runs (1.3.3).** A lesson may carry a `guard` line, `<Tool> ~ <regular expression>`, for example `Bash ~ git push .*--force`. When a session is about to make a matching tool call, the `PreToolUse` hook holds that one call and gives the rule as the reason; the same call sent again goes through. Once per lesson per session, about 7 ms for 200 guards, and off until a lesson has a guard.

**The skill explains how to record a correction.** The bundled `skills/mem-fusion/` defines the same-turn correction protocol (fix the work, find the cause, record the lesson), the ledger format, rules for keeping claims sourced, and memory hygiene. It includes a read-only audit, `skills/mem-fusion/scripts/audit_memory.py`.

Its optional parts are listed under [The skill](#the-skill).

**It is built to run for years.**

- **Work scales with change, not corpus size.** Only files whose mtime or size changed are parsed, and only changed content is re-embedded.
- **Fixed budgets.** Session start injects at most 6,000 characters; recall injects at most 3 items (1,800 characters); hooks stop embedding at a deadline and leave the rest to a background run.
- **Self-maintaining.** A schema or embedding-model change triggers an automatic rebuild. The log rotates, and old session state and decided pending entries are pruned.

**Privacy.**

- Local Ollama creates embeddings. The index, pending queue and session files have `0600` permissions. Keep secrets out of memory files because a connected model can receive recalled text.
- The Stop hook reads tool calls from the local transcript to check whether the session saved a correction. The Codex reader ignores tool output.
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

**Tests.** 279 hermetic tests, no Ollama needed: `~/.local/share/mem-fusion/venv/bin/python -I -m unittest discover -s tests`. They include the quality gate: recall, accuracy, learning, scale and parallel sessions are measured on a labeled corpus and must stay within `eval/quality/thresholds.json`. The full scorecard is `python -I eval/quality/run.py`; see [TEST-RESULTS.md](TEST-RESULTS.md#quality-suite-2026-12-13).

### ChatGPT via Codex

On December 30, 2026, ChatGPT-authenticated Codex (`gpt-6.3-astra`) followed **12 of 12 saved conventions** with mem-fusion context and **0 of 12** without it. For example, the same request to add Zod produced `npm install zod` without context and `pnpm add zod` with the saved rule.

Each of the 12 synthetic prompts ran once per condition in a fresh session with native memory off. All rules fit in the opening context. This tests whether the model follows supplied rules. It leaves large-store retrieval, automatic correction capture and ChatGPT web memory untested.

[Compare the replies and reproduce the benchmark](TEST-RESULTS.md#chatgpt-via-codex)

## Roadmap

Releases with their dates and what is planned are in [ROADMAP.md](ROADMAP.md), which is corrected at every release. What each release changed, and how to upgrade to it, is in [CHANGELOG.md](CHANGELOG.md).

## The skill

The bundled skill lives in `skills/mem-fusion/`. The table describes its Claude Code capabilities. For Codex, see the [local setup guide](INSTALL.md#chatgpt-with-local-codex).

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
