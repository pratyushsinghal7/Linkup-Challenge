# Benchmark v3: 491 tasks that a normal search agent fails

**Rule:** a task is in only if a normal search agent cannot answer it. Every task was attempted by Claude Sonnet with web search (5 searches). Tasks it answered fully were dropped. Tasks where it ran out of searches were retried with 10 searches and more thinking, and dropped if solved (30 were).

**Why these tasks:** paying customers of Exa, Parallel, Tavily and autumn.ai buy deep research for data that is new, buried in databases, scattered, or in other languages (see `.context/competitor-customers.md`). Gold answers come straight from the official source, so they are exact.

| Category | Tasks | Where the answer lives |
|---|---|---|
| EU tenders (in 15 languages) | 70 | EU tender database (TED), last 3 weeks |
| Niche software releases | 60 | PyPI / GitHub, released in the last days |
| "Find all" lists | 60 | FDA, NIH and SEC records for a recent window |
| Federal contracts | 49 | USAspending |
| Enrichment (3 rows each) | 43 | SEC Form D, FDA, NIH, USAspending |
| NIH grants | 40 | NIH RePORTER |
| Honesty traps (false premise, half-answerable, not public) | 30 | built on real obscure records |
| New clinical trials | 30 | ClinicalTrials.gov, last 30 days |
| Early fundraising signals | 27 | SEC Form D, last 30 days |
| FDA device clearances | 21 | FDA 510(k) database |
| French company register | 21 | INSEE / annuaire-entreprises |
| Multi-step calculations | 19 | two SEC filings plus a calculation |
| Other (filings, ownership, past dates, deep documents, news) | 21 | SEC, GLEIF, primary documents |

Columns: `gold_json` is the verified answer; `source_urls` is where it lives; `why_hard` says why search misses it; `baseline_score` is how the normal agent did.

How tasks were found and what was learned: `bench/build_db_tasks.py`, `bench/db/learnings.md`.

Known weakness of the "not public" traps: two questions (453, 454) ask who led a funding round, with the key built from the SEC Form D alone. A Form D has no field for a lead investor, so its silence does not prove the lead is not public. On 8 December 2026 the key for 454 was corrected to "Cometa" (named in the press; the question is now half-answerable) and that question was re-graded in every saved run. 453 was checked and no public source names a lead, so its key stands.
