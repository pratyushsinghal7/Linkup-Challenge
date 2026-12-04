# Classical search, IR and systems papers → ideas for the Linkup research agent

Written 2026-12-02. Notes from primary sources (PDFs downloaded and read, unless marked otherwise).

Labels used throughout:
- **[P]** = published result, stated in the paper. Numbers are copied from the paper text.
- **[I]** = my inference or proposal. These are not results from the paper.
- "Read via ..." = I could not get the original PDF and read a faithful secondary source instead.

## 0. Our agent, and the loss data the mapping is aimed at

Facts about our system:
- Linkup `/search` costs $0.005 and takes about 2s. `/fetch` costs $0.001–0.005 and takes about 0.5s.
- Claude does the reading and writing. Reading snippets is about half the cost.
- The pipeline is: plan → search → extract (Haiku) → verify quotes → gap rounds → write (Opus).
- v2b already adds four things:
  - trust tiers (official > reputable > unknown > copycat)
  - source-map routing to official domains
  - a speculative prefetch of the top 2 official snippets
  - a fact/route cache with a TTL that depends on the field
- In v2b, a field is "confirmed" in one of two ways:
  - an official-tier source backs it, or
  - **two different domains agree** (`agent_v2.confirmed_slots`). This is naive voting.
- v3 extras measured *worse* and are off by default: the easy/hard picker, the same-record check, early stop, and answer-from-cache.

Loss diagnosis from `results_v3/loss_diagnosis.md`, covering 149 losses to Exa:

| Signal | Count |
|---|---|
| Exa cited the official database | 125 (84%) |
| We never opened a single page (snippets only) | 105 (70%) |
| We stopped early because every field had "some" evidence | 103 (69%) |
| The official record was in our results, but the answer came from copycat sites | 58 |
| The official database never appeared in Linkup results | 39 (26%) |
| We had the right value in our evidence but wrote a different one | 38 |
| "Find all" lists: items we returned vs items that exist | 1.7 vs 4.9 |

Every mapping below aims at one of those rows.

---

## 1. Tail latency and redundancy

### 1.1 Dean & Barroso, "The Tail at Scale", CACM 56(2), 2013
URL: https://www.barroso.org/publications/TheTailAtScale.pdf

**Mechanism**

Fan-out systems should tolerate slow components instead of trying to remove them:
- **Hedged requests.** Send the request to one replica. If it is still outstanding after the 95th-percentile expected latency, send a second copy and use whichever answers first.
- **Tied requests.** Enqueue the request on two servers that know about each other. When one starts executing, it cancels the other.
- **Micro-partitions** and **selective replication** of hot items.
- **Latency-induced probation.** Stop sending to slow servers, but keep sending shadow requests so they can come back.
- **"Good enough" results.** Return once a sufficient fraction of leaves has answered, and skip nonessential subsystems (ads, spelling) that are late.
- **Canary requests.** Send to 1–2 leaves before fanning out to thousands.

**Bottleneck:** at high fan-out, the slowest component sets end-to-end latency.

**Results [P]**
- With 100 servers whose 99th percentile is 1s, 63% of user requests take more than 1s.
- Waiting for the slowest 5% of leaf requests accounts for half of the total 99th-percentile latency (140ms vs 70ms).
- Hedging after the p95 latency limits extra load to about 5%.
- BigTable test reading 1,000 keys across 100 servers, hedged after 10ms:
  - 99.9th-percentile latency fell from 1,800ms to 74ms
  - only 2% more requests were sent
- Tied requests with a 1ms delay:

  | Percentile | Change |
  |---|---|
  | median | −16% |
  | p90 | −24% |
  | p99 | −37% |
  | p99.9 | −38% |

  Disk-utilization overhead was below 1%.

**Mapping to our agent [I]**
- A run is a small fan-out: about 3–6 searches, 0–4 fetches and several LLM calls. The serial chain (plan → search → read → reflect → search) is the main latency cost. Variance comes second.
- Directly usable:
  1. Hedge `/fetch` and `/search` at their own p95, taken from our traces. A fetch costs at most $0.005, so a hedge rarely costs anything.
  2. "Good enough" per round: move to extraction when k of n searches have returned, and fold late results into the next round instead of waiting.
  3. Treat the planner as a nonessential subsystem. The initial search already runs during planning, so if the plan is late, proceed without it.
  4. Probation per domain: if a domain's fetches keep timing out or need `renderJs`, switch to its snippet or a mirror for the rest of the run.
- Hedging LLM calls is possible but costs more. Hedge only the writer call, only above its p95, and only when the token count is small.

### 1.2 Vulimiri et al., "Low Latency via Redundancy", CoNEXT 2013
URL: https://conferences.sigcomm.org/co-next/2013/program/p283.pdf

**Mechanism:** replicate every operation across diverse resources and take the first result. The paper also gives a cost model for when this helps.

**Bottleneck:** unpredictable delay, such as cache misses, loss or slow servers.

**Results [P]**
- Replication reduces mean latency as long as server-side load stays below a threshold. The threshold always lies between 25% and 50% utilization.
- Empirically, mean latency fell up to 2× and the tail up to 8×.
- When client-side costs are counted (DNS), median end-to-end latency fell up to 38%.

**Mapping [I]**
- We are a tiny client on a large provider, so we are far below any load threshold. Redundancy is almost free in latency terms.
- The only real cost is dollars, and fetches are the cheapest operation we have.
- One useful form of redundancy: run the same query in Linkup "standard" mode and with the official-domain filter in parallel. We already do this partly.

---

## 2. Prefetching and speculation

### 2.1 Patterson et al., "Informed Prefetching and Caching" (TIP), SOSP 1995
URL: https://www.pdl.cmu.edu/PDL-FTP/TIP/SOSP15.pdf

**Mechanism**
- Applications disclose future accesses as hints, and the OS prefetches them.
- A **cost-benefit model** decides where each buffer goes:
  - prefetching hinted blocks
  - caching hinted blocks for reuse
  - LRU caching for unhinted accesses
- Prefetch only far enough ahead to hide I/O latency (the "prefetch horizon").

**Bottleneck:** serial I/O stalls, while the hardware parallelism (disk arrays) sits unused.

**Results [P]**
- Informed prefetching reduced execution time by 20–83% across text search, visualization, database queries, speech recognition and linking.
- Informed caching reduced execution time by up to 42%.

**Mapping [I]**
- The planner is the "application" and its plan is the hint: "these will be the official domains and record URLs".
- Today the plan produces searches and we wait. TIP says to turn every *disclosed* future access into an immediate prefetch:
  - record URLs built from identifiers
  - the official domain's search page
  - the top 2–4 official snippets' pages
- Then allocate the *reading* budget, which is the expensive part, by cost-benefit.
- The key asymmetry for us: fetching costs about $0.001–0.005 and 0.5s, while reading costs Haiku tokens.
- Recommendation: prefetch aggressively, and read selectively (see cascades in §3).
- We already prefetch 2 official pages (`prefetch:speculative`). TIP argues for a larger horizon (4–6 pages) because an unread prefetch costs almost nothing.

### 2.2 Padmanabhan & Mogul, "Using Predictive Prefetching to Improve WWW Latency", CCR 1996
URL: https://www.microsoft.com/en-us/research/uploads/prod/2021/01/ccr-july96.pdf

**Mechanism**
- The server builds a **dependency graph**. An arc A→B is weighted by P(B is requested within a w-access window after A).
- The client prefetches B when the arc weight is above a threshold p.

**Bottleneck:** user-perceived latency, which is bounded by propagation delay.

**Results [P]**
- Average access time fell to about 0.8s with a 25% increase in network traffic.
- Doubling bandwidth without prefetching only reached about 1s.
- In general, the latency reduction cost a similar fraction of extra traffic.

**Mapping [I]**
- Learn a **route dependency graph** across runs:

  ```
  (question type, first-hit domain or URL pattern) → next page that was opened and supplied verified evidence
  ```

  Examples:
  - `usaspending.gov/search` → `usaspending.gov/award/{id}`
  - a `sec.gov` EDGAR search → a filing index → the document
  - a copycat page with an NCT id → `clinicaltrials.gov/study/{id}`
- Prefetch the successor when the learned weight is above p.
- Our cache already stores "the URL that answered each field". This generalizes it from exact URLs to **URL templates** (arc weights).
- This is branch prediction for research hops: predict the next hop, run it speculatively, and discard it if wrong.

---

## 3. Cascade ranking and early termination (pruning what we read)

### 3.1 Broder et al., "Efficient Query Evaluation using a Two-Level Retrieval Process" (WAND), CIKM 2003
URL: https://research.ibm.com/publications/efficient-query-evaluation-using-a-two-level-retrieval-process (DOI 10.1145/956863.956944).

Read via: the abstract and secondary descriptions. The full PDF was not retrievable.

**Mechanism**
- Each term has a precomputed **upper bound** on its score contribution.
- Weak-AND sums the upper bounds of the terms a document contains. Only if that sum can beat the current top-k threshold θ is the document fully scored.
- θ rises as better documents are found, so pruning becomes more aggressive over time.

**Bottleneck:** full scoring of every candidate.

**Results [P, abstract]:** full evaluations fell by more than 90%, with almost no loss in precision or recall, on TREC Web Track data.

**Mapping [I]**
- "Full evaluation" in our system is *an LLM reading a source*.
- Give every source a cheap **upper bound** on how much it could change the answer, computed in code:
  - its tier cap (official can set the answer; copycat can at most corroborate)
  - whether the snippet contains a token of the slot's type (date, money, ID, person name)
  - query-term overlap
  - recency
- Keep a per-slot threshold θ: the posterior of the current best value (§5).
- **Read a source only if its upper bound can beat θ.** Once an official record fixes a slot, skip reading the aggregator snippets for that slot.

### 3.2 Ding & Suel, "Faster Top-k Document Retrieval Using Block-Max Indexes" (BMW), SIGIR 2011
URL: https://research.engineering.nyu.edu/~suel/papers/bmw.pdf

**Mechanism**
- Store a maximum score per block of postings (about 64 documents), not one per whole list.
- Upper bounds become much tighter, so whole blocks are skipped. The method is safe: results are identical to exhaustive evaluation.

**Results [P]:** average query time on the TREC 2006 log.

| Method | Time |
|---|---|
| exhaustive OR | 210.6 ms |
| WAND | 50.1 ms |
| BMW | 8.89 ms |
| exhaustive AND | 6.56 ms |

BMW nearly closes the disjunctive/conjunctive gap.

**Mapping [I]**
- Tighter bounds mean much more pruning. Bounds per *source* (tier) are loose.
- Bounds per **(domain × slot type)** block, learned from past runs, are tighter. For example:
  - "linkedin.com never supplies a correct contract value"
  - "pappers.fr supplies correct SIREN but stale directors"
- Our cache already learns site trust. Making it per slot type is the BMW move.

### 3.3 Wang, Lin & Metzler, "A Cascade Ranking Model for Efficient Ranked Retrieval", SIGIR 2011
DOI 10.1145/2009916.2009934. Read via Lidan Wang's thesis (UMD), ch. 5, which contains the same paper: https://drum.lib.umd.edu/items/92ecf5c9-fb23-44fb-a373-ce27d591bd24

**Mechanism**
- A sequence of stages ⟨pruning function J_t, ranker H_t⟩. Each stage is more expensive and sees fewer documents.
- The stages are learned with a boosting objective that trades effectiveness against cost.

**Bottleneck:** running an expensive ranker over candidates that are mostly irrelevant.

**Results [P]**
- Effectiveness was equal to or slightly better than AdaRank (a monolithic boosted ranker) on NDCG@20 and P@20.
- The cascade was faster than AdaRank by 32.7% (Wt10g), 48.7% (Gov2) and 34.7% (ClueWeb).
- Gains were larger on larger collections.

**Mapping [I]:** our reading step should be an explicit cascade.

| Stage | Who reads | What it does | Cost |
|---|---|---|---|
| 0 | code | tier, type-token regex, identifier match, date | $0 |
| 1 | Haiku | top snippets that survive stage 0 | |
| 2 | Haiku/Sonnet | *only relevant passages* (selected by BM25 or regex in code) of fetched full pages, never the whole page | |
| 3 | Opus | the writer sees only the fused value table (§5), not raw sources | |

Reading is about half our cost, so a 30–50% cut in tokens read is worth roughly $0.02–0.03 per question.

---

## 4. Federated search and source selection

### 4.1 Si & Callan, "Relevant Document Distribution Estimation for Resource Selection" (ReDDE), SIGIR 2003. Includes CORI (Callan et al. 1995) as the baseline.
URL: https://www.cs.cmu.edu/~callan/Papers/sigir03-lsi.pdf

**Mechanism**
- CORI ranks databases with a tf.idf-like belief over sampled term statistics. It ignores database size.
- ReDDE:
  1. Pools query-based samples from every database into a centralized sample index.
  2. Runs the query on it.
  3. Credits each top-ranked sampled document with N_db / N_sample real relevant documents.
  4. Ranks databases by the estimated *number of relevant documents* they hold.
- Database size is estimated by **sample–resample** (capture–recapture style).

**Bottleneck:** choosing which of many sources to query when you cannot query all of them.

**Results [P]**
- CORI does poorly when collections mix small and very large databases.
- ReDDE is always at least as effective as CORI in resource ranking and gives better document rankings.
- The size estimates were more accurate for large databases than a competing method's.

**Mapping [I]**
1. **Source selection per question type.** Our "databases" are the official registries plus the open web. Rank candidate official domains by the expected number of answer-bearing records, not by name match. The planner's `official_sites` list could be re-ranked by a learned per-domain yield (verified evidence per search), which is the ReDDE idea.
2. **Capture–recapture for "find all".** Run two *independent* query families (for example, official-domain search vs open-web search with different phrasing). Then:
   - n1 = items found by family 1
   - n2 = items found by family 2
   - m = items found by both
   - estimated total N̂ ≈ n1·n2 / m (Lincoln–Petersen)

   If N̂ is much larger than the number found, keep going. This gives a quantitative stopping signal for list questions, where we return 1.7 vs 4.9.

---

## 5. Truth discovery, source reliability and copy detection (most relevant section)

### 5.1 Yin, Han & Yu, "Truth Discovery with Multiple Conflicting Information Providers on the Web" (TruthFinder), KDD 2007
URL: http://hanj.cs.illinois.edu/pdf/kdd07_xyin.pdf

**Mechanism**
- An iterative fixpoint. A site's trustworthiness t(w) is the average confidence of its facts. A fact's confidence comes from the trust scores τ(w) = −ln(1−t(w)) of the sites that provide it.
- Extras:
  - **Implication between facts.** Similar facts support each other; "Holtzblatt" partially supports "Karen Holtzblatt".
  - **Dampening factor γ = 0.3**, because sources are not independent.
  - A logistic confidence function.
- t0 = 0.9 initially. Convergence takes about 4 iterations.

**Bottleneck:** majority voting and PageRank-style authority do not identify correct facts.

**Results [P]**
- Book-author data from AbeBooks: 1,265 books, 894 bookstores, 34,031 listings. Correct out of 100 gold books:

  | Method | Correct |
  |---|---|
  | Voting | 71 |
  | TruthFinder | 85 |
  | Barnes & Noble's own site | 64 |

- Average accuracy of the top bookstores: 0.925 when ranked by TruthFinder trust, vs 0.789 for the top bookstores by Google rank.
- Powell's (Google rank 3) had accuracy 0.654.

**Mapping [I]**
- Popularity ≠ accuracy. The sites that rank highest in search are often wrong on details, which is our copycat problem exactly.
- **Implication** matters for us:
  - a rounded "$2.3M" should *support* "$2,312,450" from the official record, not conflict with it
  - "2025" supports "2025-03-14"
  - when a finer-grained official value exists, the writer should pick it (the "finer granularity" error class in §5.4)
- Our learned site trust (`cache.trust_adjust`) is a crude TruthFinder. It should be updated from *agreement with official values*, not from final-answer grades alone.

### 5.2 Dong, Berti-Equille & Srivastava, "Integrating Conflicting Data: The Role of Source Dependence", VLDB 2009
URL: https://lunadong.com/publication/dependence_vldb.pdf

**Mechanism**
- Bayesian copy detection between pairs of sources. The key observation: **sharing the same *false* value is rare for independent sources.**
- For two sources, split shared objects into:
  - Ō_t: same true value
  - Ō_f: same false value
  - Ō_d: different values

  Then compute P(dependent | data) using:
  - n = number of false values in the domain
  - c = probability that a copier copies a given value (default 0.8)
  - ε = error rate
  - α = prior on dependence (0.2)
- **Vote discounting.** A source that copies from d others contributes (1−c)^d. In general, its vote is multiplied by I(S) = Π_{S'∈Pre(S)} (1 − c·P(S∼S')).
- Iterate: truth ↔ dependence ↔ source accuracy. The **direction** of copying is inferred from accuracy asymmetry.
- Extensions: value similarity (SIM) and a non-uniform false-value distribution.

**Bottleneck:** "a lie told often enough becomes the truth". Copiers outvote the original.

**Results [P]**
- Synthetic data: DEPEN detects copiers and gets about the same precision as if the copiers did not exist. ACCU reaches 1.0 when an authority source exists.
- Accuracy-aware methods *without* dependence (ACCUNODEP, TF, TFNODAM) can do **worse than naive voting** when copying exists. Trusting "accurate" sources amplifies copied errors.
- Precision is insensitive to α, ε and n, but sensitive to c. Re-estimating c each round fixes this.
- AbeBooks: 877 stores, 1,263 books, 24,364 listings. Precision:

  | Method | Precision |
  |---|---|
  | NAIVE | .71 |
  | NAIVESIM | .74 |
  | ACCUNODEP | .79 |
  | DEPEN | .83 |
  | TF | .83 |
  | ACCU | .87 |
  | SIM | .89 |

  SIM is +25.4% over naive.
- On 143 books where ACCU and NAIVE disagreed, ACCU was right on 119 and NAIVE on 15.
- 508 likely-dependent store pairs were found.
- The most-copied stores had average accuracy of only .75. Naive voting over just those big, often-copied stores gave **.58**.

**Mapping [I]**
- This is our copycat problem.
- Today `confirmed_slots` treats "two different domains agree" as confirmation. That is NAIVE voting over domains.
- Contract trackers, data scrapers, LinkedIn mirrors and press-release reposts are copiers. Two of them agreeing is often *one* source counted twice. Worse, when they share an **outdated or rounded** value, that shared false value is *strong copy evidence*.
- Cheap signals of copying we can compute without extra calls:
  - near-identical text around the value (MinHash/shingle Jaccard over a ±200-character window)
  - identical rare formatting of the value
  - the same identifier list or the same item order in lists
  - explicit "Source: X" or "according to X" attributions
  - the same URL template or page generator
  - both disagreeing with an official value in the *same way*
- Then:
  - collapse each dependent cluster into one vote (or discount by (1−c)^d)
  - never let a cluster of copiers "confirm" a slot
  - when copiers disagree with an official source, flag the official as the original and the copiers as stale

### 5.3 Dong et al., "Knowledge-Based Trust: Estimating the Trustworthiness of Web Sources" (KBT), VLDB 2015
URL: https://www.vldb.org/pvldb/vol8/p938-dong.pdf

**Mechanism**
- Source trust is endogenous: it is the fraction of a source's facts that are correct.
- Facts are automatically extracted (Knowledge Vault, 16 extractors). Extractors make mistakes, so a **multi-layer model** jointly estimates:
  1. whether each extraction is correct (did the page really say it?), C_wdv
  2. whether each value is true, V_d
  3. source accuracy A_w and extractor precision and recall
- Accuracy is initialized from authoritative data so the iteration converges well. Sources are split or merged by granularity (page → site) when data is sparse.

**Bottleneck**
- PageRank measures popularity, not correctness.
- Single-layer truth discovery blames the *source* for *extractor* errors, which are far more common.

**Results [P]**
- 2.8B triples; trust estimated for 119M webpages and 5.6M websites.
- On Knowledge Vault data, MULTILAYER+ vs SINGLELAYER+:

  | Metric | MULTILAYER+ | SINGLELAYER+ |
  |---|---|---|
  | AUC-PR | .693 | .630 |
  | squared loss on values | .054 | .063 |

- KBT and PageRank are "almost orthogonal":
  - Of 100 sampled high-KBT sites, 85 were truly trustworthy, but only 20 of those had PageRank > 0.5.
  - Of 15 popular gossip sites, 14 were in the top 15% by PageRank, yet all 15 were in the bottom 50% by KBT.
- The authors list "some websites scrape data from other websites" as needing copy detection. That is our case.

**Mapping [I]**
1. **Separate extraction error from source error.** In our pipeline, Haiku is the extractor. When the official page "disagrees" with aggregators, the first suspect should be *our extraction* (a truncated snippet, the wrong table row, a rounded figure), not the official source.
   - Concrete action: on any conflict involving a tier-3 source, re-extract from the *full page* (fetch) with a second extractor, Sonnet or a different prompt.
   - Our verbatim-quote check verifies that a quote exists, not that it is the *right* row or entity.
2. **Initialize trust from authority.** Tiers serve as KBT's authoritative initialization. Then update per (domain × slot type) from agreement with official-record values across runs, not from popularity.
3. **Aggregate trust at the right granularity:** page → path pattern → domain. For example, `sec.gov/Archives/...` filings vs `sec.gov/news/...` press pages.

### 5.4 Li, Dong, Lyons, Meng & Srivastava, "Truth Finding on the Deep Web: Is the Problem Solved?", VLDB 2013
URL: https://www.vldb.org/pvldb/vol6/p97-li.pdf

**Mechanism:** an empirical study of Stock (55 sources) and Flight (38 sources) data, plus a head-to-head comparison of 16 fusion methods.

**Results [P]**
- For 70% of data items, more than one value is provided. Causes:
  - about 50% semantic or instance ambiguity
  - **20% out-of-date data**
  - 30% pure errors
- Only 70% of correct values are provided by a majority of sources. Over 10% of correct values are *not even provided by more sources than any alternative*.
- Authoritative sources are good but imperfect:

  | Source | Accuracy | Coverage |
  |---|---|---|
  | Google Finance | .94 | .82 |
  | Bloomberg | .83 | |
  | Orbitz | .98 | .87 |
  | Airport sites | .94 | .03 |

- Copying was observed: claimed partnerships, embedded query interfaces, query redirection. Copy groups had accuracy .53–.93. In the Flight domain, **removing copiers and keeping one source per group raised the precision of dominant values from .864 to .927**.
- The best fusion method found correct values for about 96% of items. ACCUCOPY was best for Flight (.943 precision). Results:
  - ACCUFORMATATTR is +2.4% over VOTE on Stock
  - copy-aware methods are best on Flight
  - given sampled trust, ACCUCOPY is best overall
- **When sources are added in order of recall, fusion recall peaks at the 5th source and then gradually *decreases*.**
- On Stock, the best single source matched the best fusion recall (.93).
- Error analysis of the best method's mistakes:
  - picked a finer-granularity value (actually correct)
  - imprecise trust
  - **"not considering correct copying"**
  - similar false values
  - a false value from a high-accuracy source

**Mapping [I]**
- This is close to our setting: official registries vs aggregators. Five lessons:
  1. Majority voting misses about 30% of truths.
  2. Removing copiers gives about +6 points of precision on its own.
  3. More sources can hurt.
  4. The best authoritative source alone is often as good as fusion, which supports "go to the record".
  5. About 20% of conflicts are staleness, which matches our "stale latest" weakness.

### 5.5 Liu, Dong, Ooi & Srivastava, "Online Data Fusion" (SOLARIS), VLDB 2011
URL: https://www.vldb.org/pvldb/vol4/p932-liu.pdf

**Mechanism**
- Probe sources one at a time, in an order chosen offline. After each probe, re-fuse incrementally with copy-aware vote counting.
- For each item, show three probabilities for the current answer:
  - **expected**: the probability given what has been probed
  - **max**: if all unprobed sources supported it
  - **min**: if all unprobed sources opposed it
- **Stop** retrieving for an item when the current answer cannot be overturned. The practical condition is min P(v1) > max P(any other value).
- Source ordering: put accurate, high-coverage sources first. The "pragmatic" ordering handles copiers probed before the sources they copy.

**Bottleneck:** offline fusion is slow; users want early, correct answers and early termination.

**Results [P]** (AbeBooks, 100 sources, 100 books, 774 copying pairs)
- Correct answers appear after a few probes: in the worked example, after 3 sources instead of 8.
- PRAGMATIC beats ACCU early (on average 12 more correct values between sources 14 and 32). It beats CONSERVATIVE by 15.2 more correct values from the 13th source on.
- The number of correct answers *drops* when the last 32, very-low-accuracy sources are probed (accuracy as low as 0.005).
- Naive re-fusion CPU time was 2 orders of magnitude more than PRAGMATIC.

**Mapping [I]:** this is the exact algorithm for "when to stop" per slot.

Our early-stop experiment in v3 failed because it stopped when *confident*. SOLARIS stops only when *the unprobed sources could not change the answer*. That is a different and safer rule:
- If an official source for this slot exists in the source map and has **not been probed** (searched or fetched), then max P(alternative) stays high, so **do not stop**.
- If the official record has been read and agrees, stop even if aggregators disagree.
- This would turn "103 losses where we stopped early" into a rule instead of a prompt.

### 5.6 Dong, Saha & Srivastava, "Less is More: Selecting Sources Wisely for Integration", VLDB 2013
URL: https://www.vldb.org/pvldb/vol6/p37-dong.pdf

**Mechanism:** marginalism. Add a source only if its marginal gain in fusion quality exceeds its marginal cost. Includes randomized and GRASP-style selection algorithms.

**Results [P]** (AbeBooks example, 894 stores)
- The largest source covers 86% of books and the top two cover 96%.
- VOTE peaks at 93 correct author lists after 583 sources, then falls to 78 with all sources. ACCU behaves similarly, falling to 80.
- Integrating the 584th–894th sources has *negative* gain.

**Mapping [I]**
- Cap the number of sources each slot's fusion and the writer see.
- Rank by learned accuracy × coverage. Stop adding when expected marginal gain < marginal cost (reading tokens plus confusion risk).
- This is also the theory behind the "had the right value but wrote another" failure: extra low-quality evidence in the writer's context pulls it off the right value.

### 5.7 Entity resolution: progressive / pay-as-you-go ER
- Simonini, Papadakis, Palpanas & Bergamaschi, "Schema-agnostic Progressive Entity Resolution", ICDE 2018 / TKDE: https://arxiv.org/abs/1905.06385
- Whang, Marmaros & Garcia-Molina, "Pay-As-You-Go Entity Resolution", TKDE 2013, DOI 10.1109/TKDE.2012.43. Abstract only.

**Mechanism**
- Under a fixed budget, order the pairwise comparisons so that the most likely matches are compared first, maximizing *early* recall of matches.
- Pay-as-you-go uses "hints" (sorted lists, hierarchies of blocks).
- Schema-agnostic methods build blocks from tokens without needing schema keys, which suits heterogeneous web data.

**Results [P]**
- Schema-agnostic progressive methods "outperform to a significant extent" both naive and schema-based progressive methods on 7 real datasets.
- For example, the best method found 104 matches in the first 112 comparisons (AUC*@1 = 0.93 on one dataset).
- Schema-based baselines found only about 60% and 85% of matches on Cora and Cddb.

**Mapping [I]**
- Two uses for us:
  1. **"Is this page about the same entity?"** The same-record check measured worse in v3, probably because it was a hard LLM filter. ER suggests a *soft, blocked* comparison instead:
     - match strong identifiers (CIK, NCT, SIREN, LEI, award ID) → certain
     - match name + location/date → probable
     - Use the score as a *weight* in fusion, not a gate.
  2. **Deduplicate "find all" items** ("Acme Inc." vs "ACME, Inc." vs the parent entity) before counting, and before the capture–recapture estimate in §4.1. Without ER, overlap m is undercounted and N̂ is inflated.

---

## 6. Freshness and change rates

### 6.1 Cho & Garcia-Molina, "Synchronizing a Database to Improve Freshness", SIGMOD 2000
URL: https://www.kth.se/social/files/554f1d5bf27654514fd00393/synchronizing-a-database-to-improve-freshness.pdf

**Mechanism**
- Model each element's changes as a Poisson process with rate λ_i. Define freshness F (the fraction of the copy that is up to date) and age A.
- Derive the optimal revisit frequency f_i given a total revisit budget.

**Results [P]**
- Web pages follow a Poisson change model well (270 sites, more than 4 months).
- **Uniform allocation always beats proportional allocation.** The optimal policy *penalizes elements that change too often*: given a limited budget, give up on them.
- About 23% of pages changed more than once a day.
- Freshness by policy:

  | Policy | Freshness | Age |
  |---|---|---|
  | Proportional | .12 | 400 days |
  | Uniform | .57 | 5.6 days |
  | Optimal | .62 | 4.3 days |

  The optimal policy gives a 500% freshness increase over proportional.

### 6.2 Fetterly, Manasse, Najork & Wiener, "A Large-Scale Study of the Evolution of Web Pages", WWW 2003
URL: https://microsoft.com/en-us/research/wp-content/uploads/2004/02/p97-fetterly.pdf

**Results [P]**
- Restating Cho & Garcia-Molina's results: 40% of pages changed within a week, and 23% of .com pages changed daily.
- **Past change is a strong predictor of both the frequency and the degree of future change.**
- .com changes much faster than .gov.

Not read: Cho & Garcia-Molina, "Estimating Frequency of Change", TOIT 2003. Secondary sources describe it as showing that the naive estimator (changes / visits) is biased, and propose a better estimator and one that uses last-modified dates.

**Mapping [I]**
1. Treat every slot as an element with a change rate λ, for example:
   - "latest release", "current CEO", "most recent filing" or "price": high λ
   - "founding year": λ ≈ 0
   - "registered address": low λ
2. For **high-λ slots, evidence age matters more than trust tier.**
   - An aggregator's copy of an official value has an age at least equal to its crawl lag. Stale "latest" values come from copies of an older official state.
   - So for "latest" slots, require evidence with an explicit as-of date at or after the newest candidate's date.
   - Force the date filter (`from_date`) and a *live* fetch of the official record, not a cached snippet.
   - Prefer "newest official > newest reputable > anything older".
3. Cho's counter-intuitive result applies to the **fact cache**:
   - Do not try to keep fast-changing facts (prices, "latest") fresh in cache. Don't cache them, or always re-fetch.
   - Spend cache freshness on medium-λ facts.
   - Our TTL-by-field design is right. It should use *learned* λ per (domain × slot type) from observed changes, following Fetterly.

---

## 7. Optimal stopping and value of information

### 7.1 Weitzman, "Optimal Search for the Best Alternative" (Pandora's box), Econometrica 1979
URL: https://scholar.harvard.edu/sites/scholar.harvard.edu/files/weitzman/files/optimalsearchbestalternative.pdf

Read via: Beyhaghi & Cai, "Recent Developments in Pandora's Box Problem", SIGecom Exchanges 2023 (https://arxiv.org/abs/2308.12242). The original PDF was blocked.

**Mechanism [P]**
- Each box i has an opening cost c_i and a prize distribution. Its **reservation value σ_i** solves c_i = E[max(v_i − σ_i, 0)].
- The optimal policy opens boxes in decreasing order of σ_i. It **stops when the best prize already found exceeds the σ of every unopened box.**
- The order is greedy and non-adaptive; stopping is adaptive.
- Counter-intuitive: a box with *higher variance* and a lower mean can deserve opening first, because its information value is higher.
- Later variants (staged inspection; partially opening a box) keep a generalized index rule.

**Mapping [I]:** this is the formal answer to "rarely opens full pages" and "when to stop".
- Boxes are: fetching a candidate page, running another search, or reading a snippet.
- Prize = the probability that this action yields the correct value for an unconfirmed slot (or flips a wrong one), times the value of a correct field.
- Cost = dollars + λ_latency × seconds. A fetch is $0.001–0.005 and 0.5s, plus reading tokens.
- An official record page has high variance and a high chance of the exact value, so its σ is high: **open it**.
- A copycat page's σ is low: its prize is bounded by what we already have from the snippet.
- Stopping rule: stop when the current fused posterior of every slot is above the best remaining σ. This lines up with SOLARIS's stopping rule (§5.5).
- The "staged inspection" variant maps directly: snippet (a partial look) → fetch (a full look).

### 7.2 The secretary problem (classic optimal stopping)
URL: Ferguson, *Optimal Stopping and Applications*, ch. 2: https://www.math.ucla.edu/~tom/Stopping/sr2.pdf

**Results [P]**
- With n candidates seen in random order, ranks only, and no recall: reject the first ≈ n/e and then take the first candidate better than all of them. This picks the best with probability → 1/e ≈ 0.368.

**Mapping [I]:** mostly a **negative** lesson.
- The secretary setting assumes no recall and no information about the values, and *neither holds for us*. We can always go back to earlier evidence, and we know the prior quality of sources (tiers).
- So the right model is Pandora/Weitzman (with recall and priors), not secretary.
- The one transferable idea is an **exploration phase before committing**: do not accept the first plausible value. Our loss data says the first answer found is often a copy or rounded.

### 7.3 Pirolli & Card, "Information Foraging" (Psychological Review 1999; CHI '95 version)
URLs:
- CHI '95 paper (read): https://www.chi1995.chistatic.hosting.acm.org/proceedings/papers/ppp_bdy.htm
- Psychological Review 1999, DOI 10.1037/0033-295X.106.4.643. Not read in full.

**Mechanism [P]**
- Holling's disc equation: rate R = gain / (between-patch time + within-patch time).
- **Patch model / Charnov's marginal value theorem.** Leave a patch when its instantaneous gain rate falls to the long-run average rate of the whole environment. Better environments mean shorter stays.
- **Diet model.** Rank item types by profitability (gain / handling time). Include lower-ranked types only if their profitability is at least the average rate from the higher-ranked items ("principle of lost opportunity").
- **Information scent** guides which patches to enter.

**Mapping [I]**
- A *patch* is a source class or query family: official registry, news, aggregators. An *item* is a snippet or page.
- **Diet rule.** Do not "eat" (read with an LLM) copycat snippets once official sources are available. Their profitability (expected correct-value gain per token) is below the average rate from official pages. This is the cascade rule (§3) restated.
- **Patch-leaving rule.** Stop working a query family when its recent yield of verified evidence per dollar falls below the run's average yield.
  - This replaces "stop as soon as a round adds no verified evidence", which is a zero-yield threshold that *ends too late on easy questions and too early on hard ones*: one empty round ends everything.
  - The average rate can be calibrated offline from traces.

---

## 8. Bandits for query and source selection

### 8.1 Auer, Cesa-Bianchi & Fischer, "Finite-time Analysis of the Multiarmed Bandit Problem" (UCB1), MLJ 2002
URL: https://homes.di.unimi.it/~cesabian/Pubblicazioni/ml-02.pdf

**[P]** UCB1 picks the arm maximizing x̄_j + sqrt(2 ln n / n_j). It reaches logarithmic regret uniformly over time for any reward distribution on [0,1].

### 8.2 Chapelle & Li, "An Empirical Evaluation of Thompson Sampling", NIPS 2011
URL: https://papers.nips.cc/paper_files/paper/2011/file/e53a0a2978c28872a4505bdb51db06dc-Paper.pdf

**Results [P]**
- Thompson sampling matches or beats UCB on simulations, display ads and news recommendation.
- It is **more robust to delayed or batched feedback**. Regret when feedback arrives every δ steps:

  | δ | UCB | TS |
  |---|---|---|
  | 1 | 24,145 | 9,105 |
  | 1,000 | 226,220 | 59,256 |

  The UCB/TS regret ratio grew from 2.65 to 3.82 as δ grew.

### 8.3 Radlinski, Kleinberg & Joachims, "Learning Diverse Rankings with Multi-Armed Bandits", ICML 2008
URL: https://www.cs.cornell.edu/people/tj/publications/radlinski_etal_08a.pdf

**Results [P]**
- The Ranked Bandits Algorithm runs one bandit per rank slot. It learns a *diverse* ranking that minimizes abandonment and reaches (1 − 1/e)·OPT, which is the best polynomial-time factor (submodular coverage).

**Mapping [I]**
- Arms are research strategies per question category:
  - official-domain filtered search
  - record-URL construction
  - date-filtered search
  - deep vs standard search
  - fetch-top-official vs snippet-only
  - query phrasings in the local language for non-English tasks
- Reward = verified correct evidence per dollar. The grade is available after the benchmark, or a proxy can be used: agreement with an official source.
- Feedback arrives in batches (one benchmark run), so **Thompson sampling** is preferred over UCB. That is exactly the delayed-feedback regime in Chapelle & Li's table.
- For "find all", the Ranked Bandits view says each additional query should maximize *marginal new items* (submodular coverage), not relevance. This means diversified query families, not paraphrases of the first query.

---

## 9. Adaptive and approximate query processing

### 9.1 Avnur & Hellerstein, "Eddies: Continuously Adaptive Query Processing", SIGMOD 2000
URL: https://dsf.berkeley.edu/papers/sigmod00-eddy.pdf

**Mechanism [P]**
- Instead of a fixed operator order chosen up front, an *eddy* routes each tuple through operators adaptively.
- **Lottery scheduling:** operators earn tickets when they consume tuples and return them when they emit. Cheap, selective operators therefore get tuples first.
- Reordering happens at "moments of symmetry".

**Results [P]:** nearly as good as a static optimizer in static settings, and "dramatic improvements" when costs and selectivities change during the run.

**Mapping [I]**
- Our pipeline is a static plan: plan → search → extract → gap rounds. An eddy-style agent routes **each evidence item** as it arrives, to whichever operator has the best observed yield for that kind of item. Examples:
  - a snippet with an identifier → record-hop fetch immediately
  - an official snippet → fetch + passage-read
  - a copycat snippet → copy-cluster check only, no LLM read
  - a list page → item extractor
- This is the event-driven form of §1, §2 and §3, and it removes round barriers, which are the serial latency.

### 9.2 Hellerstein, Haas & Wang, "Online Aggregation", SIGMOD 1997
URL: https://dsf.berkeley.edu/papers/sigmod97-online.pdf

**Mechanism [P]**
- Process records in random order and show a running estimate with a **running confidence interval**. The user (or a rule) stops when the interval is tight enough.
- Index striding controls the relative rate at which groups are updated: groups with wider intervals get more samples.
- Confidence intervals can be conservative (Hoeffding), large-sample or deterministic.

**Mapping [I]**
- Each slot carries an explicit posterior (from §5) with an interval: P(current value correct) and P(an unprobed source flips it).
- **Allocate the next search or fetch to the slot with the widest interval** (index striding).
  - Today gap rounds go to "missing" slots. Weakly supported slots, such as those confirmed by two copiers, get nothing.
- Anytime behaviour: at the budget or time limit, return the current best answer with calibrated confidence. This is our 85%-of-budget answer rule, plus honest per-field confidence.

---

## 10. Exhaustive retrieval and high recall ("find all")

### 10.1 Cormack & Grossman, "Autonomy and Reliability of Continuous Active Learning for Technology-Assisted Review" (AutoTAR), arXiv 2015
URL: https://arxiv.org/abs/1504.06868

**Mechanism [P]**
1. Start from one seed (a relevant document or a synthetic one made from the topic).
2. Train a classifier, adding 100 random documents temporarily labelled not relevant.
3. Review the top B documents and add the labels.
4. **Increase B by ⌈B/10⌉.**
5. Repeat until enough relevant documents are found.

No topic-specific tuning is needed.

**Results [P]:** AutoTAR consistently matched or beat the earlier CAL (and other methods) across 4 test-set families (legal, RCV1-v2, TREC 6 AdHoc, TREC 2002 filtering), on the vast majority of topics.

### 10.2 Cormack & Grossman, "Engineering Quality and Reliability in TAR", SIGIR 2016 (knee and target stopping)
DOI 10.1145/2911451.2911510. Read via: Sneyd & Stevenson 2019, "Modelling Stopping Criteria for Search Results using Poisson Processes" (https://arxiv.org/abs/1909.06239). The original PDF link is dead (404).

**Mechanism [P]**
- **Knee method.** Plot the gain curve (relevant found vs effort) and find its knee. Stop when the slope ratio (slope before the knee / slope after) exceeds 156 − min(relret, 150). The β = 150 default prevents stopping too soon.
- **Target method.** Randomly sample until 10 relevant documents are found. That provably gives recall ≥ 0.7 with 95% reliability, at higher effort.
- Reported: the knee method predicts the efficient stopping point better than the target method, with no probabilistic guarantee. Sneyd & Stevenson's Poisson-process model was the most effort-efficient in mid and low quality rankings.

**Mapping to "find all" [I]**

Our list loop stops when *one round finds no new items*. TAR shows this is unreliable: a single empty batch is normal in the flat part of a gain curve. Replace it with a CAL-style loop:
1. **Relevance feedback.** Seed the next queries with the *found items' features*: their names, their shared attributes (agency, NAICS code, sponsor, date range), and the official list page they came from. Search for "more like these", not the original question again.
2. **Growing batches** (B += ⌈B/10⌉): a few queries first, more once yield is proven.
3. **Stop** when:
   - the gain curve (new unique items per query) shows a knee with a high slope ratio, **and**
   - the capture–recapture estimate N̂ (§4.1) says found ≥ ~0.8·N̂, **or**
   - a budget cap is reached.
4. Deduplicate with ER (§5.7) before counting.
5. Prefer the official list endpoint when one exists. A registry search page often enumerates everything in one fetch, a "full scan" that beats any number of searches.

---

## 11. Synthesis: which ideas hit which weakness

| Weakness (loss count) | Main ideas |
|---|---|
| Picks copycat over official (58) | Copy detection §5.2/5.4; KBT authority init §5.3; WAND threshold §3.1 |
| Stops too early (103) | SOLARIS min/max-probability stop §5.5; Pandora σ-rule §7.1; MVT §7.3; online-aggregation intervals §9.2 |
| Rarely opens full pages (105) | Pandora reservation values §7.1; TIP prefetch §2.1; dependency-graph hop prediction §2.2 |
| Incomplete find-all (1.7 vs 4.9) | CAL + knee §10; capture–recapture §4.1; ranked-bandit diversity §8.3; ER dedup §5.7 |
| Stale "latest" | Change-rate model §6; deep-web finding that 20% of conflicts are staleness §5.4 |
| Ignores a right value already found (38) | Value-level fusion table §5.1–5.6; KBT extraction-vs-source split §5.3; less-is-more context cap §5.6 |
| Serial latency (14–17s) | Hedged/tied requests and good-enough §1; eddies §9.1; prefetch §2 |
| Cost (reading ≈ 50%) | Cascades, WAND and BMW §3; diet model §7.3 |

---

## 12. Proposed experiments, ranked by expected value

### Common measurement protocol [I]

**Sets and runs**
- Use the 150 hard practice questions plus the 30 everyday questions. A run costs about $20.
- **Run the current baseline (v2b) twice first** to measure run-to-run noise. The v2b warm vs cold gap (60% vs 52% on different subsets) shows noise and cache effects are not small.
- Report per arm, with hard and everyday separately:
  - accuracy
  - fully-correct rate
  - made-up facts
  - mean cost
  - p50 and p90 latency

**Statistics**
- Use a paired, per-question comparison against baseline (McNemar on correct/incorrect).
- With 150 questions and typical discordance, differences under about 4–5 points are probably noise.
- Guardrail: **everyday-30 must not lose more than 1 question.**

**Mechanism diagnostics:** tag the existing loss signals automatically from traces, so each experiment shows *why* it moved:
- copycat-won
- stopped-with-official-unprobed
- never-fetched
- right-value-in-ledger-but-not-written
- list recall
- stale-latest

**Offline replay first.** The cache stores identical searches and pages. Experiments 1, 2 and 9 change only *decision logic over evidence we already collected*, so they can be replayed on saved ledgers for LLM cost only. Then confirm with one live $20 run.

---

### Experiment 1: Copy-aware, freshness-aware value fusion (replace "two domains agree")

**Ideas:** Dong 2009, Li 2013, TruthFinder, KBT. All are [P] for the mechanism; the application here is [I].

**Change**
- Build a per-slot **candidate value table**. Each value carries:
  - its supporting sources
  - tier
  - as-of date
  - extraction confidence
  - copy-cluster id
- Compute copy clusters in code from four signals:
  - MinHash Jaccard ≥ 0.6 of the ±200-character window around the value
  - identical rare formatting
  - an explicit attribution string
  - shared disagreement with an official value
- Each cluster contributes one vote. Optionally discount as (1−c)^d with c = 0.8, re-estimated per run as Dong recommends.
- Value similarity / implication (TruthFinder): a rounded or partial value supports its finer official match. Prefer the finer-grained official value.
- Replace `confirmed_slots`. A slot is confirmed by:
  - (a) an official-tier source whose extraction is verified, **or**
  - (b) two agreeing *independent clusters*, at least one of reputable tier or above.
- Give the writer the ranked table. If it picks a non-top value, it must state why.

**Expected effect [I]**
- Accuracy +3 to +6 pts on hard. This targets the 58 copycat-won and 38 found-but-not-written losses, which overlap.
- Li et al. saw +6.3 pts precision from copier removal alone [P].
- Everyday questions: neutral.
- Cost about $0, latency about 0. Cost may rise slightly because fewer slots get confirmed by copiers, so more gap rounds run. That is intended.

**Measure**
- Replay on saved ledgers first.
- Primary metric: accuracy. Secondary metrics:
  - the rate of copycat-won losses
  - the rate of right-value-in-ledger-but-wrong-answer losses
  - the number of slots "confirmed" only by copiers in the baseline

**Risk**
- Over-merging genuinely independent outlets that quote the same press release. They are dependent, so merging is arguably correct, but it can block confirmation on news-only facts.
- Under-detecting paraphrased copies.
- Mitigation: tune the Jaccard threshold on replay.

---

### Experiment 2: SOLARIS / Pandora stopping rule ("can an unprobed source still flip it?")

**Ideas:** Liu 2011, Weitzman 1979, Charnov/Pirolli. All [P] mechanisms; application [I].

**Change**
- Per slot, keep expected, min and max probability (from Exp. 1's table) and track which *source classes* remain unprobed:
  - the official domain from the source map or planner
  - the record URL
  - a date-filtered search
- Do not finish a slot while any unprobed class has a high reservation value, i.e. P(it holds the exact value) × value > cost. In practice:
  - **if the slot's official source is known and has not been searched with a domain filter, or its top page not fetched, the slot is not done**
  - for "latest" slots, a date-filtered official probe is also required
- Finish a slot when min P(current) > max P(any alternative). This can happen *earlier* than today when the official record has been read.
- Gap-round allocation goes to the slot with the widest gap between min and max (online-aggregation "striding"), not just to missing slots.

**Expected effect [I]**
- Accuracy +2 to +5 pts on hard. This targets the 103 stopped-early losses, where the official source was often reachable: 84% of Exa's wins cited it.
- Cost +10–20% and latency +2–4s on hard questions.
- Easy and everyday questions are unchanged or faster: an official record read early stops sooner.

**Why this differs from v3's failed early stop:** that rule stopped on *confidence*. This one stops on *counterfactual stability*, so it stops later exactly when the official record is unread.

**Measure**
- Accuracy and the stopped-with-official-unprobed tag rate.
- A cost–accuracy curve over the threshold (two settings, $40).

**Risk:** cost creep on questions where the official source has no page for the entity (the 39 "official never appeared" losses). Cap at one probe per class.

---

### Experiment 3: Reservation-value fetching (open the record, read only the relevant passage)

**Ideas:** Weitzman, TIP, Padmanabhan & Mogul, KBT's extraction layer. Application [I].

**Change**
- Score every snippet URL with σ ∝ P(contains exact value) × value − cost. Features:
  - tier
  - identifier in URL
  - relevance
  - record-like URL pattern
  - slot type
- Fetch **all** candidates with σ above a threshold *in parallel with snippet reading*. Expected 3–5 per hard question vs 2 today; fetches are $0.001–0.005 and 0.5s.
- Then cut the page in code to the passages around slot-type tokens or identifiers (regex/BM25), and have Haiku read only those (about 1–3k tokens).
- Learn URL-template successors (the dependency graph) from past runs, and prefetch the next hop. Example: a search hit → `/award/{id}`.
- On any official-vs-aggregator conflict, re-extract from the full official page with a second extractor before letting the aggregator win (KBT's lesson: extraction errors outnumber source errors).

**Expected effect [I]**
- Accuracy +3 to +6 pts on hard. This targets 105 never-fetched losses, exact values that snippets truncate or round, and part of the 38 found-but-ignored.
- Cost +$0.005–0.015 per question: fetches plus passage reading, offset by the passage cut.
- Latency +0.5–1.5s, since it runs in parallel with snippet reading.

**Measure**
- Fetch rate and fetched-and-used rate.
- Accuracy on the never-fetched subset of the baseline's losses.
- Cost per correct answer.

**Risk**
- JS-rendered registries: fetches fail or return shells (`renderJs` costs more).
- Passage cutting misses tables.
- Mitigation: fall back to the whole page for official tier when the regex finds no candidates.

---

### Experiment 4: Reading cascade with a WAND-style threshold (cost/latency funding for Exps 2–3)

**Ideas:** WAND, BMW, Wang et al. cascades, the diet model. Application [I].

**Change**

| Stage | Reader | Rule |
|---|---|---|
| 0 | code | compute an upper bound per source (tier cap × type-token presence × relevance × recency); drop sources whose bound cannot beat the slot's current best posterior θ |
| 1 | Haiku | reads survivors in bound order, in small batches; stop reading a slot once an official verified value sets θ high |
| 2 | (Exp. 3) | fetched passages |

- Learn per-(domain × slot type) bounds from past runs (BMW-style block maxima): "domain X never supplied a correct value for slot type Y".

**Expected effect [I]**
- Cost −20 to −35% (reading is about 50% of cost), i.e. roughly −$0.02 to −0.04 per question.
- Latency −1 to −3s.
- Accuracy −1 to +1. It may rise slightly because fewer low-quality sources reach the writer (Less-is-More).

**Measure**
- Tokens read per question, cost, latency.
- Accuracy non-inferiority: a drop of at most 1 pt hard and 0 everyday.

**Risk:** the bound is not "safe" like BMW's. A correct value inside a low-tier snippet gets pruned, which matters most when the official source is absent (26% of losses). Keep a floor: always read the top-3 snippets by relevance regardless of tier.

---

### Experiment 5: Event-driven pipeline with hedged requests ("tail at scale" pack)

**Ideas:** Dean & Barroso, Vulimiri, Eddies. Application [I].

**Change**
- Remove round barriers. Each search or fetch result is routed on arrival:
  - identifier → record fetch
  - official → fetch + passage read
  - copycat → cluster check only
  - list page → item extractor
- Hedge `/search` and `/fetch` at their trace-measured p95 (send a duplicate, keep the first).
- "Good enough": continue when k of n searches in a wave have returned.
- Put domains with repeated timeouts on probation.
- Do not wait for a late planner; the initial search already runs.

**Expected effect [I]**
- p50 latency −15 to −25%, about 14–17s → 11–13s.
- p90 −30% or more: the slowest-time column shows 42–113s tails.
- Cost +2–5%. Accuracy neutral.

**Measure:** p50, p90 and max latency; the fraction of wall time spent waiting on the slowest call per wave (from traces); cost delta.

**Risk**
- Engineering complexity (concurrency bugs, nondeterminism makes comparisons noisier).
- Linkup rate limits under hedging.
- Ship behind a flag. Run the same seed twice.

---

### Experiment 6: "Find all" as continuous active learning with knee + capture–recapture stopping

**Ideas:** Cormack & Grossman, Si & Callan sample-resample, Radlinski ranked bandits, progressive ER. Application [I].

**Change**
- For list tasks:
  1. Seed with items found so far.
  2. Generate the next queries from the items' shared attributes ("more like these"), plus the official list or search endpoint with date and domain filters.
  3. Grow batches (B += ⌈B/10⌉).
  4. Run **two independent query families** in parallel (official-filtered vs open-web, or English vs local language).
  5. Deduplicate items with ER (identifier first, then normalized name + date).
  6. Estimate N̂ = n1·n2/m.
- Stop when knee slope-ratio is high **and** found ≥ 0.8·N̂, or the list budget is hit.
- This replaces "stop after one round with no new items".

**Expected effect [I]**
- List recall from about 35% (1.7/4.9) to 50–65%.
- Overall accuracy +1 to +3 pts, depending on list share in the 150.
- Cost +$0.02–0.05 and latency +3–8s on list questions only.

**Measure**
- Items returned vs gold per list question (recall, precision).
- The fraction of list questions that are fully complete.
- N̂ calibration: the estimate vs the gold count.

**Risk**
- Topic drift: feedback queries pull in near-miss items, which lowers precision.
- Capture–recapture assumes independent families. Linkup's index is shared, so N̂ is biased *low* (positive dependence). Treat it as a lower bound.

---

### Experiment 7: Change-rate-aware "latest" handling

**Ideas:** Cho & Garcia-Molina, Fetterly et al., Li et al. (20% staleness). Application [I].

**Change**
- Classify slots by change rate λ: keyword prior + planner tag, refined by per-(domain × slot type) change observations in the cache.
- For high-λ slots:
  - require an as-of date on the evidence
  - force `from_date` on official searches
  - always live-fetch the official record (never answer from cache or snippet)
  - in fusion, rank values by (official, newest date) before votes
  - treat an aggregator value older than the newest official date as stale, not as a conflicting vote
- Cho's result applied to the cache: never cache high-λ facts. Spend refreshes on medium-λ facts.

**Expected effect [I]**
- Accuracy +1 to +3 pts on hard, concentrated in "recent events" (59% vs Exa 72%) and "latest" questions.
- Cost +$0.005; latency +0.5–1s.

**Measure:**
- Accuracy on the "recent events" category and on questions tagged latest/current.
- The stale-value error count from the diagnosis.

**Risk**
- Date extraction errors: page-modified date vs event date.
- Over-preferring a newer but *different* record, for example a newer filing about a subsidiary. This needs Exp. 1's entity match weight.

---

### Experiment 8: Extraction-vs-source error check on conflicts (KBT dual extractor)

**Ideas:** KBT multi-layer model. Application [I].

**Change**
- When the official-tier value conflicts with other sources, or when the writer's chosen value differs from the fusion top, run a second extraction:
  - Sonnet, or Haiku with a row/entity-anchored prompt
  - on the full official page
  - asking for value + the exact row/label it came from
- Count a source as wrong only if both extractors agree on the page's value.

**Expected effect [I]**
- Accuracy +1 to +2 pts, from part of the 38 "had the right value" and copycat-won cases.
- Cost +$0.003–0.01 on the 20–30% of questions with conflicts.
- Latency +1–2s on those questions.

**Measure:** the conflict rate, how often the second extraction flips the decision, and accuracy on flipped questions (manual audit of 20).

**Risk:** extractors share the same blind spots (correlated errors), so the gain may be small. Cheap to test on replay.

---

### Experiment 9: Less-is-more writer context

**Ideas:** Dong, Saha & Srivastava 2013; Li 2013's "recall peaks at the 5th source". Application [I].

**Change**
- The writer sees only the fused value table plus the top-k sources per slot by learned accuracy × coverage (k = 3–5).
- Drop low-tier sources that agree with nothing official.
- Marginal rule: include a source only if it changes a slot's posterior by ≥ δ.

**Expected effect [I]**
- Accuracy 0 to +2 (fewer distractors behind the "wrote a different value" losses).
- Writer cost −15 to −30%, i.e. Opus input tokens. Latency −0.5–1s.

**Measure:** writer input tokens; accuracy; the found-but-not-written rate. Can be replayed.

**Risk:** hides legitimate secondary sources needed for multi-field answers, or "honesty" questions where absence matters.

---

### Experiment 10: Thompson-sampling strategy router across runs

**Ideas:** Chapelle & Li, Radlinski et al. Application [I].

**Change**
- Per question category (from the planner), keep Beta posteriors over strategy arms:
  - official-filter search
  - record-URL hop
  - date filter
  - deep search
  - local-language query
  - fetch-top-k
- Reward = verified correct field per dollar, graded after each benchmark batch. Thompson sampling handles the batched, delayed feedback [P: Chapelle Table 1].

**Expected effect [I]**
- After 2–3 runs: cost −5 to −15% and accuracy +1 to +2 from dropping useless arms per category.
- First run: about neutral.

**Measure**
- Needs ≥ 3 runs ($60).
- To avoid train/test leakage, split the 150 into two halves (learn on A, test on B, then swap).

**Risk:** overfitting to the practice set; too few samples per category (many categories have under 5 questions). Pool categories by fact type, not by persona.

---

## 13. Suggested order and budget [I]

| # | Experiment | Expected Δ accuracy (hard) | Δ cost | Δ latency | Run cost |
|---|---|---|---|---|---|
| — | Baseline v2b ×2 (noise) | — | — | — | $40 |
| 1 | Copy-aware fusion | +3 to +6 | ≈0 | ≈0 | replay + $20 |
| 2 | SOLARIS/Pandora stop rule | +2 to +5 | +10–20% | +2–4s hard | $40 (2 thresholds) |
| 3 | Reservation-value fetching + passage reading | +3 to +6 | +$0.005–0.015 | +0.5–1.5s | $20 |
| 4 | Reading cascade (WAND threshold) | −1 to +1 | −20–35% | −1 to −3s | $20 |
| 5 | Event-driven + hedging | 0 | +2–5% | p50 −15–25%, p90 −30%+ | $20 |
| 6 | CAL find-all + knee + capture–recapture | +1 to +3 (lists: recall 35→50–65%) | +$0.02–0.05 on lists | +3–8s on lists | $20 |
| 7 | Change-rate "latest" | +1 to +3 | +$0.005 | +0.5–1s | $20 |
| 8 | KBT dual extractor on conflicts | +1 to +2 | +$0.003–0.01 | +1–2s on conflicts | replay + $20 |
| 9 | Less-is-more writer context | 0 to +2 | writer −15–30% | −0.5–1s | replay + $20 |
| 10 | Thompson-sampling router | +1 to +2 after 3 runs | −5–15% | 0 | $60 |

**Ordering notes**
- Exps 1 and 2 are complementary. Exp 2 consumes Exp 1's posteriors, so build 1 first.
- Exp 4 (savings) pays for Exps 2 and 3 (spending). The cost-neutral package is 1 + 2 + 3 + 4.
- Exp 5 is the main latency lever and is independent of the rest.
- The effects are not additive. Exps 1, 3 and 8 attack overlapping losses.
- Total for all experiments plus baselines is about $300. Package-first is cheaper: baseline ×2, then {1+2+3+4} as one arm, then ablations.

## 14. Sources not fully read (honesty notes)
- WAND (Broder 2003): abstract and secondary summaries only. The ">90% fewer full evaluations" figure comes from the abstract.
- Weitzman 1979: rule read via the Beyhaghi & Cai survey. The original PDF was blocked.
- Cormack & Grossman SIGIR 2016 (knee/target): read via Sneyd & Stevenson 2019. The parameters (156 − min(relret, 150); target = 10 relevant docs → recall ≥ 0.7 with 0.95 reliability) are as restated there.
- Pirolli & Card 1999: the CHI '95 paper by the same authors was read. The 1999 journal article was not.
- Cho & Garcia-Molina TOIT 2003 (change-frequency estimators): known only from secondary citations.
- Pay-as-you-go ER (Whang 2013): abstract only. The schema-agnostic progressive ER paper (Simonini et al.) was read.
- Cascade ranking: read from the thesis chapter that contains the SIGIR 2011 paper.
