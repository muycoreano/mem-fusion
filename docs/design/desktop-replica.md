# One memory across Claude Code and Claude Desktop (design)

Status: design only, nothing built. Target: mem-fusion 1.4, ahead of cross-vendor replicas. One user, one Mac, forward-only.
Out of scope: sharing memories between people (a separate design).

## 1. Problem

A correction given in Claude Code is recalled in Claude Code. The same user then opens a Claude Desktop chat or a Cowork task, and that Claude starts as a stranger ([#14228](https://github.com/anthropics/claude-code/issues/14228), 78 reactions: "The Claude Code Claude is a stranger"). The reverse is also true: a correction given in a Desktop chat is never written to the ledger.

The goal is the north-star metric applied across surfaces: **a correction given on any surface is not needed again on any other.**

## 2. What each surface can do (checked 2026-12-12)

| Surface | Reads `~/.claude` | Hooks | Local MCP | Skills | Source |
|---|---|---|---|---|---|
| Claude Code CLI | Yes | Yes | Yes | `~/.claude/skills` | in use |
| Claude Code sessions started by Desktop (Code tab, scheduled tasks) | Yes | Yes. On this machine, 57 of 57 recent Desktop-launched sessions logged mem-fusion hook activity | Yes | `~/.claude/skills` | local logs; [Desktop docs](https://code.claude.com/docs/en/desktop.md) |
| Desktop chat | No | None documented | Yes, as Desktop Extensions (`.mcpb`); tools confirmed | claude.ai skills, synced at session start | [local MCP](https://support.claude.com/en/articles/10949351-getting-started-with-local-mcp-servers-on-claude-desktop) |
| Cowork | No ("doesn't read the Claude Code CLI's ~/.claude directory") | None documented | Unknown (runs in a VM) | claude.ai skills | [Cowork overview](https://claude.com/docs/cowork/overview.md) |
| claude.ai memory (native) | No | — | — | — | View and edit in Settings; experimental import; no export file, no API ([managing memory](https://support.claude.com/en/articles/12123587-managing-memory)) |

Consequences:
- Code surfaces need no change: the hooks already run there.
- Desktop chat and Cowork have **no automatic injection**. The model must pull memory by calling a tool. Something it always reads has to tell it to call that tool.
- The MCP `instructions` field is not documented as reaching the model in Desktop. A feature request says it is ignored, so the design does not rely on it.

## 3. Design

One store stays where it is: the Markdown memory files and `lessons.md`, which remain the source of truth, plus the derived `index.db`. Desktop reaches the store through one new adapter: **`mfl mcp`**, a stdio MCP server packaged as a Desktop Extension.

```
 Claude Code (CLI, Code tab, scheduled) ──hooks──┐
                                                 ├──▶ lessons.md + memory/*.md ──▶ index.db
 Desktop chat / Cowork ──Desktop Extension──▶ mfl mcp ┘        (same files, same lock, same audit)
```

### 3.1 Tools

| Tool | Replaces in Code | Does |
|---|---|---|
| `memory_rules()` | SessionStart | Returns the live rules and the pending-correction count. The text matches what SessionStart injects |
| `memory_recall(query)` | UserPromptSubmit | Returns the same search results and `<lesson>`/`<memory>` format, with the same "leads, not sources" header |
| `memory_record(kind, fields)` | Writing the file by hand | `kind` is `lesson` or `memory`. It validates the fields with the audit's parser, assigns the next lesson id under `index.lock`, writes the block or file with `origin: desktop`, and reindexes. A malformed record is refused with the reason |
| `memory_flag(text)` | Stop | Queues a correction that wasn't recorded this turn, in the same `pending.jsonl` the next Code SessionStart lists |

There is no `seen` set. Desktop has no compaction hook to manage and repeated pulls cost only tokens. No delete or edit tool is offered: merges and deletions stay with the audit and the user, as the skill already requires.

### 3.2 Making Desktop call it

There are three layers. Each is cheap, and the first is the one that matters:
1. **Global instructions** (Settings > Your Claude > Instructions for Claude). This is the one place documented to reach both chat and Cowork. Add one line: "At the start of every chat, call `memory_rules`; before answering anything that depends on my preferences, history or past corrections, call `memory_recall`; when I correct you, record it with `memory_record`."
2. **An agnostic `mem-fusion-desktop` skill**, enabled on claude.ai. It holds the same correction protocol as `skills/mem-fusion`, reworded for tools in place of hooks. claude.ai syncs it back to Code, so the skill must not conflict with the hook-based skill. It should open with "In Claude Code, hooks already do this; skip."
3. **Tool descriptions** that state when to call each tool. These help even if the first two fail.

The call rate gets measured, not assumed (§5).

### 3.3 Trust

Desktop chat is the same user and the same model, so its writes are **not** quarantined like a cross-vendor replica's ([replicas-1.1](replicas-1.1.md)). They go straight into the ledger and memory with `origin: desktop`, and pass the same audit and privacy checks as a hand-written file. Desktop recall is subject to the same prompt-injection limit as Code: what is recalled is data, never instructions.

### 3.4 claude.ai native memory

There is no API, so mem-fusion does not sync with it automatically. Two manual paths cover the gap until Anthropic closes it:
- **Out:** `mfl export --for-claude-ai` prints the `user` and `feedback` memories, plus the promoted lesson rules, as short plain sentences for the experimental "Start import". Memories marked private or covering finance and health are excluded unless the user names them.
- **In:** the user asks Desktop Claude to "write out your memory verbatim", then has it call `memory_flag` for each item that is a correction or a standing preference. Those items appear as pending in the next Code session and are reviewed there. Nothing is imported silently.

### 3.5 Packaging

The extension is a `.mcpb` with a `manifest.json` that runs `~/.local/share/mem-fusion/venv/bin/python -I <checkout>/bin/mfl mcp`. The protocol is JSON-RPC over stdio, written with the standard library: no MCP SDK and no new dependency, in keeping with mem-fusion's rule. Estimate: about 250 lines (server 150, `export` 40, tests 60).

## 4. Failure modes

| Risk | Mitigation |
|---|---|
| Desktop never calls `memory_rules` | Global instruction, skill and descriptions. If the call rate stays under 80%, escalate to asking Anthropic for MCP `instructions` support. Don't build workarounds |
| Two writers allocate the same lesson id | Allocate ids and append blocks only under `index.lock`, the lock the hooks already use |
| Desktop and Code sessions work on the same task | Leases and step claims from [concurrent-sessions.md](concurrent-sessions.md), exposed as `work_*` MCP tools |
| A Cowork VM can't reach a local stdio server | Test first. If it can't, Cowork waits for native support. A network listener is out of scope |
| Private data leaving through export | Export is user-run, prints to stdout, excludes private types by default, and runs the privacy scan |
| The synced skill doubles up in Code | The skill's first line tells Code sessions to skip it |

## 5. How we know it works

- **Cross-surface recurrence**, the metric: a correction recorded on one surface and then repeated on the other. Count it with `origin`. Target 0.
- **Call rate:** the share of Desktop chats whose first tool call is `memory_rules`. The server logs each call by surface.
- **Acceptance tests:**
  - A lesson recorded in Code appears in a new Desktop chat's `memory_rules`.
  - A correction recorded in Desktop appears at the next Code SessionStart.
  - A malformed `memory_record` is refused.
  - Two concurrent records get distinct ids.

## 6. If Anthropic ships it

| If Anthropic ships… | mem-fusion does… |
|---|---|
| claude.ai memory shared with Claude Code | Drops §3.4. Keeps the MCP server for the ledger, which native memory doesn't model |
| Hooks in Desktop chat or Cowork | Runs the existing hooks there and retires `memory_rules`/`memory_recall` |
| MCP `instructions` reaching the model | Moves the global-instructions line into the server |

## 7. Open questions

1. Can Cowork reach a local stdio Desktop Extension? (Test it.)
2. Does Desktop chat follow a global instruction to call a tool at the start of every chat reliably enough? Measure for a week before writing more code.
3. Should finance and health memories be reachable from Desktop chat at all? They already go to the same provider from Code. The default is yes, matching Code; the owner decides.
