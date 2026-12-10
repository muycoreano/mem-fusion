---
name: be-creative
description: "EXPERIMENTAL. /be-creative <problem>: for one prompt, mem-fusion recalls the memories least related to the problem instead of the closest ones, and Claude builds new ideas by forcing a connection between the problem and each of them. Only the user starts it, by typing the command."
disable-model-invocation: true
---

# be-creative (experimental)

mem-fusion normally recalls the memories closest to a prompt, which keeps answers grounded and also conventional. For the one prompt that starts with `/be-creative`, the hook instead injects `<mem-fusion-far>`: a few live memories chosen because they are **unrelated** to the problem, far from each other and substantial. New ideas come from joining frames that don't normally meet.

What changes, for this prompt only:
- Distant memories replace normal recall.
- Correction detection is off.
- **Lessons are not applied** in this mode.
- The next prompt is back to normal.

## Method

0. **Disclose.** Start the reply with this line: "Experimental: /be-creative pulls memories unrelated to the problem to force new ideas. Lessons are not applied in this mode."
1. **Frame.** In one line, give the problem, its hard constraints and what "solved" looks like. Then write the obvious answer in one line, so it can be beaten.
2. **Get the stimuli.** Use the `<far>` items. If the block is missing (the hook didn't run), get them yourself with `<mem-fusion checkout>/bin/mfl far "<problem>"`. If the user asks for another round, run it again; each run serves new memories.
3. **Abstract.** For each stimulus, name the mechanism or principle under it, stripped of its subject ("a rule that fires only at the point of use", "a scarce resource rationed by a queue").
4. **Force the connection.** Apply each principle to the problem: one idea per stimulus, even an odd one. Don't discard anything yet.
5. **Converge.** Score each idea on:
   - **novelty:** how far it is from the obvious answer;
   - **fit:** the problem's stated constraints;
   - **cost to try:** the smallest test that would show whether it works.

   Keep the best one to three.
6. **Develop the winner.** How it works, the first step, the main risk, and the test that would prove it wrong.

## Reply shape

1. The disclosure line.
2. One line: the problem and the obvious answer.
3. A table: stimulus (the memory's title only) → principle → idea.
4. The developed pick.
5. One line offering another round with new stimuli, or to save an idea.

## Rules

- **Principles, not facts.** A stimulus lends its principle, never its specifics. Name a stimulus by its title only. Any fact the answer relies on is checked like any other recall.
- **Saving.** Nothing from this mode is saved unless the user says so ("save", "save the second idea"). Then write one memory for the kept idea, following the mem-fusion skill's format. Its type is `project` unless the user names another, and it holds the problem, the idea, the titles of the stimuli that produced it and the date. Save nothing else from the run.
- **Excluding types.** `MFL_FAR_EXCLUDE` keeps whole memory types out of the distant pool. Other settings: `MFL_FAR_K`, `MFL_FAR_SAMPLE`, `MFL_FAR_BAND` and `MFL_FAR_COOLDOWN_DAYS`. The design is in `docs/design/be-creative.md`.
