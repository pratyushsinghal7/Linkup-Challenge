# Why our agent lost to Exa on 149 of 490 hard questions

Per-question list with our answer, Exa's answer, gold, and a diagnosis: `results_v3/losses.csv`.

| Signal (across the 149 losses) | Count |
|---|---|
| Exa cited the official database | 125 (84%) |
| We never opened a single page (snippets only) | 105 (70%) |
| We stopped early because every field had "some" evidence | 103 (69%) |
| Official record was in our results, but the answer came from copycat sites | 58 |
| Official database never appeared in Linkup's results | 39 (26%) |
| We had the right value in our evidence but wrote a different one | 38 |
| "Find all" lists: items we returned vs items that exist | 1.7 vs 4.9 |

## Root causes (general patterns)
1. "Done" means "every field has an answer", not "every field has the right answer". Hard questions are exactly the ones where the first answer found is a copy, a rounded figure, or an older version.
2. All sources count the same. Third-party sites that copy government data (contract trackers, scraper sites, LinkedIn) outnumber the official database, so their values win.
3. We read search snippets, not the record. Database records hold exact numbers, IDs and dates that snippets cut off or round.
4. We search *about* the thing instead of going to *where it officially lives*. There is no step that asks "which database is the source of truth?" and goes there.
5. "Find all" is treated as one question. One search returns 1-2 items, and there is no loop to keep enumerating.
6. No notion of "latest": when two versions or records appear, nothing makes the agent prefer the newest official one.

About a quarter of losses are search coverage (Linkup never surfaced the official page); about three quarters are our agent's design.

## Fixes, in order of expected gain
1. Source-of-truth step: name the official database for the question and search it directly (restrict to that domain, or open the record page).
2. Verify before stopping: a field is done only when backed by an official source or two independent sources.
3. Always open the best official page and read exact values from it.
4. Rank sources when they conflict: official > reputable press > aggregators; newer > older.
5. A "keep finding more" loop for list questions.
