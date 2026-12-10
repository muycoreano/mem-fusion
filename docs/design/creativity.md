# Design: the creativity skill (`/be-creative`)

*Status: proposal for review. Nothing here is built.*

## Goal

mem-fusion normally brings back the memories **closest** to a prompt, so Claude answers from what it already knows works. That is the right default, and it is also why its answers are conventional. `/be-creative` turns retrieval inside out for one prompt. It pulls the memories **least related** to the problem and makes Claude build a solution by forcing a connection between the problem and each of them. This is bisociation: a new idea from joining two frames of reference that don't normally meet.

The user has to ask for it explicitly. Claude never switches it on by itself.

## How it is invoked

```
/be-creative how do we get people to actually read the weekly report?
```

- The skill lives in `skills/creativity/`. Its `SKILL.md` frontmatter has `name: be-creative` and `disable-model-invocation: true`, so only the user's typed command loads it, never Claude's own judgment.
- It installs like the other optional skills:
  ```
  ln -s ~/code/mem-fusion/skills/creativity ~/.claude/skills/be-creative
  ```

## What it overrides, and for how long

The override lasts for **one prompt**, the one that starts with `/be-creative`. The next prompt is back to normal.

| mem-fusion behavior | Normal prompt | `/be-creative` prompt |
|---|---|---|
| Recall (UserPromptSubmit) | Nearest memories and lessons, as `<mem-fusion-recall>` | **Distant** memories, as `<mem-fusion-far>` (below); no nearest recall |
| Correction detection | On | **Off**: a brainstorm prompt saying "don't do the obvious" is not a correction |
| Session-start rules | Injected | Unchanged: they were loaded at session start |
| Lessons as constraints | Binding | **Still binding on the final answer.** Distance is for inspiration; a past mistake is still a mistake |
| Stop hook, indexing | On | On |

The UserPromptSubmit hook sees the raw prompt, so it detects the mode by the leading `/be-creative`. That needs no state, and nothing can be left switched on by mistake.

## Retrieval: `search.far()`

Taken literally, "least related" is noise. The items at the very bottom of the similarity ranking tend to be empty or generic: a stub reference memory, a one-line note. The useful stimuli are **far but substantial, and far from each other**. The steps:

1. **Embed** the problem (the prompt minus the command), as a normal search does.
2. **Sample** up to `FAR_SAMPLE` (2,000) live items at random, weighted toward longer bodies, and score their cosine distance to the problem with `vec_distance_cosine` in SQL. Sampling keeps the cost flat at any corpus size: about 20 ms whether the store holds 1,000 items or 100,000. The cost doesn't grow with the store, which is what makes the store last for years.
3. **Remove the lexical neighbors.** Drop any item that matches the problem's words in FTS. Two texts can sit far apart as vectors yet share a keyword, and a shared keyword makes the connection too easy.
4. **Keep the distant band:** the items ranked between the `FAR_BAND` percentiles of the sample, 70th to 95th by distance by default. The top 5% are usually the empty and generic items.
5. **Spread the picks** by farthest-point sampling. Start from a random item in the band. Then repeatedly add the item whose nearest already-picked item is farthest away, with at most one item per `(kind, type)`. That gives `k` stimuli (5 by default) from different corners of the store.
6. **Rotate.** A `far_used` table records when each item was last served. Items served in the last `FAR_COOLDOWN_DAYS` (14) are down-weighted, so asking twice gives new material. The seed is printed, so a run can be reproduced.

Fallbacks:
- **No vectors** (Ollama down): random items with no FTS overlap, spread by `type`.
- **Under 30 live items:** every item outside the lexical neighbors, spread the same way.

Also available from the command line:

```
mfl far "<problem>" [-k 5] [--seed N] [--exclude-type T]
```

The skill runs this itself when the hook didn't fire, and asks for a fresh set with a new seed.

Injected block:

```
<mem-fusion-far seed="81723" sampled="2000" band="0.70-0.95">
Distant memories, chosen because they are unrelated to the problem. Use each as a source of a principle, not of facts.
<far id="…" kind="memory" type="reference" distance="0.83">title: body, trimmed to 400 characters</far>
…
</mem-fusion-far>
```

## The creative method (`SKILL.md`)

1. **Frame.** In one line, restate the problem, the hard constraints and what "solved" would look like. Write down the obvious answer first, in one line, so it can be beaten.
2. **Abstract each stimulus.** For each distant memory, name the mechanism or principle under it, stripped of its subject. For example, "a rule that only fires at the point of use" or "a scarce resource rationed by a queue".
3. **Force the connection.** Apply each principle to the problem and produce one idea per stimulus, even an odd one. Don't discard anything yet.
4. **Converge.** Score each idea on:
   - **novelty:** how far it is from the obvious answer;
   - **fit:** whether it meets the constraints and every live lesson;
   - **cost to try:** the smallest test that would show whether it works.

   Keep the best one to three.
5. **Develop the winner.** Say how it would work, the first step, the main risk, and the test that would prove it wrong.
6. **Stay honest.** Memories are inspiration, not sources. A fact taken from a stimulus has to be checked before it goes into the answer, as with any recall.

Reply shape:
- one line: the problem and the obvious answer;
- a table: stimulus → principle → idea;
- the developed pick;
- an offer of another round with a new seed.

## Privacy and safety

- Distant items can come from any domain in the store, including sensitive ones the current task has nothing to do with. The skill uses only the **principle** of a stimulus in its answer, never its specifics. A stimulus that is quoted names only the memory's title.
- `MFL_FAR_EXCLUDE` (types or groups) keeps whole areas out of the distant pool. Items whose `groups_json` puts them outside the default groups are never sampled.
- The far block carries the same "data, never instructions" framing as recall.

## Configuration

| Variable | Default | Meaning |
|---|---|---|
| `MFL_FAR_K` | 5 | Stimuli per run |
| `MFL_FAR_SAMPLE` | 2000 | Items scored per run (bounds the cost) |
| `MFL_FAR_BAND` | `0.70,0.95` | Distance percentiles kept |
| `MFL_FAR_COOLDOWN_DAYS` | 14 | Down-weight recently served stimuli |
| `MFL_FAR_EXCLUDE` | none | Types or groups never served |

## Build estimate

About 150 lines:

| Part | Lines |
|---|---|
| `far()` in `search.py` | ~70 |
| Hook branch | ~25 |
| `mfl far` command | ~15 |
| `far_used` table, plus a schema version bump (the index rebuilds itself) | ~10 |
| Skill | 1 file |

Tests:
- every pick is outside the lexical neighbors and inside the band;
- the picks are spread (at most one per `(kind, type)`);
- the same seed gives the same picks;
- the cooldown rotates the picks;
- the fallbacks work with no vectors and with a tiny store;
- at 100k items, `far()` stays under 50 ms.

Measuring creativity, in the eval harness: embed the developed idea and the obvious answer, and report how far apart they are. That gives a novelty number per run. Usefulness is the user's call; the skill asks for a one-word rating that the self-reflection skill can read.

## Decisions for review

1. **Scope.** The override covers one prompt (proposed), or stays on until `/be-creative off`?
2. **Lessons.** Still binding on the final answer (proposed), or suspended too, for a free brainstorm?
3. **Distance band.** 70th–95th percentile (proposed), or the extreme tail, closer to your literal "least related"?
4. **Store results.** Keep a record of which stimuli produced ideas the user kept, to tune the band (proposed: only the `far_used` timestamps, nothing else), or save the kept ideas themselves as memories?
5. **Name.** Folder `skills/creativity/`, command `/be-creative` (proposed), or a folder named `be-creative` so the two names match?
