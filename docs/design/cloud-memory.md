# Claude Code cloud memory: mem-fusion keeps working when the notes move to the account (design)

Status: proposed 2026-12-30. Not built. One user, forward-only, no migrations.
Applies to: Claude Code with its memory kept on the Claude account instead of in the local folder. Claude Desktop and Grok Bot are unchanged.
Related: [replicated-memory.md](replicated-memory.md) (replication between agents that each run mem-fusion), [memory-replica.md](memory-replica.md).

## 1. What cloud memory is

Observed on one machine on 2026-12-29 and 2026-12-30, Claude Code 2.1.358. The public documentation does not describe it yet, so every line here is an observation, and section 10 lists what is still unknown.

| Fact | Detail |
|---|---|
| The switch moves the folder | Turning it on copies the notes of the memory folder to the account and moves the folder into a backup folder under `~/.claude`. Turning it off brings the notes back, including any written in the cloud meanwhile |
| Not every note is copied | The import marks each note `stored` or `kept`. In the one import seen, 66 of 73 were stored and 7 were kept back; the kept ones held money detail. A kept note is in the backup only, so no session can read it while cloud memory is on |
| Sessions reach notes through tools | `mcp__memory__memory_list`, `memory_read` (up to 20 paths a call), `memory_write` (creates only), `memory_str_replace`, `memory_append`, `memory_delete`. Cloud sessions also have `memory_search` |
| Addressing | One flat folder per account and repository: `/repos/<key>/<name>.md`. No sub-folders. A note has a size limit (about 96 KB in the import record) |
| Format | The same one-fact note as today, with a header of `name`, `description`, `type` and a new `scope` (`person`, `repo`, `unknown`). The server adds its own header lines and keeps the index: there is no `MEMORY.md` |
| Writes are checked | Each change passes a version token, and the server checks the whole note. A note holding what looks like a credential is refused, and the tool rules forbid filing several kinds of personal data, financial-account numbers among them |
| Shared | Local sessions and cloud sessions of the same account get the same tools, so a note saved on the laptop is there for a scheduled cloud run |
| Untouched | The lessons ledger, the mem-fusion index and the hooks. They are outside the memory folder |

What this gives the user that the local folder cannot: one memory for every Claude Code session of the account, including cloud sessions that never see the laptop's disk.

## 2. What breaks in mem-fusion today

mem-fusion reads memory from files. With the folder gone:

| Part | Effect |
|---|---|
| Index | The next full index finds no memory files and drops every memory row. Until then recall serves rows whose files no longer exist |
| Recall on a prompt | Lessons only. This is the main loss: the cloud tools give the model an index to browse, not the matching note at the moment of the prompt |
| Stop hook | A correction saved with `memory_write` changes no file, so it is queued as unrecorded |
| Audit and self-reflection | They see an empty store. A reflection run could install its staged copies into the missing folder and recreate it beside the cloud's |
| The skill | It tells the model to write files in the folder, which the session's own instructions now forbid |
| Notes kept back by the import | Lost to every session, silently |
| Cloud sessions | They run no local hooks, so they get the notes but no lesson rules |

When this happened on the machine above, nothing told the user or the sessions for a night.

## 3. Goal

| # | Requirement | Why |
|---|---|---|
| C1 | Recall on every prompt keeps working, with cloud memory on, offline included | It is what mem-fusion is for |
| C2 | The cloud store stays the only copy that is written. mem-fusion never writes to it by itself and never recreates the local folder | Two writers of one store drift; the harness owns the switch |
| C3 | What must not leave the machine has a home that sessions can still read | The import already keeps some notes back |
| C4 | Nothing new to install or sign in to | Only the hooks that are already there |
| C5 | A correction is recorded once, wherever the session ran | The test of the whole system |
| C6 | The switch, in either direction, is noticed in the first reply after it | The night it went unnoticed |

## 4. Shape

```
                      Claude account: cloud memory  /repos/<key>/*.md
                             ▲  memory_write, _str_replace, _append, _delete
                             │  memory_list, memory_read
        session (the model) ─┘
              │ every memory tool call, with its input and its result
              ▼
        PostToolUse hook ──▶ mirror  ~/.local/share/mem-fusion/cloud/<key>/*.md   (read-only copies)
                                │
        private folder ─────────┼──▶ index ──▶ recall on each prompt (as today)
        lessons ledger ─────────┘
```

Only the model can call the memory tools; a hook has no way to reach the account. But a hook sees every tool call. `PostToolUse` with the matcher `mcp__memory__.*` receives what the model sent and what the server answered. So mem-fusion builds a **mirror**: a local, read-only copy of each note the session has read or written, kept current by watching the calls.

| Call seen | What the hook does to the mirror |
|---|---|
| `memory_read` | Stores each returned note with its version token and the time |
| `memory_write` with a "Saved" result | Stores the new note |
| `memory_str_replace`, `memory_append` with a "Saved" result | Applies the same change to the mirrored copy. If the copy is missing or the passage is not found, marks the note `stale` |
| `memory_delete` | Marks the note removed. It leaves the index |
| `memory_list` | Compares paths, sizes and update times with the mirror. Notes that are new or changed elsewhere are marked `stale`, missing ones removed. If any are stale, the hook's reply names them so the model reads them in one call |
| A result that says "may have been saved" or fails | Marks the note `stale`; nothing is guessed |

The mirror is a cache. It can be deleted without loss, and it is never copied back to the cloud.

**Three stores, one index.** The index gains a `store` for each memory row:

| Store | Where | Written by | In recall |
|---|---|---|---|
| `cloud` | The mirror of the account's notes | The model, with the memory tools | `<memory name="…" store="cloud" mirrored="2026-12-30" …>` |
| `private` | `~/.claude/mem-fusion/private-memory/` | The model, as files, as today | `<memory name="…" store="private" …>` |
| `local` | The Claude Code memory folder, when cloud memory is off | As today | As today |

Lessons stay in the local ledger in every mode. They are the user's corrections, they are small, and the hooks need them offline at session start.

## 5. The parts

### 5.1 Notice the switch (C6, C2)

mem-fusion's mode is `local` or `cloud`. It is `cloud` when the memory folder is missing and a memory tool call has been seen, and `local` when the folder exists. `MFL_MEMORY_MODE` forces either.

- Folder missing, mode not yet known: SessionStart says so in its first line ("the memory folder is gone; Claude Code's cloud memory appears to be on; recall is from the index as of <date>"). The index keeps its memory rows instead of dropping them, because a whole folder that vanishes is a move, not 70 deletions.
- In `cloud` mode nothing in mem-fusion writes to the memory folder path. `mfl reflect` stages the mirror and the private folder, installs only the private folder and the ledger, and reports cloud notes it would change as proposals for a session to make.
- Folder back: mode returns to `local`, a full index runs, and SessionStart says that too. The mirror is kept for comparison until the next full index, then removed.

This part is worth shipping whatever is decided about cloud memory, because the switch can happen again.

### 5.2 The mirror (C1, C4)

One new hook entry, `PostToolUse` with `mcp__memory__.*`, running `mfl hook PostToolUse`. It must finish in milliseconds: it writes one file and queues the index update that the Stop hook already runs.

**Filling it.** The mirror starts empty. `/mem-fusion cloud sync` has the model call `memory_list`, then `memory_read` in batches of 20, and the hook does the rest: about 4 calls for 70 notes, once. After that the mirror follows the session's own calls.

**Keeping it current.** Another device or a cloud session can change a note. SessionStart asks for one `memory_list` when the mirror's last list is older than a day (`MFL_CLOUD_LIST_HOURS`, default 24). The hook answers with the stale notes, the model reads them, and the mirror is current. One or two tool calls a day.

**Trusting it.** A recalled cloud note carries its mirror date and is a lead, as every recalled item already is. Before changing a note the model must `memory_read` it anyway, to get the version token, which also refreshes the mirror.

### 5.3 The private folder (C3)

Some notes must stay on the machine: the ones the import kept back, and whatever the user rules out of the cloud. They live in a folder mem-fusion owns, written as files exactly as memory is written today, indexed and recalled like any other.

- `mfl cloud adopt` copies the notes the import marked `kept` from Claude Code's backup into the private folder, after listing them. It reads the backup and changes nothing in it.
- The skill's routing table gains one question before any save in `cloud` mode: may this leave the machine? If not, it is a file in the private folder. If yes, it is a memory tool call.
- The default rule for "may not leave" is the user's (section 9). The server's own refusals are the floor: a note the server refuses is saved privately and the user is told once.

### 5.4 Corrections and the Stop hook (C5)

The Stop hook counts a correction as recorded when the turn changed the ledger, the private folder, or made a saved `memory_write`, `memory_str_replace` or `memory_append`. The lesson itself still goes in the ledger; the memory tool is for the fact, as today.

### 5.5 Lessons for cloud sessions, and corrections coming back (C5)

Cloud sessions have the notes but not the hooks. Two small steps close the loop through the store they do have:

- **Down.** `mfl cloud lessons-note` prints one note, `mem-fusion-lessons`, type `feedback`, holding the live rules of the domains the user allows. When the ledger has changed since the note was last saved, SessionStart asks the model to save it (one `memory_str_replace`). Every cloud session then starts with the rules in reach.
- **Up.** A cloud session that is corrected saves a `feedback` note, as Claude Code does by itself. When the mirror first sees a `feedback` note that no lesson's `rule_home` names, mem-fusion adds it to the pending queue as a lead. A local session records it as a lesson or dismisses it, as with any pending correction. Nothing from the cloud becomes a rule by itself.

## 6. What this does not do

- It does not write to the cloud store from a hook, a script or a schedule. Every cloud write is a tool call the model makes in a session.
- It does not copy the private folder or the ledger anywhere.
- It does not run mem-fusion inside cloud sessions.
- It does not replace [replicated-memory.md](replicated-memory.md). Cloud memory replicates between Claude Code sessions of one account; Grok Bot and other agents still need that design. The mirror is a ready source for its outbox.

## 7. Build order

| Step | What | Needs from the user |
|---|---|---|
| A | Notice the switch; keep the index; never recreate the folder (5.1) | Nothing. Safe in local mode |
| B | The mirror, `store` in the index and recall, `cloud sync`, Stop hook (5.2, 5.4) | Approval of one hook entry |
| C | The private folder, `cloud adopt`, the routing question (5.3) | The rule for what may leave |
| D | The lessons note and feedback notes into the pending queue (5.5) | Which lesson domains may be published |

Each step is a release. A and B can be built and tested with cloud memory off, from recorded tool calls.

## 8. How we know it works

- Unit tests replay recorded calls of each memory tool (invented notes) through the hook and compare the mirror with the expected files, including a failed save, a change made elsewhere, and a delete.
- The quality scorecard runs once more with every memory served from a mirror: recall figures must match local mode.
- A day's trial with cloud memory on: recall hit counts from the hook log against the same day's average in local mode; number of stale notes found by each daily list; false "unrecorded correction" entries, target 0.
- Switch off again and compare the restored folder with the mirror: every note the session touched must match.

## 9. Open questions (the user's call)

1. **Turn cloud memory on at all?** Proposal: stay local until A and B are released, then a one-day trial.
2. **What may leave the machine?** Proposal: everything the server accepts, except notes about money, health and identifying details of people, which go to the private folder.
3. **Publish lesson rules to the cloud note (5.5)?** Proposal: yes, for domains other than finance and health.
4. **Step A now?** Proposal: yes, it protects local mode too.

## 10. Not known yet

- Whether `PostToolUse` receives the full result of these built-in memory tools. The hook documentation says MCP tools match by name and pass `tool_response`; it has not been tried on this server. Step B starts with that test, and if the result is withheld the mirror falls back to what `memory_write` and `memory_read` inputs alone show, which is not enough: the design would then need the user to keep memory local.
- How Claude Code itself brings notes into a session (an index at the start, or only on demand).
- Whether an unattended run has the memory tools.
- The import's rule for keeping a note back, and whether the size limit is per note only.
- Behaviour with two machines on one account and repository.

## 11. Rejected alternatives

| Alternative | Why not |
|---|---|
| Keep the local folder as the master and push notes to the cloud | Every push is a model tool call, and the session's instructions say the tools are the only way to save. Two masters drift |
| Read the notes from Claude Code's backup folder | It is a snapshot from the moment of the switch, and an internal layout that can change without notice |
| Call the account's memory service from `mfl` | No documented interface, and it would need a credential mem-fusion must not hold |
| Stop recalling memories in cloud mode and leave it to the tools | Recall at the prompt is the difference between a note existing and a note being used |
