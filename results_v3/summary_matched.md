# Benchmark v3 (hard tasks): Linkup agent vs Exa Agent, medium effort

Compared on the 386 tasks Exa completed before both Exa keys ran out of credits.
Our agent: Sonnet 5.5 reads, Opus 5.5 writes. Gold answers come from official databases.

| | Exa | Ours |
|---|---|---|
| Accuracy | 71% | 59% |
| Fully correct | 238 | 167 |
| Answers with a wrong/made-up fact | 127 | 97 |
| Cost per task | $0.100 | $0.099 |
| Median / slowest time | 25s / 183s | 16s / 42s |

Head to head: Exa better on 114, ours better on 36, tie on 236.

Why we lost the 114 (from our traces):
- 59: reached the right official website but not the right record
- 35: the right answer was in our sources but we didn't use it
- 20: never reached the official source

Not compared (Exa ran out of credits): 105 tasks, mostly enrichment (42), honesty traps (30), multi-step calculations (19). Ours scored 78% on them.

Note: this is an early snapshot and predates the 8 December 2026 correction of question 454's answer key, which adds half a question to each side.
