# mem-fusion roadmap

What has shipped and what is planned. Every merge to `main` is a release with its own number, so nothing waits on `main` without one. This file is corrected at every release: the release gets a row with its date, its item leaves the plan, and anything the build showed to be wrong is fixed here. `CHANGELOG.md` has the detail of each release and the steps to upgrade to it.

Last updated: 2026-12-30, at release 1.3.15.

## Releases

| Version | Released | What it was |
|---|---|---|
| 1.3.15 | 2026-12-30 | ChatGPT support through local Codex hooks, correction tracking by write destination and a paired benchmark on 12 synthetic prompts (#54) |
| 1.3.14 | 2026-12-30 | Self-reflection lists lines its last install erased and keeps naming a fault it may not fix; design note for Claude Code's cloud memory (`docs/design/cloud-memory.md`). Nothing built from the design |
| 1.3.13 | 2026-12-26 | Self-reflection's digest counts lessons that the audit and the index never read (wrong section of the ledger, or a reused id) |
| 1.3.12 | 2026-12-26 | Grok Bot: optional steps that keep Ollama running across restarts of a computer with no systemd (`INSTALL.md` G5a). Documentation only |
| 1.3.11 | 2026-12-24 | Section indexing follow-ups: a long file cannot crowd a search, section keys cannot collide with file names, two gated metrics on long memories |
| 1.3.10 | 2026-12-24 | README states support for Claude Code, Claude Desktop and Grok Bot, with what each gets. Documentation only |
| 1.3.9 | 2026-12-24 | Field report in `TEST-RESULTS.md`: Grok Bot's built-in memory against mem-fusion on one deployment (#46). Documentation only |
| 1.3.8 | 2026-12-24 | A long memory file is indexed by section: recall returns the section that matched, one section of a file per recall; an edit embeds only what changed |
| 1.3.7 | 2026-12-24 | Every version is a tag and a GitHub release: `scripts/gh_release.sh`, and releases published for 1.0.0 to 1.3.6 |
| 1.3.6 | 2026-12-17 | Recall shows the part of a long memory or lesson that matched the query, behind its first line |
| 1.3.5 | 2026-12-17 | Design note: groups and index growth (`docs/design/replicated-memory.md` §15). Nothing built |
| 1.3.4 | 2026-12-17 | Grok Bot: a lesson guard can be mirrored as an Auto-review `ask_first` rule (`INSTALL.md` G4a); documentation only. Every merge to `main` is now a release |
| 1.3.3 | 2026-12-16 | Lesson guards: a lesson's `guard` line holds a matching tool call once, with the rule as the reason. The first piece of "enforce at the point of use" |
| 1.3.2 | 2026-12-16 | Self-reflection starts itself when enough was learned (a count of new or changed memories and lessons), at most once a day, with no scheduled job; `mfl reflect` |
| 1.3.1 | 2026-12-16 | Every skill folded into the one `mem-fusion` skill; the changelog became the upgrade procedure |
| 1.3.0 | 2026-12-15 | `mfl mcp` for assistants without hooks: install steps for Grok Bot and a package for Claude Desktop |
| 1.2.0 | 2026-12-13 | Quality suite with gated metrics, recall and correction-detector fixes, the Corrected-Once benchmark |
| 1.1.0 | 2026-12-13 | Concurrent sessions: workstreams, step leases, fencing tokens, a guard on files another session holds |
| 1.0.3 | 2026-12-12 | Correction false alarms from non-user text fixed; rules survive compaction |
| 1.0.2 | 2026-12-08 | The skill and an empty ledger ship in the repository |
| 1.0.1 | 2026-12-07 | Sized and measured for tens of thousands of memories |
| 1.0.0 | 2026-12-07 | Rewrite on sqlite-vec with markdown files as the source; replaced the 0.x stack |

**Version numbers only go forward.** A release takes the next number after the last one shipped, whatever this roadmap called the work beforehand, and a shipped number is never renamed or reused. The numbers under "Planned" are the intended order, not reservations.

## Planned, in order

| Planned as | Work | State |
|---|---|---|
| 1.4 | Enforce at the point of use, the rest: recurrence detection, subagent coverage, plugin packaging (§6) | Lesson guards shipped early as 1.3.3; the rest is not started |
| alongside 1.4 | Prove it: an outcome dashboard and published Corrected-Once results (§6) | Benchmark shipped in 1.2.0; the rest is not started |
| 1.5 | Trust the store: freshness, validate before use, contradiction flags, privacy scan for memories (§6) | Not started |
| takes a number when built | Replication between agents that each run mem-fusion ([design](docs/design/replicated-memory.md)) | Designed 2026-12-16, not built; open questions in the design's §14 |
| takes a number when built | Claude Code with memory kept on the Claude account: a local mirror, a private folder, a notice at the switch ([design](docs/design/cloud-memory.md)) | Designed 2026-12-30, not built; open questions in the design's §9 |
| takes a number when built | Assistants that cannot run code, as guests ([memory-replica.md](docs/design/memory-replica.md) §8) | Designed, not built |
| not scheduled | A messaging layer between sessions; a benchmark against other memory tools | Ideas only |

## How this file is kept

At every release, in the same commit as the changelog section and the version: add the row to "Releases" with the date, move what shipped out of "Planned", correct any description the build proved wrong, and set "Last updated". Every merge to `main` is a release, however small, so that commit follows each merge at once. The release is then tagged and published with `scripts/gh_release.sh <version>`. A test checks that every version in `CHANGELOG.md` has a row here with the same date.

---

# Research and reasoning

Written 2026-12-10 from three research passes on the same day: user-reported pain (GitHub issues and Hacker News), the landscape of memory tools, and what Anthropic has shipped. Sources are at the end. Items marked *(inference)* are judgement, not a source's claim. The plan in §6 is kept current with the tables above; §1 to §5 are as researched on that date.

## 1. Thesis

Anthropic will absorb much of what memory tools do today. It has shipped auto memory, memory files with timestamps, compaction hooks and, for Managed Agents, versioned memory stores and "dreaming" consolidation. A memory tool that competes on storage or recall alone is a feature waiting to be shipped natively.

mem-fusion should spend its effort where three things meet:

1. **The pain is high.** Users report it often and loudly.
2. **Anthropic is unlikely to solve it soon.** This is either because it conflicts with their stated design ("files and agentic search, keep injected context small") or because it is personal, deterministic or cross-vendor.
3. **mem-fusion's design already fits it.** Plain files as the record, a local disposable index, hooks, and a ledger of corrections.

It should also absorb Anthropic's features gracefully rather than fight them. Because mem-fusion's record is Claude Code's own memory files, anything Anthropic ships natively works on the same data. When a native feature covers a mem-fusion capability, mem-fusion retires that capability and keeps the rest.

**The one-line position:** *mem-fusion makes a correction stick: caught when given, enforced where it matters, and measured to show it worked.* Recall, staleness and auditing serve that goal.

## 2. What users are reporting

Reddit could not be read: reddit.com refuses automated fetches. The evidence below comes from GitHub issues on `anthropics/claude-code`, read in full with reaction counts, and from Hacker News threads. Issue counts are title-search hits since 2025-12-01 and are rough.

| # | Pain | Evidence | Intensity |
|---|---|---|---|
| 1 | **Rules are loaded but not followed.** CLAUDE.md and memory are in context and ignored | ~200 titles match "CLAUDE.md … ignore"; [#33603](https://github.com/anthropics/claude-code/issues/33603) "measurably worse with each iteration"; [#80579](https://github.com/anthropics/claude-code/issues/80579) lists 4 closed predecessors | Highest volume; still being filed in Dec 2026 |
| 2 | **Compaction loses working context, and rules stop working after it** | [#17428](https://github.com/anthropics/claude-code/issues/17428) (117 reactions); [#27242](https://github.com/anthropics/claude-code/issues/27242) (93); [#19471](https://github.com/anthropics/claude-code/issues/19471); [#95745](https://github.com/anthropics/claude-code/issues/95745): the rule was injected twice after compaction and still not followed | Highest reactions |
| 3 | **Corrections don't stick, even ones Claude wrote down itself** | [#36296](https://github.com/anthropics/claude-code/issues/36296): the same lesson written 6 times, mistake repeated; [#89558](https://github.com/anthropics/claude-code/issues/89558): 4 recurrences in 48 h "under rules the model wrote" | Fewer issues, the most detailed and the angriest. No workaround users say works |
| 4 | **Memory doesn't follow you** across machines or between Claude.ai and Claude Code | [#14228](https://github.com/anthropics/claude-code/issues/14228) (78): "The Claude Code Claude is a stranger"; [#25739](https://github.com/anthropics/claude-code/issues/25739) (54) | ~220 reactions over 5 issues |
| 5 | **Stale, colliding or truncated memory** | [#23769](https://github.com/anthropics/claude-code/issues/23769): one bad write anchors every later session; [#85075](https://github.com/anthropics/claude-code/issues/85075); [#85677](https://github.com/anthropics/claude-code/issues/85677) "the wrong one wins"; [#57574](https://github.com/anthropics/claude-code/issues/57574): rules past the index cap are silently dropped | Many issues, each low-reaction; from long-running projects |
| 6 | **Subagents have no project context** | [#29423](https://github.com/anthropics/claude-code/issues/29423), [#40459](https://github.com/anthropics/claude-code/issues/40459) (closed as not planned), [#12790](https://github.com/anthropics/claude-code/issues/12790) | Contested: some users want subagents to have "fresh eyes" |
| 7 | **Memory costs tokens** | [#24147](https://github.com/anthropics/claude-code/issues/24147): cache reads grow with CLAUDE.md | Moderate |
| 8 | **Users can't see or audit what it remembers** | [#23544](https://github.com/anthropics/claude-code/issues/23544): "Shadow state… not git-tracked"; [#44820](https://github.com/anthropics/claude-code/issues/44820) asks for memory-write hooks | Moderate |

What users say works: **enforcement over prose** (hooks rather than instructions), short instruction files, a plan or handoff file kept outside the context, and re-injecting rules after compaction.

## 3. The landscape

| Tool | Stars (2026-12-10) | Lane | Relevance to mem-fusion |
|---|---:|---|---|
| claude-mem | 122.5k | Records what happened: an observer model compresses tool activity, with progressive-disclosure search | Dominant. Records events, not *what was wrong*; no correction semantics |
| mem0 / OpenMemory | 70.3k | Cloud extraction plus vector store; the Claude Code plugin needs an API key | ADD-only, so contradictions are left to ranking |
| MemPalace | 60.9k | Verbatim store plus a knowledge graph with validity windows | Benchmark-led |
| Cognee | 33.9k | Graph plus vector; `improve` distils lessons from corrections | **Closest loop to ours**; no decay |
| Graphiti / Zep | 33.5k | Temporal knowledge graph, facts invalidated rather than deleted | Best contradiction handling; heavy infrastructure |
| agentmemory | 30.9k | Local hybrid retrieval, decay, contradiction checks, version chains | Most feature overlap on freshness |
| basic-memory | 4.9k | Markdown plus a SQLite hybrid index; recall by tool call | **Closest architecture**; no automatic injection, no ledger |
| claude-reflect | 2.0k | Regex correction detection, human review, writes to CLAUDE.md | Closest on capture; no enforcement or measurement |
| lesson-reflex | 0 | An LLM judge finds corrections; lessons **fire at PreToolUse** on matching command text | The only tool enforcing at the point of action |
| GitHub Copilot Memory | n/a | Memories cite code locations and are **checked against the branch before use**; 90-day expiry; self-voting | Best staleness design; proprietary |
| Cursor | n/a | **Removed** auto memories in 2.1 (Nov 2025) in favour of rules | Auto-generated memory underdelivered *(inference)* |

**Gaps nobody fills well:**
1. Checking that a lesson was **obeyed** the next time the situation came up.
2. Memory at **tool-call time**: only lesson-reflex does it.
3. Re-injecting **recalled** memories after compaction.
4. **Lesson propagation into subagents.**
5. Scanning memories for personal data before they're stored.
6. **Evals of task outcomes** instead of chat Q&A. LoCoMo and LongMemEval measure chat question-answering. MERIT (2026) found agents act on a correctly retrieved fact only 55% of the time, and none of the benchmarks measures "stopped repeating a corrected mistake".
7. Divergent retrieval (`/mem-fusion creative`): no other tool does it.

**Where mem-fusion is already different:**
- It augments the native memory files instead of keeping a parallel store.
- It keeps a structured correction ledger with a queue for corrections that were never recorded.
- Per-prompt injection is gated and capped, and its false-positive rate on off-topic prompts is published.
- A self-reflection loop gives each fix a success criterion.
- It is fully local, with no telemetry.

**Where it is behind:**
- no PreToolUse hook;
- no compaction handling;
- no subagent coverage;
- a regex detector tuned on 40 of the author's own messages;
- a 20-prompt eval;
- Ollama is required;
- about zero adoption.

## 4. Absorption risk

*(inference, from Anthropic's shipped features and stated design)*

| Capability | Likely to ship natively in 6–12 months? | Stance |
|---|---|---|
| Consolidation, dedupe and stale-entry cleanup ("dreaming" for Claude Code) | High: already in Managed Agents | Don't build a rival. Keep the audit as an independent check; adopt native consolidation when it ships |
| One memory across Claude.ai, Cowork and Claude Code | Medium-high: Code is separate "for now" | Don't build. Cross-*vendor* sharing (replicas) stays ours |
| Version history and auditing of memory | Medium | Rely on git over the memory directory; don't build versioning |
| Search over past transcripts | Medium | `mfl backfill` stays a capture tool, not a search product |
| Semantic recall injected on every prompt | Low: conflicts with "files plus agentic search, small context" | **Core.** Keep it lean |
| Deterministic correction capture and enforcement | Low: native saving is left to the model's discretion | **Core.** The main investment |
| Measuring whether memory changed behaviour | Low | **Core.** Also the best community contribution |
| Domain and personal memory: ledgers, as-of facts, privacy rules | Low | **Core**, through skills |
| Cross-vendor memory (Grok, Gemini) | Very low | Planned (replicas), but later |

**Platform risk.** Hooks are the extension point everything depends on. Recent changes cut both ways:
- `--bare` skips hooks;
- managed settings can allow managed hooks only;
- Code Mode stopped running UserPromptSubmit on script output;
- PostCompact and SubagentStart were added.

Mitigation: keep every hook optional and fail-open (as now), and keep the files usable with no hooks at all.

## 5. Problems worth solving, ranked

Score = pain (§2) × chance Anthropic won't solve it (§4) × fit with mem-fusion. Each is rated 1–3.

| Rank | Problem | Pain | Not absorbed | Fit | Score |
|---|---|---:|---:|---:|---:|
| 1 | A correction is caught but not obeyed later | 3 | 3 | 3 | 27 |
| 2 | Rules and recalled lessons drop out after compaction | 3 | 2 | 3 | 18 |
| 3 | No proof that memory changed behaviour | 2 | 3 | 3 | 18 |
| 4 | Stale or contradictory memories are trusted | 2 | 2 | 3 | 12 |
| 5 | Subagents miss the lessons that apply to their task | 2 | 2 | 3 | 12 |
| 6 | Hard to install and adopt (Ollama, manual hooks) | 2 | 3 | 2 | 12 |
| 7 | Memory doesn't reach other assistants | 2 | 3 | 2 | 12 |
| 8 | Personal data ends up in memory | 1 | 3 | 3 | 9 |
| 9 | Divergent retrieval for creative work | 1 | 3 | 2 | 6 |

## 6. The plan in detail

**North-star metric: the repeat-correction rate.** It is the share of the user's corrections that cover a situation already in the ledger. A target is set once a baseline is measured. Guardrails:
- prompt-hook p95 latency of 250 ms or less;
- off-topic injections of 1 or fewer per 20 prompts;
- false correction flags of 5% or less.

### 1.0.3: fix what the research exposed (shipped 2026-12-12)

- **Done (2026-12-12): Stop flagging non-user text as corrections.** The prompt hook runs on any text that comes in as a user turn, including subagent hand-backs (`<agent-message …>`) and system notifications. In the author's own use on 2026-12-10, 3 of 4 pending corrections were subagent reports. Skip prompts that begin with harness frames.
  *Measure:* the false-flag rate on a labelled set that includes agent messages.
- **Done (2026-12-12): Survive compaction.** SessionStart `compact` or `clear` now clears `seen` and re-sends the live rules; matching items come back on the next prompt. PostCompact re-injection of the last turn's items is still open. The prompt hook skips every item already shown in the session (`seen`), so after `/compact` a recalled lesson is never re-sent.
  - On a SessionStart `compact` event, clear `seen`.
  - Re-inject the live rules and the last turn's recalled items.
  - Use a PostCompact hook as well where it is available.

  *Measure:* the share of recalled lessons still in context after a forced compaction (test with a synthetic transcript).
- **Housekeeping:** close issue #3 (it refers to `install.sh`, which 1.0 removed).

### One memory everywhere, many sessions at once (1.1.0 shipped 2026-12-13, 1.3.0 shipped 2026-12-15)

One user works anywhere, in as many sessions as they like, and memory follows without collisions. Design: [memory-replica.md](docs/design/memory-replica.md). It is built in four steps, and each one is useful alone: concurrent sessions (shipped as 1.1.0), `mfl mcp` for assistants without hooks (shipped as 1.3.0: run on Grok Bot, packaged for Claude Desktop and not yet observed there), then replication between agents and guest assistants, which take a number when they are built.

1. **Concurrent sessions:** leases on workstream steps, fencing tokens, a PreToolUse deny on resources another session holds, and compare-and-swap memory writes. This comes first because every later step adds writers.
2. **Assistants without hooks (Desktop chat, Cowork, Grok Bot):** `mfl mcp` gives them the store and recall through four tools; the work board is not offered yet. Shipped as 1.3.0, with a Desktop Extension package and install steps for Grok Bot, where the bot's own store is separate from the home one. It addresses §2 #4, and is dropped piece by piece as Anthropic ships the equivalent.
3. **Replication between agents that each run mem-fusion** (a Grok Bot computer, another laptop): an append-only log of small text files in a shared folder, carried by the agent's own connector (no drive app or extra credential on the machine; code-run carriers are optional), file names that show what is new, a publish filter that shares nothing by default, and foreign lessons that stay leads until the user adopts them. Proposed 2026-12-16, not built: [replicated-memory.md](docs/design/replicated-memory.md). It replaces the earlier plan to sync the memory directory between machines.
4. **Assistants that cannot run code:** guests push into quarantine, the user accepts or rejects, and guests read back a digest (memory-replica.md §8).

Sharing memory between different people is a separate design that builds on this one.

### 1.4: enforce at the point of use (guards shipped as 1.3.3, 2026-12-16; the rest planned)

The top problem is a rule that was in context and still not followed. The fix that users and lesson-reflex point to is to fire the rule at the moment of action.

- **Shipped as 1.3.3 (2026-12-16): PreToolUse lesson guard.** A lesson gains an optional `guard:` line, a tool and a pattern on the tool input. On a match the hook holds that one call and gives the rule as the reason; the same call sent again goes through, once per lesson per session.
  - *Corrected from the first plan,* which injected the rule as `additionalContext` and allowed the call: Claude Code delivers that context with the tool result, after the action has run, so the rule would arrive too late.
  - Cut, and not planned unless guards prove too weak: a per-lesson `block` or `ask` mode, and a vector-similarity fallback when the pattern does not match.
  - Tried in a live headless session: held once, rule applied, retry allowed.
  - Measured: 200 guards add about 7 ms to a tool call when nothing matches (ceiling 30 ms).
- **Recurrence detection.** When a correction arrives and its nearest lesson scores above a threshold, the Stop hook raises that lesson's `seen` count itself. A recurring promoted lesson is flagged as "home failed", as the skill already describes. This produces the north-star metric automatically.
- **SubagentStart coverage.** Inject the live rules and the lessons matching the subagent's task prompt, with a setting to turn it off for subagents that should start fresh.
- **Packaging as a Claude Code plugin.** Hooks, skills and `mfl` as one install, with Ollama optional: keyword-only recall works without it and vectors are added when it appears. Adoption is about zero today; install friction is the cheapest thing to fix *(inference)*.

### Prove it (benchmark shipped in 1.2.0, 2026-12-13; the rest runs alongside 1.4)

Every memory tool publishes chat Q&A scores. None publishes whether the agent stopped repeating a corrected mistake.

- **The Corrected-Once benchmark.** An open set of cases, each a pair:
  - a session where the user corrects the agent;
  - a later, differently worded session where the same situation comes up.

  The case passes if the agent does the right thing unprompted. It is scored with no memory, native auto memory, and mem-fusion. Scenarios are synthetic and public, no private transcripts, runnable by anyone with `claude -p`.
- **A local outcome dashboard.** A self-reflection run already scores its metrics (since 1.3.2 it starts when enough was learned, not daily). Add:
  - the repeat-correction rate;
  - lessons obeyed versus violated after recall, judged from the next turns;
  - stale-memory quotes.

  The output is one Markdown table per week.
- **Publish the results**, including losses. If native auto memory matches mem-fusion on Corrected-Once, say so and narrow scope.

### 1.5: trust the store (planned)

- **Freshness that knows the subject.**
  - A `ttl_days` field or a `decay: fast` class for fast-changing facts. Recall labels them "stale, recheck", and the audit lists them.
  - Separate the source's date from the write date.
- **Validate before use**, adapted from Copilot: a memory that names a file, path or command is checked to exist before it is injected. If the check fails, it is injected with "unverified".
- **Contradiction at write time.** When Stop indexes a new memory very similar to an existing one, flag the pair for a `superseded_by` decision instead of keeping both silently.
- **Privacy scan for memories**, not only the repo. The audit's privacy heuristics run on changed memory files at Stop and warn in the status line. `metadata.public: true` opts a memory out.
- If Anthropic ships consolidation for Claude Code, use it here and drop overlapping work.

### Experimental track

`/mem-fusion creative` and the [creative-memory proposals](docs/design/creative-memory.md) stay behind an experimental flag. Run the novelty meter (proposal 1) before building anything else from that design, and expand only if the meter shows ideas that are both new and kept.

## 7. Non-goals

- Recording everything that happens (claude-mem's lane), or a full transcript search product.
- A hosted service, sync server, accounts or telemetry.
- Knowledge graphs or LLM extraction on every write: too heavy for a local hook budget, and Graphiti does it well.
- Chasing LoCoMo or LongMemEval scores.
- Replacing Claude Code's memory format. mem-fusion reads and writes the native files.

## 8. When Anthropic ships something

| If Anthropic ships… | mem-fusion does… |
|---|---|
| Consolidation or dreaming for Claude Code memory | Drops any overlapping cleanup; keeps the audit as an independent check |
| Native semantic recall on every prompt | Benchmarks it on Corrected-Once; if it ties, makes mem-fusion's recall off by default and keeps the ledger, guards and metrics |
| Native correction capture with enforcement | Retires the detector, keeps the PreToolUse guards and the benchmark, and moves the ledger format into native memory types |
| Changes that remove hook access | Files and skills keep working without hooks; document the loss |

## 9. Open questions

1. Should PreToolUse guards be allowed to block (`ask`), or only remind? Blocking is stronger and riskier.
2. Should the correction detector move from regex to a small local model? An LLM judge catches more but adds latency to every prompt.
3. Should the Corrected-Once benchmark live in this repo or its own, so other tools can submit results?
4. Is plugin packaging worth the churn in plugin rules, such as claude.ai refusing plugins with a `bin/` folder? Or should mem-fusion stay a clone-and-install tool?

## Sources

- User pain: GitHub issues cited inline; Hacker News: [46427762](https://news.ycombinator.com/item?id=46427762), [46427820](https://news.ycombinator.com/item?id=46427820), [47096244](https://news.ycombinator.com/item?id=47096244), [48626314](https://news.ycombinator.com/item?id=48626314), [46907183](https://news.ycombinator.com/item?id=46907183).
- Anthropic:
  - Claude Code [memory docs](https://code.claude.com/docs/en/memory), [hooks](https://code.claude.com/docs/en/hooks), [CHANGELOG](https://github.com/anthropics/claude-code/blob/main/CHANGELOG.md);
  - Managed Agents [memory](https://platform.claude.com/docs/en/managed-agents/memory) and [dreams](https://platform.claude.com/docs/en/managed-agents/dreams);
  - [Effective context engineering](https://www.anthropic.com/engineering/effective-context-engineering-for-ai-agents), [Components of agent memory](https://www.anthropic.com/research/components-of-agent-memory);
  - [memory across chat and Cowork](https://claude.com/changelog/memory-across-chat-and-cowork).
- Landscape:
  - [claude-mem](https://github.com/thedotmack/claude-mem), [mem0](https://github.com/mem0ai/mem0), [MemPalace](https://github.com/MemPalace/mempalace), [Cognee](https://github.com/topoteretes/cognee), [Graphiti](https://github.com/getzep/graphiti), [agentmemory](https://github.com/rohitg00/agentmemory), [basic-memory](https://github.com/basicmachines-co/basic-memory), [claude-reflect](https://github.com/BayramAnnakov/claude-reflect), [lesson-reflex](https://github.com/qizwiz/lesson-reflex), [Letta](https://github.com/letta-ai/letta);
  - [Copilot Memory](https://docs.github.com/en/copilot/concepts/agents/copilot-memory), [Cursor memories removed](https://forum.cursor.com/t/are-my-memories-gone/144057), [ChatGPT memory dreaming](https://openai.com/index/chatgpt-memory-dreaming).
- Benchmarks: [LoCoMo](https://github.com/snap-research/locomo), [LongMemEval](https://github.com/xiaowu0162/LongMemEval), [MERIT](https://arxiv.org/abs/2609.05441), [MemoryArena](https://arxiv.org/pdf/2607.21962).
