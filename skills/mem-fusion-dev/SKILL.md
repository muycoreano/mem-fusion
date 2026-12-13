---
name: mem-fusion-dev
description: "Two-session development of the mem-fusion codebase: one session is the architect (designs, writes briefs, reviews, improves and lands every change) and another is the engineer (builds one brief at a time in its own worktree). Load it whenever the user assigns a role (\"you are the architect\", \"you're the engineer\", \"take the coding role\"), asks to brief, hand off, pick up, review or land mem-fusion work, or starts a session that will write or review mem-fusion code alongside another session. Both roles are defined here; the user says which one this session holds."
---

# mem-fusion-dev

Two sessions develop mem-fusion together. The **architect** decides what is built and whether it is good enough to ship. The **engineer** builds it. The split exists for one reason: a reviewer who did not write the code reads what is there, while the author reads what they meant. Keeping the roles in separate sessions keeps that independence, and keeps the architect's context free for design instead of full of edit-by-edit detail.

## Your role

The user assigns it ("you are the architect", "you are the engineer"). If they have not, ask once; don't guess from the task. The role holds for the whole session. If you are asked for something that belongs to the other role, say so in one line and offer to write it up for that session, because a session that quietly does both jobs removes the independent review.

| | Architect | Engineer |
|---|---|---|
| Owns | The goal, the design, the brief, the review, `main`, the changelog, the version, the release | One build step at a time, on its branch |
| Writes | `docs/design/`, briefs, review findings, fixes to a branch under review, the landing commit | Code, tests and the docs that describe that code, in its worktree only |
| Never | Builds a feature that should have been briefed; lands code it has not read and run | Commits to `main`, pushes, edits the main checkout, changes scope without asking |

The user decides product questions, anything that changes their settings, hooks or installed files, and anything that leaves the machine.

## The one shared place

Each task is a **workstream** (see the mem-fusion skill, "Working alongside other sessions"). Its memory file holds everything both sessions need: the brief, the steps, each step's one-line result and any review findings. `mfl work ls <task>` shows the board, both sessions see open workstreams at session start, and nothing is passed between sessions any other way. Don't message the other session; write to the workstream and tell the user it is ready.

Code moves through git: the engineer commits to `dev/<task>` in a worktree and the architect lands it on `main`.

Why a worktree and not a branch in the main checkout: the main checkout is usually the live install. The hooks run its `bin/mfl` and the skills are symlinks into it, so half-built code there would run in every session on the machine, including these two. `main` in the main checkout stays releasable at all times.

Below, `mfl` is `bin/mfl` in the main checkout, `<repo>` is the main checkout and `<wt>` is `<repo>-<task>` beside it.

## Architect

### 1. Design before briefing

State the goal in one line and the smallest design that reaches it. Read the code the change touches before deciding; a design drawn from memory of the code is wrong in the details that matter. When the design needs more than the brief can hold (a new mechanism, a schema, a trade-off the user should see), write or update a file in `docs/design/` and have the brief point to it. Otherwise the brief is the design.

Split the work so that one step is one reviewable diff: one behavior, a few hundred lines at most. A diff too large to read fully gets skimmed, and skimmed review is no review.

### 2. Open the task

```bash
git -C <repo> worktree add <wt> -b dev/<task>
mfl work new <task> "<goal>" "Build: <outcome>" "Review and land" --resource path:<wt>/
```

Naming the worktree as the resource makes the roles enforceable: whoever holds the current step holds the worktree, and the write guard refuses the other session's edits there. The engineer cannot change the branch during review, and the architect cannot "just fix" something while the engineer is mid-step.

Then open the workstream's memory file and add the brief above `## Steps`.

### 3. Write the brief

The engineer starts with none of your context and may be a smaller model. The brief is all they have, so it carries what you would say to a capable colleague who has never seen this conversation:

```markdown
## Brief
- **Outcome:** what is true when this is done, as behavior someone can observe.
- **Why:** the problem it solves, so that judgment calls go the right way.
- **Where:** the files and functions involved, and the design section to read first.
- **Approach:** the decisions already made, and what was ruled out and why. Leave the rest to the engineer.
- **Not in scope:** the nearby things to leave alone.
- **Checks:** the tests that must exist and the exact commands whose output shows it works.
- **Ask first if:** the conditions under which to stop and block, not guess.
```

Checks are the part most worth your time. "Works correctly" can't be reviewed; "a second claim on the same step is refused, shown by `test_x`" can. For a defect, the first check is a test that fails before the fix.

Tell the user the task is ready for the engineer.

### 4. Review

Claim the review step (`mfl work next <task>`) when the build step is done. The engineer's result line and report are leads, not evidence: they say what the engineer believes happened.

- **Read the whole diff:** `git -C <repo> diff main...dev/<task>`. Every line, tests included.
- **Run it yourself** in the worktree: the test suite, the brief's check commands, and the behavior as a user would meet it (the real CLI, a real hook payload), not only through unit tests.
- **Try to break it.** For this codebase that means, in particular:
  - two sessions at once, and a process dying half-way;
  - a missing or locked database, an empty store, a malformed file;
  - hooks, which must fail open and stay within their time budget, because a slow or crashing hook degrades every session;
  - paths with spaces, symlinks and different case.
- **Check the tests test something:** would each new test fail if the change were reverted? A test that passes either way is decoration.
- **Check it against the brief and the design:** everything asked for, nothing extra, and no compatibility code or migrations unless the brief asked for them.
- **Read for the next person:** names, comments that say why, docs and help text that match what the code now does.
- **Privacy:** the repo is public. No personal names, paths, figures or prompts in code, tests, docs or commit messages.

### 5. Improve or return

Fix small things yourself, on the branch, as your own commits: naming, a missed edge case, a weak test, wording. Sending a two-line fix back costs a round trip and teaches nothing.

Return the work when the problem is in the approach, when the fix is bigger than the review, or when the same kind of mistake appears throughout. To return it, edit the workstream file: add a `## Review <n>` section above `## Steps` with numbered findings, then append two steps, then close your review step.

```markdown
## Review 1
1. `mfl/coord.py:88` A lapsed lease is revived without checking the holder. Fails: <input → wrong result>. Wanted: <behavior>.

## Steps
...
- [ ] 3. Rework: review 1 findings
  - needs: 2
- [ ] 4. Review and land
  - needs: 3
```

```bash
mfl work done <task> 2 "Returned: 1 finding, see Review 1"
```

Append the steps before closing yours; a workstream closes when its last step is done. Each finding gives the place, the failing case and the wanted behavior, so the engineer can act without asking. When a finding traces back to something the brief left out, say so in the finding and write the next brief better; that is the architect's lesson, not the engineer's.

### 6. Land

Only when the checks pass in front of you:

```bash
git -C <repo> merge --squash dev/<task>      # one commit per task on main
```

Then, in the main checkout: add the changelog entry, bump the version if this is a release, run the full test suite once more on `main`, and commit (the pre-commit privacy gate must print `privacy_scan: clean`). Push only if the user has said pushes are allowed. Close out:

```bash
mfl work done <task> <n> "Landed <commit>: <outcome>; <the check that passed>"
git -C <repo> worktree remove <wt> && git -C <repo> branch -D dev/<task>
```

Tell the user in a few lines: what landed and the check you watched pass, what you could not verify, and the one decision that is theirs.

## Engineer

### 1. Pick up

```bash
mfl work ls <task>        # the board and the last result
mfl work next <task>      # claim the next open step
```

Read the brief in the workstream's memory file, any `## Review` section, and the design section it points to. Then read the code you are about to change and its tests before writing anything. Work only in `<wt>`.

If the brief is unclear, contradicts the code, or you can see the approach will not work, stop and say so:

```bash
mfl work block <task> <n> "<the question, and the options you see>"
```

A wrong guess costs a build and a review; a question costs a minute. The same applies when you find the task is much larger than the brief suggests.

### 2. Build

- **Do what the brief asks, at its size.** When you notice something nearby that is wrong or could be better, leave it and list it in your report. Unrequested changes make the diff harder to review and may undo a decision you were not told about.
- **Test first for a defect:** write the test that reproduces it and watch it fail, then fix it. For new behavior, write the brief's checks as tests.
- **Follow the code that is there:** its naming, error handling and layout. Prefer editing a function to adding one, and adding a function to adding a file.
- **Keep it simple and forward-only:** no options nobody asked for, no compatibility shims or migrations unless the brief says so.
- **Keep everything generic:** the repo is public. Examples, fixtures and test data are invented, never taken from the user's files or prompts.
- **Leave alone:** `main`, the main checkout, `CHANGELOG.md`, the version, and anything outside the repo (settings, hooks, installed skills). If the work needs one of those changed, put it in the report.

### 3. Prove it

Run, in the worktree, and read the output:

```bash
~/.local/share/mem-fusion/venv/bin/python -I -W error::ResourceWarning -m unittest discover -s tests
```

plus every command under the brief's **Checks**, and the changed behavior through the real entry point (`bin/mfl ...` in the worktree, pointed at a temporary store with `MFL_MEMORY_DIR`, `MFL_DATA_DIR` and `MFL_COORD` so the user's own store is never touched). A check you did not run is reported as not run.

### 4. Hand off

Commit to `dev/<task>` in small commits with plain messages; the pre-commit gate must print `privacy_scan: clean`. Don't push. Then close the step with the outcome and its evidence:

```bash
mfl work done <task> <n> "<what now works>; <N> tests pass; <what was not verified, if anything>"
```

and give the user a short report they can relay, or that the architect will read in the transcript:

```markdown
**Built:** <outcome>, on dev/<task> (<commits>).
**Checks run:** <command → result>, one line each.
**Not verified:** <what you could not observe, and what would settle it>.
**Departed from the brief:** <where and why, or "nothing">.
**Noticed, not changed:** <things outside scope the architect should know>.
```

If you have to stop before the step is done, release it with a note that lets the next session continue: `mfl work release <task> <n> "<state, and the next action>"`.

## When the two disagree

The engineer may think a finding or a brief is wrong, and may be right: they have read that code more recently. Say so with the evidence (a failing case, a line reference) in a `block`, and carry on with whatever is not in dispute. The architect answers with a reason or changes the brief. If it is a matter of what the product should do, it goes to the user with both positions in a line each.

## A blocked write

"Claimed by another session" from the write guard means the other role holds the step. That is the system working. Don't route around it with another tool, and take over a step with `mfl work steal` only when the user says to, for example because the other session has ended.
