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
