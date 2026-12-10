# Design: memory for creative problem solving

*Status: proposals for review, 2026-12-10. Builds on the experimental `/be-creative` ([be-creative.md](be-creative.md)). Nothing here is built.*

## What the research says about today's `/be-creative`

`/be-creative` picks memories that are far from the problem in embedding space and asks Claude to apply each one's principle to the problem. The research supports the premise, which is Koestler's bisociation and Mednick's remote associates. It also points to four gaps:

1. **Far in topic is not the same as useful.** Embeddings measure surface similarity. Analogies that work share **relational structure** (Gentner 1983, structure-mapping). People retrieve by surface similarity but judge an analogy by its structure (Gentner, Rattermann & Forbus 1993), which is why the MAC/FAC model retrieves in two stages. Retrieval that used an abstract *purpose/mechanism* representation found better analogies and produced more creative ideas (Hope et al., KDD 2017).
2. **Distance alone gives the unexpected, not the serendipitous.** Recommender research defines serendipity as unexpected *and* relevant (Kaminskas & Bridge 2016). Mednick names a third route besides randomness and similarity: **mediation**, reaching a remote idea through intermediate links.
3. **Without measurement, the same model converges.** LLM ideas are rated novel one at a time but lack diversity at scale (Si, Yang & Hashimoto, ICLR 2025). Both within one model and across models, LLM outputs homogenize (Doshi & Hauser 2024; "Artificial Hivemind", Jiang et al., NeurIPS 2025). Asked about the same problem twice with similar stimuli, Claude will drift toward the same ideas.
4. **Nothing is learned from a run.** Agent memory that keeps strategies distilled from both successes and failures beats raw history (Reflexion 2023; ReasoningBank, ICLR 2026). Lifelong agents store what worked as reusable skills (Voyager 2024). `/be-creative` keeps only rotation timestamps.

From the agent-memory literature generally, mem-fusion also lacks three things: an importance signal and reflection-made abstractions (Generative Agents 2023; RAPTOR 2024), consolidation and forgetting driven by use (MemoryBank 2024; Rethinking Memory survey 2025), and links between memories (A-MEM 2025; HippoRAG 2024).

## Constraint that shapes every proposal

Hooks can't call an LLM: they have to answer in milliseconds, locally. Anything that needs abstraction is therefore written either by Claude inside the turn (the skill runs `mfl …`) or by the nightly self-reflection job. Either way it is written into Markdown, so files stay the source of truth and the index stays derived and can be rebuilt.

## Proposals, ranked by value per effort

### 1. Novelty and diversity meter: `mfl novelty` (S, ~50 lines)
**What it does.** The skill passes in the obvious answer and the generated ideas, and the command embeds them and reports:
- each idea's distance from the obvious answer;
- the set's mean pairwise distance, a Divergent-Association-Task-style diversity score (Olson et al., PNAS 2021);
- each idea's distance to previously kept ideas;
- its distance to earlier runs on the same problem (a "hivemind" check).

The skill regenerates any idea below a floor before it converges.

**How we'd know it helps.** This is the measurement every later proposal relies on: track the median novelty and diversity per run over time. Embedding distance is not quality, so pair it with #2.

### 2. Idea ledger with outcomes, and a learned distance band (S–M, ~80 lines plus a format)
**What it does.** Each run appends a block to `~/.claude/mem-fusion/ideas.md`:
- the problem and the seed;
- each stimulus with its distance percentile;
- the ideas, and which were kept or dropped and why;
- the novelty scores from #1.

This is the user-controlled save decision, recorded as an outcome rather than as content. Only "save" turns an idea into a memory; the ledger stores titles, scores and outcomes.

The fixed 70th–95th percentile band becomes five strata (40–55, 55–70, 70–80, 80–90, 90–97). Stimuli are drawn by Thompson sampling, using each stratum's served and kept counts recomputed from the ledger. One slot always stays near-ish, for serendipity (unexpected *and* relevant).

**How we'd know it helps.** Compare the kept-idea rate per run, learned band versus fixed, by alternating seeds.

### 3. A principle field and two-stage retrieval (M, ~100 lines plus a backfill)
**What it does.**
- **The field.** Memories get an optional `principle:` frontmatter line: one sentence with no subject, e.g. "a scarce resource rationed by a queue". Claude writes it when saving a memory, and the nightly job backfills about 200 a night.
- **Indexing.** The indexer embeds it into a second vector table. That is about 300 MB at 100k memories, or about 10 MB binary-quantized.
- **The problem's structure.** In `/be-creative`, Claude first writes the problem's structure in the same abstract style.
- **Retrieval, MAC/FAC style.** Stage 1 is today's surface-far band. Stage 2 re-ranks it by principle similarity to the problem's structure. The result is stimuli that are **far in topic and near in structure**.
- **Cost.** About 2,000 more distance computations, under 10 ms.

This is the proposal the research supports most strongly (Gentner; Hope et al.; Scideator's facet recombination, 2024; LongMemEval's finding that adding facts to index keys helps, ICLR 2025).

**How we'd know it helps.** A/B in the ledger: the kept-idea rate and the user's judgment of fit, while #1's novelty median holds.

### 4. Operators, blends and a self-made analogy in the skill (XS, skill text only)
**What it does.** Three changes to the skill's method:
- Give each stimulus a different transformation operator (SCAMPER, or TRIZ principles such as invert, segment, "do it in advance"), so ideas differ in *kind* and not only in source.
- Add one round that blends two stimuli with each other before applying the blend to the problem (conceptual blending, Fauconnier & Turner 2002).
- Add one slot for an analogy Claude generates itself from another field (analogical prompting, Yasunaga et al., ICLR 2024).

**How we'd know it helps.** Diversity (#1) and kept-idea rate (#2), before and after.

### 5. Reflection that writes principle memories (M, ~120 lines plus a prompt)
**What it does.** The nightly job clusters a sample of vectors with k-means (about 50 clusters) and picks the clusters that have no principle note yet. For each, it writes one `type: principle` memory that cuts across the cluster, with `derived_from: [ids]`. These notes help normal recall answer abstract questions, and they are dense, high-value `/be-creative` stimuli. A principle is retired when its sources are.

Draws on: Generative Agents reflection, RAPTOR's summary tree, GraphRAG community summaries, Letta's sleep-time compute (2025).

**How we'd know it helps.** Recall@3 on 10 abstract queries in `eval/`, and the kept-idea rate when a principle note is among the stimuli.

### 6. Lessons as a filter at convergence, not at generation (XS, ~10 lines of skill text)
**What it does.** Ideas stay free of lessons while they are generated, which is the current decision. When Claude converges, it recalls the lessons nearest to the *winning* idea and scores the idea's fit against them. This targets the feasibility gap in LLM ideas (Si et al. 2025) without holding back divergence.

**How we'd know it helps.** The share of kept ideas later rejected for breaking a known rule.

### 7. Strength from use, dedupe and rediscovery (M, ~80 lines)
**What it does.**
- A derived `recall_log` counts how often each item is recalled and kept. Each item's strength decays over time and is reinforced by use (MemoryBank's Ebbinghaus model).
- The audit proposes merges for near-duplicates (cosine above 0.95) and retirement for items that are cold and never recalled. Nothing is deleted automatically.
- Cold items get a small boost in the `/be-creative` sample, so forgotten memories resurface as stimuli.

**How we'd know it helps.** Duplicate rate, live-store growth per month, and recall precision at each quarterly checkpoint.

### 8. Associative chains by graph walk (M–L, ~120 lines)
**What it does.**
- A derived `edges` table holds each item's 8 nearest neighbors plus explicit `links:`, updated incrementally in the background.
- `/be-creative` runs a personalized random walk with restart, starting at the problem's nearest items, and keeps nodes 3 to 5 hops out that fall outside the near band. Claude receives the **path**, so it can reason along Mednick's mediation chain.
- Size: about 15 MB at 100k memories.

Draws on: HippoRAG's personalized PageRank, A-MEM's links.

**How we'd know it helps.** Fit and kept-idea rate versus band picks; novelty may dip, which #1 will show.

## Suggested order

**1 → 2 → 4 → 3 → 5 → 6 → 7 → 8.**
- #1 and #2 come first because every later change has to prove itself on novelty and kept-idea rate.
- #4 is nearly free.
- #3 is the biggest expected gain.
- #8 is the most expensive, and #3 and #5 may make it unnecessary.

Together #1, #2 and #4 are about 130 lines plus skill text, and form a sensible first release.

## Decisions for review

1. **Ledger contents (#2).** Should the idea ledger record only titles, scores and kept/dropped (proposed), or the full idea text? Today an idea is saved only when you say "save".
2. **Principle backfill (#3).** Should the nightly job write `principle:` lines into existing memory files (proposed: about 200 a night, audited, backed up), or should principles live only in new memories?
3. **Principle memories (#5).** May the nightly job create new `type: principle` memories on its own (proposed), or only propose them?
4. **First release.** Build #1, #2 and #4 now (proposed), or go straight to #3?

## Sources

Agent memory:
- MemGPT, arXiv 2310.08560
- Sleep-time compute, arXiv 2504.13171
- Generative Agents, arXiv 2304.03442
- Reflexion, arXiv 2303.11366
- Voyager, arXiv 2305.16291
- A-MEM, arXiv 2502.12110
- Mem0, arXiv 2504.19413
- Zep/Graphiti, arXiv 2501.13956
- HippoRAG, arXiv 2405.14831 and 2502.14802
- GraphRAG, arXiv 2404.16130
- RAPTOR, arXiv 2401.18059
- MemoryBank, AAAI 2024
- CoALA, arXiv 2309.02427
- ReasoningBank, arXiv 2509.25140
- LongMemEval, arXiv 2410.10813
- LoCoMo, ACL 2024
- Rethinking Memory in AI, arXiv 2505.00675

Creativity:
- Mednick 1962, doi 10.1037/h0048850
- Olson et al. 2021, doi 10.1073/pnas.2022340118
- Gentner 1983
- Gentner, Rattermann & Forbus 1993
- Hope et al., arXiv 1706.05585
- Yasunaga et al., arXiv 2310.01714
- Scideator, arXiv 2409.14634
- SciMON, ACL 2024
- Si et al., arXiv 2409.04109 and 2506.20803
- Doshi & Hauser 2024, doi 10.1126/sciadv.adn5290
- Anderson et al., arXiv 2402.01536
- Artificial Hivemind, arXiv 2510.22954
- Kaminskas & Bridge, doi 10.1145/2926720
- Lehman & Stanley 2011
- MAP-Elites, arXiv 1504.04909
- Koestler 1964; Fauconnier & Turner 2002; de Bono 1970; Eberle 1971; Altshuller (TRIZ)
