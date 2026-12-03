# Customer-style benchmark (199 of a balanced 200-question sample from the 499), medium effort

| | Exa | Our default (hybrid) | Our new version B (avg of 2 runs) |
|---|---|---|---|
| Accuracy | 92.1% | 97.6% | 97.2% (97.4 / 96.9) |
| Fully correct | 171 | 186 | 184–185 |
| Answers with a made-up fact | 26 | 10 | 8–14 |
| Honesty questions fully right (46) | 30 | 45 | 45 |
| Cited page supports the value | 85% | 88% | 90% |
| Fields with no citation | 21 | 0 | 0 |
| Cost per question | $0.100 | $0.134 | $0.077 |
| Median / p90 time | 16s / 35s | 16s / 23s | 16s / 33–41s |

Answerable questions only (134): Exa 97%, ours 97% (tie). The lead comes from honesty questions:
not public 64% vs 97%, false premise 90% vs 98%, half-answerable 93% vs 100%.
Version B = site memory + smarter page opener + skip useless results + fuzzy guess-then-check + cheap reader with ~2x searches.
