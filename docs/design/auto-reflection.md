# Self-reflection that starts itself (design)

Status: decided 2026-12-16, for 1.3.2. Not built.
Scope: when a self-reflection run starts. What a run does is unchanged (`skills/mem-fusion/references/reflect.md`).

## 1. The insight

**If nothing was learned, there is nothing to reflect on.** A run reviews what the store took in since the last run: the corrections that became lessons, the facts that became memories. A clock knows nothing about that. A nightly job runs on a day with one prompt and scores its fixes "no data", and it waits until evening on a day with eleven corrections.

So the trigger is the amount of new learning, and time is not a trigger at all:

- No schedule: no launchd, cron or other outside job.
- No "it has been a week" backstop. A quiet week has nothing to review.
- No minimum number of prompts. Prompts that taught nothing leave the count where it was.

Time appears once, as a limit: a run starts at most once per calendar day, so a burst of learning cannot start run after run.

## 2. When a run starts

A run starts when **the number of memories and lessons that are new or changed since the last run reaches the threshold**, and no run has started today.

| Term | Meaning |
|---|---|
| New or changed | An item whose content hash is not in the baseline saved by the last run. A new memory, an edited memory, a new lesson and a lesson that recurred each count once, however many times they changed. A recurrence counts through its `as_of`, which the skill moves to the day it recurred; the `seen` number alone is not in the hash, because putting it there would re-embed the lesson on every recurrence |
| Baseline | The key and content hash of every live memory and lesson, saved when a run ends, after its own changes are installed. The run's own edits therefore never count toward the next run |
| Not counted | Workstream memories (`work: open` or `closed`), which change on every claim; retired and superseded items; the pending-correction queue, which is mostly false alarms until someone records them |
| Threshold | `MFL_REFLECT_THRESHOLD`, default 5 |
| Once a day | No start if a run already started on this local calendar day, whether it succeeded or not |

Counting is a comparison of two sets of hashes the index already holds. It makes no model call and reads no file.

A first install has no baseline. The first check saves one and starts nothing, so a store full of old memories does not trigger a run on day one.

## 3. What starts it

mem-fusion's own hooks, so nothing outside has to be scheduled.

| Hook | Does |
|---|---|
| `SessionEnd` | Checks the count. If a run is due, starts it detached. This is the preferred moment: the session that did the learning has just closed, so the run does not edit files under it |
| `SessionStart` | The same check, for a session that was never closed. Also where the `ask` mode speaks |

- **Detached.** The hook returns at once; the run is a separate process and the hook's time budget is unchanged.
- **One at a time.** A lock file holds the run's process id. A lock whose process is gone, or that is older than two hours, is ignored.
- **No loop.** The runner sets `MFL_REFLECT_RUNNING=1`. A hook that sees it never checks or starts anything, so the run's own session cannot start another.
- **After the run.** On success the baseline is saved. On failure it is not, so the same learning is still pending tomorrow; today's start is recorded either way, so a failing run is not retried all day.

## 4. Modes

`MFL_REFLECT` chooses what happens when a run is due.

| Value | Behavior |
|---|---|
| `off` (default) | Nothing. A run happens only when someone starts it |
| `ask` | SessionStart tells the assistant a run is due and how many items are new; the assistant tells the user and starts it on their word |
| `auto` | The run starts by itself, as in §3 |

The default is `off` because a run spends model tokens and changes rules without anyone watching. Turning it on is the user's choice.

`MFL_REFLECT_CMD` is the program a run starts: by default the bundled `skills/mem-fusion/scripts/reflect.sh`, or the user's own wrapper around it (one that sets the `SR_*` variables, for example).

## 5. By hand, always

`mfl reflect` starts a run now, whatever the count and whatever the mode, in the foreground. It still takes the lock, and it still records the start, so an automatic run does not follow it the same day. `/mem-fusion reflect` does the same from a session.

`mfl reflect --status` prints the mode, the count against the threshold, which items are new or changed, when the last run started and how it ended. `mfl stats` gains the same count.

## 6. How we know it works

| Check | Pass |
|---|---|
| Below the threshold | Four changed items: no start at SessionEnd or SessionStart |
| At the threshold | Five: exactly one start, even with eight sessions ending together |
| Once a day | More learning after a run, same day: no second start; next day: one |
| The run's own edits | A run that changes ten memories leaves the count at zero |
| Workstream churn | Twenty step claims: count unchanged |
| Nothing learned | Thirty days and a thousand prompts with no changed item: no start |
| No loop | A hook called with `MFL_REFLECT_RUNNING=1` starts nothing |
| Failure | A run that exits non-zero: not retried that day, due again the next |
| First install | No baseline: one is saved, nothing starts |
| By hand | `mfl reflect` runs at count zero and in mode `off` |
| Hook cost | The check adds under 5 ms to SessionStart and SessionEnd |

All of these run in the test suite with a stand-in for the runner. No test starts a model.

## 7. Rejected

- **A schedule, inside or outside mem-fusion.** It answers "when is it evening", not "is there anything to review". See §1.
- **A weighted score** (lessons 3, corrections 2, memories 1) and backstops for fixes waiting to be scored or a week gone by: the first draft. Too many knobs for one idea; a plain count of what was learned says the same thing.
- **Counting prompts or sessions.** Activity is not learning.
- **Starting from the Stop hook,** after each turn: the session is still open and is the one most likely to be editing memory.
- **Running inside the hook.** A run takes minutes; a hook has seconds.
