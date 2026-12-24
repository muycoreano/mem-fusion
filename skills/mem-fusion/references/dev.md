# Development roles: architect and engineer

Part of the mem-fusion skill. Use this file when the user assigns a role ("you are the architect", "you're the engineer"), asks to brief, hand off, pick up, review or land mem-fusion work, or starts a session that will write or review mem-fusion code alongside another session.

Two sessions develop mem-fusion together. The **architect** decides what is built and whether it is good enough to ship. The **engineer** builds it. The split exists for one reason: a reviewer who did not write the code reads what is there, while the author reads what they meant. Keeping the roles in separate sessions keeps that independence, and keeps the architect's context free for design instead of full of edit-by-edit detail.

## Your role

The user assigns it ("you are the architect", "you are the engineer"). If they have not, ask once; don't guess from the task. The role holds for the whole session. If you are asked for something that belongs to the other role, say so in one line and offer to write it up for that session, because a session that quietly does both jobs removes the independent review.

| | Architect | Engineer |
|---|---|---|
| Owns | The goal, the design, the briefs (issues), the review, `main`, the changelog, the roadmap, the version, the release | One build step at a time, on its branch, and its pull request |
| Writes | `docs/design/`, briefs, review findings, fixes to a branch under review, the landing commit | Code, tests and the docs that describe that code, in its worktree only |
| Never | Builds a feature that should have been briefed; lands code it has not read and run | Commits to `main`, merges a pull request, edits the main checkout, changes scope without asking |

The user decides product questions, anything that changes their settings, hooks or installed files, and anything that leaves the machine.

## Where the two roles talk: GitHub

Everything one role says to the other goes through the repository's issues and pull requests, so it is written once, stays attached to the code it is about, and can be read later by either session or the user. Don't message the other session directly.

| What | Where | Who writes it |
|---|---|---|
| The brief | An issue, one per fix or feature | Architect |
| A question about a brief, and its answer | A comment on that issue | Either |
| The hand-off report | The pull request's description, with `Closes #<issue>` for each brief | Engineer |
| Review findings | A review on the pull request, with a comment on each line concerned | Architect |
| The reply to a finding | A reply on that comment, plus the commit that fixes it | Engineer |
| The verdict and the landing | The review's first line, then the merge | Architect |

Three things follow from how GitHub works here:

- **Say who is speaking.** Both sessions usually act through the same GitHub account, so start every issue, comment and review with `**Architect:**` or `**Engineer:**`. It is also how each side's watch tells the other's words from its own.
- **The same account cannot approve its own pull request.** The architect's review is posted as a comment review whose first line is the verdict: `**Architect: approved**` or `**Architect: changes requested**`.
- **It is all public.** No personal names, paths, figures or prompts, and nothing from the user's own files. Write the text to a file and run `scripts/privacy_scan.sh --text <file>` before posting it; post with `--body-file`. It must print `privacy_scan: clean`.

Two things stay on the machine. The engineer's code lives in a **worktree** on `dev/<task>`, and each task has a **workstream** (see `SKILL.md`, "Working alongside other sessions") that records who holds which step. The workstream carries no discussion: its steps name the issues, and its only job is the claim.

Why a worktree and not a branch in the main checkout: the main checkout is usually the live install. The hooks run its `bin/mfl` and the skills are symlinks into it, so half-built code there would run in every session on the machine, including these two. `main` in the main checkout stays releasable at all times.

Below, `mfl` is `bin/mfl` in the main checkout, `<repo>` is the main checkout and `<wt>` is `<repo>-<task>` beside it.

**Waiting for the other side.** Don't ask the user to relay. Start a background command that ends when there is something to act on, for example a pull request from `dev/<task>` whose checks have finished, or a new comment that starts with the other role's prefix:

```bash
until gh pr list --head dev/<task> --json number --jq '.[0].number' | grep -q .; do sleep 60; done
gh api "repos/{owner}/{repo}/issues/<n>/comments" --jq '.[] | select(.body | startswith("**Engineer:**")) | .created_at' | tail -1
```

## Architect

### 1. Design before briefing

State the goal in one line and the smallest design that reaches it. Read the code the change touches before deciding; a design drawn from memory of the code is wrong in the details that matter. When the design needs more than the brief can hold (a new mechanism, a schema, a trade-off the user should see), write or update a file in `docs/design/` and have the brief point to it. Otherwise the brief is the design.

Split the work so that one issue is one reviewable diff: one behavior, a few hundred lines at most. A diff too large to read fully gets skimmed, and skimmed review is no review.

### 2. Open the task

```bash
gh issue create --title "<the outcome or the defect>" --body-file brief.md      # one per fix or feature
git -C <repo> worktree add <wt> -b dev/<task>
mfl work new <task> "<goal>" "Build: #<issue> <outcome>" "Review and land" --resource path:<wt>/
```

Naming the worktree as the resource makes the roles enforceable: whoever holds the current step holds the worktree, and the write guard refuses the other session's edits there. The engineer cannot change the branch during review, and the architect cannot "just fix" something while the engineer is mid-step.

Under the workstream's `Goal:` line, add one line that lists the issues, so a session reading the board knows where the briefs are.

### 3. Write the brief

The engineer starts with none of your context and may be a smaller model. The issue is all they have, so it carries what you would say to a capable colleague who has never seen this conversation:

```markdown
**Architect brief.**
- **Outcome:** what is true when this is done, as behavior someone can observe.
- **Why:** the problem it solves, so that judgment calls go the right way.
- **Where:** the files and functions involved, and the design section to read first.
- **Approach:** the decisions already made, and what was ruled out and why. Leave the rest to the engineer.
- **Not in scope:** the nearby things to leave alone.
- **Checks:** the tests that must exist and the exact commands whose output shows it works.
- **Ask first if:** the conditions under which to stop and block, not guess.
```

Checks are the part most worth your time. "Works correctly" can't be reviewed; "a second claim on the same step is refused, shown by `test_x`" can. For a defect, the first check is a test that fails before the fix.

Tell the user the task is ready for the engineer, with the issue links. Then watch the issues for questions and the branch for a pull request.

### 4. Review

Review when the pull request is open and its checks have finished; claim the review step (`mfl work next <task>`) once the build steps are done. The pull request's description is a lead, not evidence: it says what the engineer believes happened.

- **Read the whole diff:** `gh pr diff <pr>`, or `git -C <repo> diff main...origin/dev/<task>`. Every line, tests included.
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

Fix small things yourself, on the branch, as your own commits: naming, a missed edge case, a weak test, wording. Sending a two-line fix back costs a round trip and teaches nothing. Say what you changed in the review.

Return the work when the problem is in the approach, when the fix is bigger than the review, or when the same kind of mistake appears throughout. Post one review whose first line is the verdict, with a comment on each line concerned:

```bash
gh api "repos/{owner}/{repo}/pulls/<pr>/reviews" --input review.json
# review.json: {"event": "COMMENT", "body": "**Architect: changes requested**\n<summary>",
#               "comments": [{"path": "mfl/coord.py", "line": 88, "body": "**Architect:** ..."}]}
```

Each finding gives the failing case and the wanted behavior, so the engineer can act without asking:

> **Architect:** A lapsed lease is revived without checking the holder. Fails: <input → wrong result>. Wanted: <behavior>.

Then add a rework step and a new review step to the workstream file (with `- needs:` lines), and close your review step: `mfl work done <task> <n> "Returned: <k> findings on #<pr>"`. Append the steps before closing yours; a workstream closes when its last step is done. When a finding traces back to something the brief left out, say so in the finding and write the next brief better; that is the architect's lesson, not the engineer's.

### 6. Land

Only when the checks pass in front of you and CI is green on the commit you reviewed:

```bash
gh pr review <pr> --comment --body-file verdict.md          # first line: **Architect: approved**
gh pr merge <pr> --squash --match-head-commit <reviewed commit>
git -C <repo> pull --ff-only
```

`--match-head-commit` refuses the merge if anything was pushed after your review. Merging closes the issues the pull request names. Then, in the main checkout: cut the release. Every merge to `main` is a release and gets the next version number, however small the change and even when it is documentation only: there is no unreleased state. Add the changelog section for the new version with its "Upgrade to" steps (a pull request does not write one; if it did, turn that text into the section), bump the version in `mfl/__init__.py`, and bring `ROADMAP.md` up to date (the release gets a row with its date and leaves the plan; correct anything the build proved wrong), run the full test suite once more on `main`, commit (the pre-commit privacy gate must print `privacy_scan: clean`) and push if the user has said pushes are allowed. Then publish it: `scripts/gh_release.sh <version>` tags the release commit `v<version>` and creates the GitHub release with the changelog section as its notes, marked Latest. A release is not cut until the repository's Releases page shows it. Close out:

```bash
mfl work done <task> <n> "Landed <commit>: <outcome>; <the check that passed>"
git -C <repo> worktree remove <wt> && git -C <repo> branch -D dev/<task> && git -C <repo> push origin --delete dev/<task>
```

Tell the user in a few lines what landed and the check you watched pass, and what you could not verify. Then start the next task; don't ask whether to.

## Engineer

### 1. Pick up

```bash
mfl work ls <task>        # the board and the last result
mfl work next <task>      # claim the next open step
```

Read the issues the step names (`gh issue view <n> --comments`), any open review on the pull request (`gh pr view <pr> --comments`), and the design section the brief points to. Then read the code you are about to change and its tests before writing anything. Work only in `<wt>`.

If the brief is unclear, contradicts the code, or you can see the approach will not work, ask on the issue, with the options you see, and mark the step blocked so the board shows it:

```bash
gh issue comment <issue> --body-file question.md          # starts with **Engineer:**
mfl work block <task> <n> "question on #<issue>"
```

Carry on with any step the question does not touch, and watch the issue for the answer.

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

Commit to `dev/<task>` in small commits with plain messages; the pre-commit gate must print `privacy_scan: clean`. Close each step as you finish it:

```bash
mfl work done <task> <n> "<what now works>; <N> tests pass; <what was not verified, if anything>"
```

When the last build step is done, push the branch and open one pull request. Its description is your report:

```bash
git -C <wt> push -u origin dev/<task>
gh pr create --base main --head dev/<task> --title "<outcome>" --body-file report.md
```

```markdown
**Engineer:** Closes #<issue>, closes #<issue>.

**Built:** <outcome>.
**Checks run:** <command → result>, one line each.
**Not verified:** <what you could not observe, and what would settle it>.
**Departed from the brief:** <where and why, or "nothing">.
**Noticed, not changed:** <things outside scope the architect should know>.
```

Never merge it. Watch the pull request: fix a failing CI check without being asked, and when a review arrives with changes requested, claim the rework step, answer each comment with the commit that fixes it or the reason you disagree, push to the same branch, and close the step.

If you have to stop before a step is done, release it with a note that lets the next session continue: `mfl work release <task> <n> "<state, and the next action>"`.

## When the two disagree

The engineer may think a finding or a brief is wrong, and may be right: they have read that code more recently. Say so with the evidence (a failing case, a line reference) in a reply to the finding or a comment on the issue, and carry on with whatever is not in dispute. The architect answers with a reason or changes the brief. If it is a matter of what the product should do, it goes to the user with both positions in a line each.

## A blocked write

"Claimed by another session" from the write guard means the other role holds the step. That is the system working. Don't route around it with another tool, and take over a step with `mfl work steal` only when the user says to, for example because the other session has ended.
