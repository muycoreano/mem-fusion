# Concurrent sessions: work anywhere, all the time, without collisions (design)

Status: design only, nothing built. Target: mem-fusion 1.4, built first, before the Desktop adapter ([desktop-replica.md](desktop-replica.md)) and cross-vendor replicas ([replicas-1.1.md](replicas-1.1.md)), because both of those add writers. One user, forward-only.

## 1. Problem

The same user runs several Claude sessions at once: two terminals, a Desktop-launched Code session, a scheduled task and, later, Desktop chat through `mfl mcp`. They share one memory store, and often one piece of work. Today that goes wrong in three ways:

1. **Two sessions do the same step.** Each one reads the same handoff memory and starts on step 2. One overwrites the other's edits, or both publish.
2. **One session undoes another.** A session edits a file, page or memory from a stale read, and the newer edit is lost.
3. **Handoff is prose.** "Pick up from Unfinished" works only if a human tells the other session, and nothing records who is doing what.

Goal: **any session can start or continue any piece of work, and no two sessions write the same thing at the same time.** It should hold without the user coordinating sessions by hand.

## 2. Patterns borrowed, and why

| Industry pattern | Where it comes from | Used for |
|---|---|---|
| **Lease** (a lock with a time limit, renewed by heartbeat) | Chubby, etcd, ZooKeeper sessions | Claiming a step. A session that dies or goes idle loses its claim on its own, so no lock is held forever |
| **Fencing token** (a number that only goes up, issued with each lease) | Kleppmann, *How to do distributed locking* | Rejecting a late write from a session whose lease expired and was taken by another |
| **Readers-writer lock** | OS and database locking | Recall and reads are never blocked; only writes to a claimed resource are |
| **All-or-nothing acquisition** | Deadlock prevention (no hold-and-wait) | A claim takes the step and all the resources it touches at once, or none of them |
| **Optimistic concurrency / compare-and-swap** | HTTP ETag `If-Match`, the artifact store's `ifVersion` | Edits to existing memories and files: write only if unchanged since read. Claude Code's Edit tool already refuses an edit to a file that changed since it was read |
| **Work queue with a visibility timeout** | SQS, Celery `acks_late` | Steps: claimed, done or released; an abandoned claim returns to the queue |
| **Append-only journal per writer, merged as a union** | Event sourcing; grow-only sets (CRDT) | Each session records its own events. Merging never conflicts because nothing is overwritten |
| **Conflicted copy, resolved by a human** | Dropbox, Git merge conflicts | The rare real conflict (two edits to one memory across machines) goes to the pending queue, never resolved silently |

The rule behind the choices: **pessimistic locks for work, optimistic checks for data.** Work in progress is expensive to redo, so it is claimed. Memory edits are small and rare, so they are checked rather than locked.

## 3. The model

### 3.1 Workstream and steps (durable, in files)

A **workstream** is an ordinary `project` memory file with a `work:` block. It is still recalled like any memory. Its steps are the unit of claiming.

```markdown
---
name: report-tax
description: Add tax projections to a model and its dashboard
metadata:
  type: project
  as_of: 2026-12-12
work:
  goal: Tax projections in the model and on its dashboard page
  resources: [path:<repo>/model.py, path:<repo>/model.js, artifact:<slug>]
  steps:
    - id: 1
      do: Tax fields in model.py and model.js; parity test passes
      state: done          # open | claimed | done | blocked
      by: s-7f3a           # session that finished it
      at: 2026-12-12T21:40-05:00
      result: Parity test passes; results unchanged
    - id: 2
      do: Port the tax fields into the dashboard page
      state: open
      needs: [1]
      touches: [artifact:<slug>#files/index.html]
---
Context for whoever picks it up (the body is free prose, as today).
```

- `needs` lists the steps that must be done first. `touches` lists the resources the step writes, plus the workstream's `resources`.
- State changes are written only by `mfl work …`, under the store lock. A session never edits the `work:` block by hand. The audit flags hand edits that break the schema.
- `done` is final. `result` is one line and is what the next session reads first.

### 3.2 Leases (ephemeral, in `coord.db`)

Leases change every few minutes, so they don't go in memory files: they would churn the index and any file sync. They live in `~/.local/share/mem-fusion/coord.db` (SQLite in WAL mode; one table, about 60 lines):

| Column | Meaning |
|---|---|
| `resource` | `work:<slug>#<step>`, `path:<absolute path or glob>`, `artifact:<id>[#<doc>]`, `memory:<name>` or any `res:<string>` |
| `mode` | `x` (exclusive write) or `s` (shared, advisory) |
| `holder` | session id plus surface (`code`, `desktop`, `scheduled`) |
| `token` | fencing token: a per-resource counter, raised on every grant |
| `expires` | now plus TTL (default 20 minutes) |
| `note` | what the holder is doing, shown to others |

Every write to `coord.db` goes through one SQLite transaction (`BEGIN IMMEDIATE`), so the acquisition is atomic across processes on one machine. No new dependency is needed.

### 3.3 The step lifecycle

```
open ──claim──▶ claimed(holder, token, expires) ──done(token)──▶ done
  ▲                  │  │
  │                  │  └─block(reason)──▶ blocked ──unblock──▶ open
  └─release / lease expiry / handoff──┘
```

| Command | Does |
|---|---|
| `mfl work ls [slug]` | Workstreams, their steps, and who holds what until when |
| `mfl work next <slug>` | Claims the first open step whose `needs` are done, plus all of its `touches`, all-or-nothing. Prints the step, the token and the last `result` |
| `mfl work claim <slug> <step>` | Claims a specific step. Refused, with the holder's note and expiry, if any resource is held by someone else |
| `mfl work done <slug> <step> --token N --result "…"` | Accepted only if N is still the current token. Writes `done` into the file, releases the lease and reindexes |
| `mfl work release <slug> <step> [--note "…"]` | Gives the step back. The note becomes the step's handoff text |
| `mfl work block <slug> <step> --reason "…"` | Parks it, for example on a question for the user |
| `mfl work new <slug> --goal … --step …` | Creates the workstream file. One per piece of work; a handoff memory becomes one |
| `mfl work steal <slug> <step> --reason "…"` | Takes a live lease. Only on the user's say-so; the old holder's next `done` fails on its token |

### 3.4 Heartbeat and expiry

Hooks already fire on every prompt and every stop. Each hook event from a session renews that session's leases, which is the heartbeat; no daemon is needed. A session that is closed (the `SessionEnd` hook) releases its leases. A session that crashes or sits idle loses them after the TTL. A long unattended step (a scheduled run) claims with `--ttl` up to two hours.

## 4. Where it is enforced

| Hook | What it adds |
|---|---|
| **SessionStart** | One line per active workstream: "report-tax: step 2 held by another session (desktop) until 14:20, 'porting the dashboard page'; steps 3 and 4 open". The session sees the board before it acts |
| **UserPromptSubmit** | When recall matches a workstream, it injects that workstream's step board and one instruction: claim with `mfl work next` before writing. When the prompt is "pick up X", the board is the whole answer |
| **PreToolUse** (new matcher; the 1.1 roadmap already plans guards here) | Maps the tool call to a resource. For `Edit`, `Write` and `NotebookEdit` that is `path:` of `file_path`; for MCP write tools, a small table in config (for example the artifact `slug` and `path` parameters). If someone else holds an exclusive lease on it, the hook **denies** the call and says who holds it and why. If nobody holds it, the call goes through: claiming is required for a step, not for every edit |
| **Stop** | Renews the session's leases. If the session wrote to a resource it had not claimed while another session holds a lease covering it, the write is queued as a pending conflict |
| **SessionEnd** | Releases the session's leases, each with the note "session ended" |

Limits, stated rather than papered over:
- **Bash is advisory.** A shell command's targets can't be parsed reliably, so the step board and the claim are what protect them.
- **Fencing only works where the writer checks the token.** `mfl work done` checks it. The artifact store's own `ifVersion` and Claude Code's read-before-edit check give the same protection for pages and files.

## 5. Memory reconciliation

These are the writes that can collide in the memory store itself, and how each is settled:

| Write | Collision | Settled by |
|---|---|---|
| New lesson | Two sessions take the same next id | Ids are allocated under the store lock (`index.lock`), as the Desktop design already requires |
| New memory file | Two sessions pick the same `name` | Created with exclusive create (`O_EXCL`). The second writer is told to update the existing file instead |
| Edit of an existing memory | A stale read overwrites a newer edit | Compare-and-swap: the content hash at read must equal the hash at write. Claude Code's Edit already enforces this; `memory_record` and `mfl` do it explicitly |
| Same fact written twice in different words | Not a write conflict | The audit's duplicate check proposes a merge, as today |
| `seen` count and `as_of` on a lesson | Lost update | Read-modify-write under the store lock, through `mfl lesson seen <id>` |
| Workstream state | Two sessions finish the same step | Impossible while leases hold. If a lease expired and a stale `done` arrives, its token fails |
| Index | Two rebuilds at once | Already serialized by `index.lock`; it is derived anyway |

Per-session state (`sessions/<sid>.json`) is already one file per writer. The per-session journal of work events (claimed, released, done, denied) is appended there, which makes it a union merge with nothing to reconcile.

## 6. Replicas and other machines

The same protocol stretches outward, and its guarantees weaken in a stated order:

| Writer | Can hold leases | How |
|---|---|---|
| Code sessions on the home machine | Yes, strong | `coord.db` directly |
| Desktop chat and Cowork (through `mfl mcp`) | Yes, strong | New MCP tools `work_board`, `work_next`, `work_done(token)` and `work_release`, which call the same code. Desktop has no hooks, so the PreToolUse deny does not exist there; the tools refuse a write to a held resource instead |
| A second machine on a synced folder | Advisory | No shared atomic store. It writes a claim file `claims/<resource-hash>/<session>.json` into the share directory, waits longer than the sync delay (default 2 minutes), then rereads. The earliest `(time, session)` wins and the others withdraw. Two winners after a sync partition both show up at the next hook as a conflict for the user |
| Cross-vendor replicas (Grok, Gemini) | No | They read the board in `digest.md` and push proposals into quarantine, as in replicas-1.1. They never claim and never mark steps done |

This is the standard trade-off: a lease is only as strong as the clock and the store behind it. One home machine with one `coord.db` is strong. Across a file sync it is advisory, and the human resolves the rare collision. A coordination server would make it strong everywhere, and is a non-goal (ROADMAP §7).

## 7. What changes in practice

The case that prompted this: session A pauses mid-task and writes a handoff, and session B is told to pick it up.

- **Now:** B reads a prose list and has to trust that A has stopped.
- **With this:**
  1. A's handoff is `mfl work release` on the step it was in, with its note. Its finished steps are already `done` with a one-line result.
  2. B's SessionStart shows the board. B runs `mfl work next`, gets step 2 and the resources it touches, and starts.
  3. If A wakes up and tries to edit the dashboard page, PreToolUse denies it and names B.
  4. If B's session dies, the step is open again 20 minutes later, with B's last note attached.

## 8. Build size and order

| Piece | Lines (estimate) |
|---|---|
| `coord.db` schema, acquire, renew, release and token check | 120 |
| `mfl work` commands and `work:` block read/write through the audit parser | 180 |
| Hook additions (SessionStart board, recall board, PreToolUse deny, Stop renew, SessionEnd release) | 120 |
| MCP tools for Desktop (in `mfl mcp`) | 60 |
| Share-folder claim protocol (advisory) | 90 |
| Tests: two processes racing a claim, expiry, stale token, PreToolUse deny, `O_EXCL` memory create | 150 |

Order:
1. The local core: `coord.db`, `mfl work` and the hooks. This alone fixes two Code sessions on one machine, which is the common case.
2. The MCP tools, which ship with the Desktop adapter.
3. The share-folder protocol, which ships with replicas.

## 9. How we know it works

- **Collision count:** pending conflicts from Stop, plus PreToolUse denials that were later overridden. Target: 0 lost edits a month. Denials themselves are the system working.
- **Pick-up time:** from "continue X" in a new session to its first write on a claimed step. Target: one prompt, with no question to the user about what was done.
- **Acceptance tests:**
  - Two processes run `work next` at the same moment; exactly one gets the step.
  - A lease that expires mid-step makes the old holder's `done` fail on its token.
  - An edit to a file held by another session is denied, with the holder named.
  - A session end releases its leases, and the step reopens with the note.
  - Two creates of the same memory name leave one file, and the second writer is told to update it.

## 10. Open questions

1. TTL default: 20 minutes fits interactive work. Should a step declare its own TTL?
2. Should PreToolUse `deny` or `ask` on a held resource? Deny is safer and matches the goal. Ask lets the user override in the moment. The default proposed here is deny, with `mfl work steal` as the explicit override.
3. Should steps that touch no declared resource be claimable at all, or must every step name what it writes?
