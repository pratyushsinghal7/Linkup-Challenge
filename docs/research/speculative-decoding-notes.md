# Speculative decoding (Leviathan, Kalman, Matias — ICML 2023, arXiv 2211.17192) → research agent

Read in full (13 pages incl. appendix). Key mechanics:
- Small cheap "draft" model guesses the next γ tokens; the big "target" model checks all guesses in ONE
  parallel pass; keep the longest accepted prefix, fix the first rejected token with the target's own choice.
- Output is exactly what the big model alone would produce (speculative sampling, App. A.1). Worst case is
  never more serial big-model steps than normal: every pass yields ≥1 token.
- Speed depends on α (how often drafts are accepted) and c (draft cost / target cost):
  speedup = (1 − α^(γ+1)) / ((1 − α)(γc + 1)). Pick γ (guesses per pass) from α and c (Fig. 3).
- Pays with extra total compute (rejected drafts are wasted) to buy lower latency; only worth it when the
  bottleneck is serial latency and spare parallel capacity exists (memory-bound regime).
- Even trivial drafters help: bigram α≈0.2 → 1.25×; "copy from context" drafters work for repeated text.
- Extensions noted: adapt γ per step by predicting acceptance (up to ~60% more); "lenience" (accept
  near-misses, bounded deviation) → 2.5× → 5×; hierarchical drafting (drafter sped up by an even cheaper
  drafter); beam-search variant (draft wide beam, verify top-w); general "run f and g in parallel when f
  produces g's input" (speculative pipelines).

## Mapping
| Speculative decoding | Our research agent |
|---|---|
| Token | One field / fact (or one research step) |
| Serial big-model steps (latency) | Serial rounds: plan → search → read → reflect → search → read → write |
| Target model Mp | Expensive verified path: official record + Sonnet read + Opus write |
| Draft model Mq | Cheap guess: cache, URL pattern, Haiku from memory, Linkup structured answer |
| Parallel verification pass | One batch of searches/fetches + one read that checks all drafted fields at once |
| Accept / reject + correct | Keep fields the evidence confirms; send only rejected fields to the full loop |
| α (acceptance rate) | Share of drafted fields that verify; measurable per question type |
| γ (guesses per pass) | How many fields / URLs / queries to speculate per round |
| c (cost ratio) | Draft (~1 s, ~$0.001) vs full round (~8–10 s, ~$0.05) |
| Lenience | How strict "verified" is: one agreeing source vs official record (= effort knob) |
| Beam search variant | Find-all lists: draft many candidates, verify each in parallel |
| f/g speculative pipeline | Fire likely next searches/fetches before the planner/reflect decides |

## Where the analogy breaks
- Our verifier is not perfect: a wrong draft can be "confirmed" by a copycat page that repeats it. The
  verification must use independent evidence (official record or two independent sites) and must not
  search with the drafted value as bait.
- No exact-output guarantee; the guarantee becomes "every final value is backed by evidence", same as now.
