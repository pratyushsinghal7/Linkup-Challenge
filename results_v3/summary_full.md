# Benchmark v3 (hard tasks): Linkup agent vs Exa Agent, medium effort — full run

490 of 491 tasks compared (1 French-registry task: Exa key 3 ran out of credits).
Our agent: Sonnet 5.5 reads, Opus 5.5 writes. Gold answers come from official databases.

| | Exa | Ours |
|---|---|---|
| Accuracy | 75% | 63% |
| Fully correct | 319 | 225 |
| Answers with a wrong/made-up fact | 148 | 112 |
| Cost per task | $0.100 | $0.113 (models $0.089 + Linkup $0.025) |
| Median / slowest time | 26s / 183s | 17s / 42s |

Head to head: Exa better on 149, ours better on 48, tie on 293.
Honesty traps: tie at 75%. Biggest gaps: "find all" lists (45% vs 25%), French registry (100% vs 72%), multi-step calculations (95% vs 70%), fundraising filings (100% vs 84%).

Updated 8 December 2026 after the answer key for question 454 was corrected (see "Choices that help us" in the README).
