# Combined experiment list (from 94 papers: inference.md, agents_rag.md, ir_systems.md)

Ranked by expected value for our agent; each maps to a measured failure (149 losses to Exa:
no page opened 105, stopped early 103, copycat beat official 58, had right value wrote another 38,
lists 1.7 vs 4.9 items).

| # | Experiment | Papers | Targets | Expected (inference) | Test cost |
|---|---|---|---|---|---|
| 1 | Copy-aware agreement: count copying sources once; official or 2 independent groups | Dong 2009, Li 2013 truth discovery, KBT | copycat wins, speculative check | +3–6 pts hard, $0 | free offline on saved runs, then ~$20 |
| 2 | Check every condition before stopping; field not done while its official source is unchecked | BATS, Online Data Fusion, CALM | stopped early | +2–8 pts hard, +10–20% cost | ~$20 |
| 3 | Decide which pages to open: open official/likely pages, read relevant passages | CRAG, Pandora's box (Weitzman) | never opened page | +3–6 pts hard | ~$20 |
| 4 | Writer picks from a ranked candidate-value table; code flags overrides | Search-o1, CoVe, RARR | had it, wrote another | +2–4 pts | ~$20 |
| 5 | Staged/trimmed reading: drop snippets that can't beat current best before the model reads | cascade ranking, LLMLingua, Selective Context | half of cost | −20–35% cost | free offline replay, then ~$20 |
| 6 | Find-all: parallel partitions (date/region/listing), verify each item, capture–recapture stop | WideSearch, ParallelSearch, AutoTAR/knee | lists | 1.7 → 3–4 items | ~$20 |
| 7 | Remove serial waits (task graph), hedged duplicate calls for slow requests | LLMCompiler, Tail at Scale | latency | −15–25% median, −30% p90 | ~$20 |
| 8 | Router/stop rule trained on our own logged outcomes, not prompts | RouteLLM, Adaptive-RAG, AutoMix | mixed router results | +? | needs labels we have |

Measurement rule (all three reports): run the baseline twice to measure noise (~±4 pts on 150 questions);
change one thing at a time on top of the hybrid default; confirm gains < 4 pts on the full 491.
