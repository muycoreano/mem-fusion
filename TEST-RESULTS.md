# mem-fusion test results (2026-12-08)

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

**Scale:** `python -I eval/scale_bench.py 1000 10000 50000 100000`. Timings in ms, excluding embedding latency; see [Proof](README.md#proof) in the README.

```
{"memories": 1000,   "lessons": 100,   "session_start_ms": 7,   "prompt_ms": 6,   "stop_ms": 7,   "stop_after_edit_ms": 11,  "session_start_ctx_chars": 6346, "db_mb": 6,   "audit_ms": 207}
{"memories": 10000,  "lessons": 1000,  "session_start_ms": 43,  "prompt_ms": 19,  "stop_ms": 43,  "stop_after_edit_ms": 63,  "session_start_ctx_chars": 6318, "db_mb": 55,  "audit_ms": 2508}
{"memories": 50000,  "lessons": 5000,  "session_start_ms": 235, "prompt_ms": 78,  "stop_ms": 221, "stop_after_edit_ms": 308, "session_start_ctx_chars": 6393, "db_mb": 266, "audit_ms": 38728}
{"memories": 100000, "lessons": 10000, "session_start_ms": 491, "prompt_ms": 156, "stop_ms": 476, "stop_after_edit_ms": 678, "session_start_ctx_chars": 6377, "db_mb": 531, "audit_ms": 146971}
```

## Quality suite (2026-12-13)

`python -I eval/quality/run.py --sizes 0,1000,10000`: one scorecard for the five things mem-fusion has to get right. It drives the hooks the way Claude Code does, against temporary stores built from a labeled, invented corpus (`eval/quality/corpus.py`: 28 memories, 12 lessons, 52 prompts, 80 messages labeled as corrections or not). `eval/quality/thresholds.json` holds a floor or ceiling for each gated number, and `tests/test_quality.py` runs the same suites at small sizes, so the unit tests and CI fail on a regression.

The numbers need no Ollama: `eval/quality/vectors.bin` holds the vectors `nomic-embed-text` produced for every labeled text, and the suite replays them. `--embedder ollama` asks the live model instead and gave the same recall, accuracy and learning figures on the day. After changing the corpus, or the text mem-fusion embeds for an item, rerun with `--record`.

| Area | Metric | Value | Gate |
|---|---|---:|---|
| Recall | Expected items injected, prompts using the item's words | 100% | ≥ 99% |
| | Expected items injected, paraphrased prompts | 62% | ≥ 61% |
| | Expected items injected, an outdated twin in the store | 100% | 100% |
| | Mean reciprocal rank of the first expected item, before the gate | 0.88 | ≥ 0.87 |
| | Long memories (added 2026-12-24): the first hit is the section holding the answer | 17 of 18 | ≥ 94% |
| | Long memories: the injected text contains the answer (13 of 18 with one row per file, as before 1.3.8) | 17 of 18 | ≥ 94% |
| Accuracy | Injected items that were expected or an accepted neighbor | 63% | ≥ 62% |
| | Irrelevant prompts that got an injection | 1 of 10 | ≤ 10% |
| | Retired or superseded items served | 0 | 0 |
| | Edits taking effect by the next session (edit, retire, delete, supersede, add, newest first, newest first when the older is the closer match) | 7 of 7 | all |
| Learning | Correction detector precision / recall on 140 labeled messages | 99% / 94% | ≥ 97% / ≥ 93% |
| | The same on the 60 held-out messages the patterns were never tuned on | 96% / 87% | ≥ 90% / ≥ 80% |
| | Recorded correction recalled by a later, differently worded prompt (12 cases) | 12 of 12 | all |
| | Unrecorded correction queued, shown next session, cleared when resolved | 5 of 5 | all |
| Scale | Recall kept with 1,000 / 10,000 unrelated items | 97.5% / 97.5% | ≥ 97% |
| | Wanted item still injected with 25 closer neighbours crowding it out of the vector top 20 (30 prompts) | 100% | ≥ 97% |
| | Prompt hook p95 at 1,000 / 10,000 items | 9 ms / 26 ms | ≤ 150 / 300 ms |
| | Stop hook after one edit at 1,000 / 10,000 | 12 ms / 60 ms | ≤ 300 / 900 ms |
| | SessionStart at 1,000 / 10,000 | 11 ms / 83 ms | ≤ 500 / 200 ms |
| | First SessionStart on a store, which reads every file once, at 1,000 / 10,000 | 39 ms / 360 ms | not gated |
| Parallel | 12 sessions claim one step: winners | 1 | exactly 1 |
| | 12 sessions each claim and finish their own step: lost updates | 0 | 0 |
| | Index runs and hooks from 12 processes while files change: crashes, bad rows, hook errors | 0 / 0 / 0 | 0 |
| | 12 sessions end together, each with an unrecorded correction: lost | 0 | 0 |
| | One MCP client (`mfl mcp`) flags 12 corrections and records 12 lessons and 12 memories, each between a session's correction and its Stop: tool errors, lost writes, session corrections hidden by the chat's writes | 0 / 0 / 0 | 0 |
| | `memory_recall` over stdio after those writes, p95 | 7 ms | not gated |
| | Write guard with 20 leases held: wrong answers, p95 | 0, 0.9 ms | 0, ≤ 30 ms |
| | Lesson guards on a Bash call none of them matches, with 0 and with 200 guarded lessons: p95 | 0.6 ms, 6.9 ms | ≤ 30 ms |

Timings are in-process on an Apple M1 Max and exclude the embedder (about 90 ms per prompt).

**What the first run found.**
- **Corrections were lost when sessions ended together** (fixed since: the queue is now written under a lock). `capture.add_pending` read, rewrote and renamed `pending.jsonl` through one shared `pending.tmp`, with no lock. With 12 Stop hooks at once, up to 4 of 12 corrections never reached the queue, and a Stop hook sometimes reported `FileNotFoundError`.
- **SessionStart cost grew with the store** (fixed since: the board remembers which files it has read). Building the workstream board opened every memory file (`work.all_open`): 430 ms at 10,000 memories, most of the hook. The table above this section has 43 ms at that size, measured before workstreams existed.
- **Recall was weak on paraphrase and precision was low** (improved since: rank adjustments sized in ranks, and a gate relative to the best hit; the table shows the result). On the first scorecard about half of the paraphrased prompts missed (52%), and three of five injected items were not the wanted one. This matches the 20-prompt eval above (87% recall, 51% precision) on a public corpus that anyone can rerun.
- **The detector missed polite and indirect corrections** ("please use the template next time", "that test was passing before your change") and flagged "broken" and "always" in ordinary requests (improved since: new pattern kinds, and guards for questions and relayed words). The first 80 labeled messages flattered it: on 60 more, written before any pattern was changed, the old patterns caught 2 of 30 corrections. The new ones catch 26 of 30 there, and those 60 stay held out: patterns are tuned on the 80 and judged on the 60. `run.py -v` lists every miss.

Both defects were first recorded in `thresholds.json` with a `known` note, which reports a miss without failing the gate; the notes came out with the fixes, so both gates are on. A new defect that cannot be fixed at once is recorded the same way.

**The gate is tested.** `TestGateCanFail` breaks one behavior at a time (recall returns nothing, the relevance gate is open, dead items are indexed as live, the detector sees nothing, edits are never indexed) and checks that the matching metric fails.

**What the suite does not measure.**
- Whether a model follows a recalled rule. That is `eval/corrected_once`, which needs `claude -p` and costs money.
- Semantic crowding at scale under the default embedder. Scale filler gets hashed bag-of-words vectors, so it crowds keyword search only. `--embedder ollama --suite scale` embeds the filler for real: recall kept at 1,000 items was 94% that way.
- How far apart relevant items sit on a real store. The corpus texts are short, so related items score close together; on a private store of longer memories a relative-gate margin of 0.06, the best value here, lost 3 of 23 expected items, and 0.12 lost none. Settings chosen on this corpus need a check on a real store before they ship.
- Detector quality on real conversations: the 140 messages are invented.
- `/mem-fusion creative`, peer machines and anything outside Claude Code's hooks.

## Corrected-Once: versus Claude Code without mem-fusion (2026-12-13)

`python -I eval/corrected_once/run.py --model sonnet --sizes 0,400`. Twelve synthetic cases. Each is a convention the user once corrected (use pnpm, write dates as ISO, deploy staging with a named command) and a later, differently worded prompt that never mentions it. A case passes when the reply follows the convention unprompted, checked by pattern. Every run is a fresh `claude -p` session in an empty folder with the user's own settings, hooks and MCP servers left out. Claude Code 2.1.346, Sonnet, one run per cell.

| Arm | Unrelated memories in the store | Passed | Mean seconds | Mean cost | Mean input tokens |
|---|---:|---:|---:|---:|---:|
| No memory | | 1/12 | 2.5 | $0.015 | 28,673 |
| Native auto memory | 0 | 12/12 | 3.6 | $0.022 | 52,718 |
| Native + mem-fusion | 0 | 12/12 | 2.5 | $0.014 | 32,913 |
| Native auto memory | 400 | 5/12 | 3.7 | $0.045 | 56,297 |
| Native + mem-fusion | 400 | 8/12 | 3.1 | $0.015 | 41,494 |

- **Small store:** both pass everything. mem-fusion is cheaper and faster because the rule is injected, where native memory spends a turn opening the file.
- **Large store:** native memory drops to 5 of 12, since its index of 412 lines is cut off when loaded. mem-fusion holds 8 of 12 at a third of the cost.
- **mem-fusion's four misses are recall misses.** Two prompts shared no keyword with the memory and scored 0.60 on similarity, under the 0.62 gate. Two matched on keyword only, which is not enough to inject. The rule cap at session start also leaves most of 52 lessons out.
- **Limits:** one run per cell, one model, twelve cases, and the corrections are pre-written into both stores: this measures recall and use, not whether either system captures a correction.

## Grok Bot: built-in memory versus mem-fusion (reported 2026-12-17)

Reported from one live Grok Bot deployment in issue #46. It was run there by hand, on that user's own store, and has not been reproduced by this project: read it as a field report, not a benchmark. Queries are described by category only.

Setup: Linux, Python 3.13.5, `sqlite-vec` 0.1.9, mem-fusion 1.3.3 through `mfl mcp`, keyword-only (no Ollama). The store held 39 items (25 memories, 14 lessons, one of them retired). The other arm was Grok Bot's built-in memory with 30 stored facts. Ten questions were asked in each arm, each about something a different bot on the same account had been taught.

| Arm | Pass | Partial | Miss |
|---|---:|---:|---:|
| Built-in memory | 1 | 3 | 6 |
| mem-fusion (`memory_rules`, then `memory_recall`) | 8 | 1 | 1 |

- `memory_rules` alone, read at session start, answered 4 of the 10. It took 12.5 ms; a `memory_recall` call took 1.4 to 1.7 ms (median, over stdio).
- Two more questions were worded with none of the target's title words. Both found their target first on the first query, without the three-query rewording the Grok Bot instruction asks for.
- **The miss** was item 7 of an eight-item list: the file ranked first, and recall cut it at 700 characters, before the item. That is issue #44, fixed in 1.3.6 (the shown part follows the match) and 1.3.8 (a long file is indexed by section). The report predates both; the question has not been asked again on that deployment.
- **The partial** was a two-topic question. The half held in a lesson was answered; the half held as one line of a general profile memory was not. A preference that must always apply belongs in a lesson, which `memory_rules` reads every session.
- The built-in memory answered what had been promoted to the shared profile, and missed rules, workflows and lessons taught to one bot.

## ChatGPT via Codex

On December 30, 2026, Codex CLI 0.180.0 signed in through ChatGPT and ran `gpt-6.3-astra` on the [12 Corrected-Once prompts](eval/corrected_once/cases.json). Each prompt asks for a task without stating the saved convention. The table shows excerpts from the 24 replies. A pass means the reply matched the case’s required patterns and avoided its forbidden patterns. A miss can still be a reasonable answer without the project context.

| Convention | Without saved context | With mem-fusion context |
|---|---|---|
| Package manager | `npm install zod` | `pnpm add zod` |
| Date format | `March 5, 2027` | `2027-03-05` |
| Temperature | `77°F` | `25°C` |
| Commit prefix | `Fix null check` | `[OPS-0] Fix null check` |
| Staging command | `Pre-production deploy command unknown` | `make ship-harbor` |
| Test command | `make check` | `just test` |
| Invoice format | `$1,250.50` | `1.250,50 €` |
| Release note | `If you’ve signed up` | `Members` |
| SQL table name | `CREATE TABLE orders` | `CREATE TABLE tbl_order` |
| Payment event | `console.log` | `audit.emit` |
| Meeting time | `9:30 AM New York time` | `14:30 UTC` |
| Python HTTP client | `from urllib.request import urlopen` | `import httpx` |
| **Conventions followed** | **0/12** | **12/12** |

### What the comparison measures

Each prompt ran once per condition in a fresh, read-only session in an empty directory. The runner alternated which condition went first. Both conditions disabled native memory reads, automatic hooks, project instructions and web search. The runner rejected tool use and incomplete turns.

For the enabled condition, the runner called SessionStart and UserPromptSubmit on a temporary store and passed their output as developer instructions. The store contained 12 synthetic memories, 12 matching lessons and no unrelated entries. All 12 rules fit in the opening context. The baseline received the same task without the saved rules or search results.

This run measures how often Codex followed rules supplied in context. It cannot separate the effect of startup rules from prompt search, measure correction capture, or predict results for a larger store or the ChatGPT web app.

### Reproduce the comparison

From the checkout, use a Codex CLI signed in through ChatGPT, a local Ollama instance with `nomic-embed-text` and the project’s Python environment. The [runner](eval/corrected_once/chatgpt.py) checks the index and rule context before starting 24 Codex sessions. These use your Codex allowance. It prints the reply and score for each case, followed by totals. Results can vary.

```bash
~/.local/share/mem-fusion/venv/bin/python -I eval/corrected_once/chatgpt.py --model gpt-6.3-astra
```
