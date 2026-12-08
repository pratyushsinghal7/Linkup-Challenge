# Results rebuilt from the saved runs

## Customer-style questions

### All questions (n=199)

| System | Correct | Fully right | Made-up fact | Cost/q | Median time | Slowest 10% | Searches/q |
|---|---|---|---|---|---|---|---|
| Exa low | 92.3% | 174 | 23 | $0.025 | 10s | 16s | 3.0 |
| Exa medium | 92.1% | 171 | 26 | $0.100 | 16s | 35s | 12.0 |
| Ours low | 92.7% | 167 | 12 | $0.032 | 12s | 18s | 1.1 |
| Ours medium (run 1) | 97.4% | 184 | 8 | $0.076 | 16s | 33s | 4.6 |
| Ours medium (run 2) | 96.9% | 185 | 14 | $0.079 | 17s | 41s | 5.0 |
| Ours high | 97.9% | 186 | 10 | $0.253 | 39s | 77s | 7.1 |
| Ours earlier default (Sonnet reads) | 97.6% | 186 | 10 | $0.134 | 16s | 23s | 4.1 |

Ours medium vs Exa medium: better on 25, worse on 10, tie on 164.

| Kind of question | n | Exa low | Exa medium | Ours low | Ours medium (run 1) | Ours medium (run 2) | Ours high | Ours earlier default (Sonnet reads) |
|---|---|---|---|---|---|---|---|---|
| answerable | 134 | 96% | 97% | 90% | 96% | 97% | 97% | 97% |
| false_premise | 23 | 81% | 90% | 95% | 99% | 98% | 99% | 100% |
| unanswerable | 23 | 78% | 64% | 100% | 100% | 93% | 100% | 98% |
| partial | 19 | 93% | 93% | 98% | 99% | 100% | 98% | 100% |

Honesty questions fully right (of 46): Exa low 34, Exa medium 30, Ours low 43, Ours medium (run 1) 45, Ours medium (run 2) 43, Ours high 45, Ours earlier default (Sonnet reads) 45

Citation check (bench/citations.py):
- exa_medium: cited page supports the value in 346/408 opened pages (85%); fields with no citation: 21
- linkup_medium_v4b: cited page supports the value in 357/398 opened pages (90%); fields with no citation: 0
- linkup_medium_sonnet-opus-hybrid: cited page supports the value in 360/411 opened pages (88%); fields with no citation: 0

## The 30 sample tasks

### All tasks (n=30)

| System | Correct | Fully right | Made-up fact | Cost/q | Median time | Slowest 10% | Searches/q |
|---|---|---|---|---|---|---|---|
| Exa low | 89.4% | 26 | 3 | $0.025 | 16s | 32s | 3.0 |
| Exa medium | 89.4% | 26 | 4 | $0.100 | 19s | 32s | 12.0 |
| Exa high | 93.3% | 27 | 2 | $0.500 | 10s | 25s | 60.0 |
| Ours low | 92.5% | 27 | 5 | $0.030 | 11s | 19s | 1.0 |
| Ours medium | 95.0% | 28 | 2 | $0.040 | 14s | 20s | 1.9 |
| Ours high | 100.0% | 30 | 2 | $0.152 | 32s | 64s | 4.3 |
| Earlier default, run 1 | 100.0% | 30 | 4 | $0.096 | 14s | 19s | 2.8 |
| Earlier default, run 2 | 95.8% | 28 | 3 | $0.096 | 13s | 19s | 2.8 |

### Model pairs, first version

| Reader → writer | Low: correct | Medium: correct | Medium: cost/q |
|---|---|---|---|
| Haiku → Haiku | 87% | 95% | $0.016 |
| Haiku → Sonnet | 91% | 96% | $0.028 |
| Haiku → Opus | 94% | 91% | $0.045 |
| Haiku → Fable | 92% | 100% | $0.074 |
| Sonnet → Sonnet | 96% | 98% | $0.078 |
| Sonnet → Opus | 97% | 98% | $0.092 |
| Haiku → GPT-5.6 Sol | 92% | 97% | $0.014 |
| GPT-5.6 Luna → Sol | 93% | 94% | $0.012 |
| GPT-5.6 Luna → Opus | 90% | 92% | $0.038 |

## Hard official-database questions

### Full set (n=490)

| System | Correct | Fully right | Made-up fact | Cost/q | Median time | Slowest 10% | Searches/q |
|---|---|---|---|---|---|---|---|
| Exa medium | 74.5% | 319 | 148 | $0.100 | 26s | 68s | 12.0 |
| Ours, earlier version | 65.1% | 246 | 116 | $0.125 | 16s | 25s | 5.3 |
| Ours, final version | 62.2% | 231 | 122 | $0.094 | 26s | 50s | 7.8 |
| Ours, first benchmarked version | 63.0% | 225 | 112 | $0.113 | 17s | 24s | 4.8 |

Final version vs Exa: better on 42, worse on 146, tie on 302.

| Question type | n | Exa | Ours earlier | Ours final | Points the final version loses |
|---|---|---|---|---|---|
| niche_software_releases | 60 | 46% | 43% | 22% | +2.9 |
| exhaustive_lists | 60 | 45% | 25% | 25% | +2.4 |
| federal_contracts | 49 | 92% | 81% | 72% | +2.0 |
| french_registry | 20 | 100% | 68% | 74% | +1.1 |
| multi_hop_computed | 19 | 95% | 72% | 71% | +0.9 |
| enrichment_rows | 43 | 98% | 96% | 91% | +0.6 |
| eu_tenders_local_language | 70 | 80% | 75% | 76% | +0.6 |
| early_signals_form_d | 27 | 100% | 91% | 91% | +0.5 |
| point_in_time_filings | 6 | 67% | 33% | 33% | +0.4 |
| new_clinical_trials | 30 | 93% | 88% | 88% | +0.3 |
| kyb_ownership | 5 | 100% | 60% | 70% | +0.3 |
| nih_grants | 40 | 38% | 31% | 35% | +0.2 |
| fda_clearances | 21 | 99% | 93% | 95% | +0.2 |
| breaking_news | 1 | 100% | 100% | 100% | +0.0 |
| point_in_time | 1 | 100% | 100% | 100% | +0.0 |
| deep_documents | 1 | 0% | 0% | 0% | +0.0 |
| non_english | 1 | 100% | 100% | 100% | +0.0 |
| filing_figures | 6 | 75% | 75% | 79% | -0.1 |
| honesty_traps | 30 | 75% | 76% | 76% | -0.1 |

### Practice set by effort level (n=150)

| System | Correct | Fully right | Made-up fact | Cost/q | Median time | Slowest 10% | Searches/q |
|---|---|---|---|---|---|---|---|
| Exa low | 64.5% | 76 | 63 | $0.025 | 10s | 19s | 3.0 |
| Exa medium | 69.2% | 83 | 55 | $0.100 | 29s | 85s | 12.0 |
| Ours low | 44.4% | 33 | 49 | $0.032 | 12s | 27s | 1.4 |
| Ours medium | 55.6% | 54 | 49 | $0.091 | 24s | 46s | 7.7 |
| Ours high | 56.6% | 66 | 46 | $0.251 | 66s | 131s | 10.5 |

### Every experiment on the practice set

| Experiment | n | Correct | Cost/q | Median time |
|---|---|---|---|---|
| Exa medium | 150 | 69.2% | $0.100 | 29s |
| Earlier default, run 1 | 150 | 56.8% | $0.120 | 17s |
| Earlier default, run 2 (identical) | 150 | 52.3% | $0.124 | 19s |
| 3 official-source loop, 1st try | 79 | 48.6% | $0.159 | 25s |
| 3 official-source loop, 2nd try | 79 | 54.1% | $0.181 | 26s |
| 4 picker + early stop + cache | 79 | 51.5% | $0.164 | 22s |
| 6 guess-then-check, strict | 150 | 52.2% | $0.118 | 18s |
| 6 guess-then-check, fuzzy | 150 | 53.1% | $0.117 | 17s |
| 6 guess-then-check, loose | 150 | 54.7% | $0.115 | 17s |
| 7 count copies once | 150 | 53.2% | $0.161 | 24s |
| 8 check before stopping | 150 | 55.8% | $0.218 | 36s |
| 9 open pages more often | 150 | 54.2% | $0.148 | 21s |
| 10 ranked answer table | 150 | 52.9% | $0.125 | 16s |
| 11 drop useless results | 150 | 53.2% | $0.120 | 17s |
| 12 list slices | 150 | 55.2% | $0.152 | 17s |
| 13 no waits + resend | 150 | 56.7% | $0.139 | 17s |
| 15 smarter page opener | 150 | 54.0% | $0.132 | 18s |
| 15 + open pages | 150 | 53.4% | $0.162 | 25s |
| 16 site memory + cheap wins (A) | 150 | 56.7% | $0.131 | 21s |
| 14+16 final version (B) | 150 | 55.6% | $0.091 | 24s |
| final version, re-run 4 Dec | 150 | 52.9% | $0.090 | 26s |
| 19 final + the site's own search (4 Dec) | 150 | 57.2% | $0.098 | 35s |

### Why we lost: 149 questions where Exa beat the first benchmarked version

| Cause | Questions | Share |
|---|---|---|
| Exa cited the official database | 125 | 84% |
| We never opened a page | 105 | 70% |
| We stopped as soon as every field had some answer | 103 | 69% |
| Official record in our results, answered from a copy | 58 | 39% |
| Official source never appeared in any Linkup result | 39 | 26% |
| We had the right value in evidence and wrote a different one | 38 | 26% |

Identical re-run, no changes: questions lost to Exa went 33% → 44% (n=109); the others went 78% → 74% (n=257).

## Totals across the saved runs

- Our agent: 7,098 runs, $854 at list price (Claude $627, Linkup $227; 38,273 searches, 11,963 page opens)
- Exa Agent: 1,129 runs, $96
