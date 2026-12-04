# LLM-inference papers → ideas for the Linkup research agent

Written 2026-12-02. Notation used throughout:
- **[P]** = a published result, quoted from the paper (abstract, HTML, or PDF text).
- **[I]** = my inference or proposal. None of the [I] items has been measured on our system.

How deeply each paper was read:
- **Full text (PDF or HTML):** CALM, FrugalGPT, RouteLLM, AutoMix, Skeleton-of-Thought, LLMCompiler, Speculative Actions, Snell et al. (test-time compute), Selective Context. Leviathan et al. was read in full earlier; see `.context/specdec/notes.md`.
- **Abstract only:** everything else.

Where the "abstract" figure is a headline "up to" number, I say so.

What our code does today, as I read it before mapping the papers (files are in `src/linkup_agent/`):
- **Kickoff.** `agent_v2.py` runs the plan in parallel with the first search, an official-site search, and a fetch of the record URL.
- **Prefetch and read.** It then prefetches about 2 official pages speculatively while the reader runs. The reader works in batches of 6 sources, capped by `READ_CAP` (10/30/60 sources per effort level).
- **Follow-up rounds.** Next come the hop-to-record fetch, the list rounds (stop when a round adds no new item), and the gap rounds. A gap round is reflect → search+fetch → read → hop, and it stops when the round adds no evidence.
- **"Confirmed" rule.** A field counts as confirmed when it has a tier-3 (official) source, or when two domains agree on the first 40 characters of the value.
- **Prompt caching.** `llm.py` sends no `cache_control`, so prompt caching is not used.
- **Reader model.** Presets set `worker_model` to Haiku or Sonnet depending on the preset. Check which one each benchmark run actually used.

---

## Part 1 — Paper notes

### A. Speculative decoding and its variants

**1. Leviathan, Kalman, Matias — Fast Inference from Transformers via Speculative Decoding (ICML 2023)**
URL: https://arxiv.org/abs/2211.17192
- **Mechanism:**
  - A cheap draft model proposes γ tokens.
  - The target model scores all of them in one parallel pass.
  - Rejection sampling keeps the longest prefix the target model accepts, then resamples the first rejected token.
  - The output distribution is exactly the target model's.
- **Bottleneck:** serial, memory-bound decoding steps.
- **Gains [P]:**
  - 2–3× on T5-XXL with identical outputs.
  - Speedup = (1−α^(γ+1)) / ((1−α)(γc+1)), where α is the acceptance rate and c is the draft-to-target cost ratio.
- **Analogy [I]:**
  - A token is a field, or one research step.
  - The draft is a cheap guess at a value, URL, or query.
  - The verifier is one batched search/fetch plus one read.
  - The formula says the payoff depends on α. Our strict check (official source or 2 agreeing sites) pushed α close to 0, which matches the "rarely triggered" result.
  - The lever is to draft things with high α: actions such as URLs and queries, not answer values (see #7 and Experiment 7).

**2. SpecInfer — tree-based speculative inference and verification (ASPLOS 2024)**
URL: https://arxiv.org/abs/2305.09781
- **Mechanism:**
  - Several small speculative models propose candidates, which are merged into a token tree.
  - The target model checks the whole tree in one pass using tree attention.
  - Output quality is preserved.
- **Bottleneck:** a single linear draft has a low expected accepted length.
- **Gains [P]:** 1.5–2.8× for distributed inference; 2.6–3.5× for offloaded inference.
- **Analogy [I]:**
  - Do not draft one guess per field. Draft a small tree, such as the 3 most likely official URLs plus 2 query rewrites, and verify them all in one parallel fetch/search plus one read.
  - Searches cost $0.005 and fetches $0.001–0.005, so a wide tree is cheap compared with a serial LLM round.

**3. Staged Speculative Decoding (Spector & Ré, 2023)**
URL: https://arxiv.org/abs/2308.04623
- **Mechanism:**
  - Restructures the speculative batch as a tree.
  - Adds a second stage: the draft model is itself sped up by an even cheaper drafter.
- **Bottleneck:** small-batch, on-device decoding, where the draft model becomes the new bottleneck.
- **Gains [P]:** 3.16× lower single-batch latency on a 762M GPT-2-L, with quality preserved.
- **Analogy [I]:** use a hierarchy of drafters.
  - Stage 0 is code with zero LLM calls: URL patterns from `S.record_urls`, the route cache, and domain templates.
  - Stage 1 is Haiku.
  - Stage 2 is the Sonnet reader plus the official record.
  - The stage-0 drafter is free and has a 0.5 s fetch latency, so it should always run first.

**4. Medusa — multiple decoding heads (2024)**
URL: https://arxiv.org/abs/2401.10774
- **Mechanism:**
  - Extra lightweight heads on the target model predict tokens t+2, t+3, and so on.
  - Tree attention verifies the candidate combinations in one step.
  - No separate draft model is needed.
- **Bottleneck:** keeping and serving a separate draft model is costly.
- **Gains [P]:** Medusa-1 >2.2×; Medusa-2 2.3–3.6×.
- **Analogy [I]:**
  - Make the existing reader or planner call produce the drafts as a by-product.
  - For example, the reader's JSON could also output the "next URL/query that would confirm this field", an extra head on a call we already pay for.
  - This removes the separate Haiku draft call and its latency.

**5. EAGLE (2024) and EAGLE-2 (2024)**
URLs: https://arxiv.org/abs/2401.15077, https://arxiv.org/abs/2406.16858
- **Mechanism:**
  - EAGLE drafts at the feature level (the second-to-top layer), conditioned on the token one step ahead.
  - EAGLE-2 makes the draft tree dynamic. It expands only the branches where the drafter's own confidence is high, using that confidence as a well-calibrated proxy for the acceptance rate.
- **Bottleneck:** a static tree wastes verification on branches that are unlikely to be accepted.
- **Gains [P]:**
  - EAGLE: 2.7–3.5× latency on LLaMA2-Chat 70B, with throughput about doubled.
  - EAGLE-2: 3.05–4.26×, which is 20–40% faster than EAGLE-1. Both are lossless.
- **Analogy [I]:**
  - Speculate only where the drafter is confident, and spend the speculation budget per question type according to the measured α.
  - In practice: log α per question category (entity lookup, date, list, "latest") and turn speculation off for categories with α < 0.3.

**6. Lookahead Decoding (2024)**
URL: https://arxiv.org/abs/2402.02057
- **Mechanism:**
  - Jacobi-style parallel decoding produces n-grams in a lookahead branch.
  - A verification branch accepts the n-grams that match.
  - No draft model or datastore is needed; it trades extra FLOPs per step for fewer steps.
- **Bottleneck:** serial decoding steps, without the cost of maintaining a drafter.
- **Gains [P]:** up to 1.8× on MT-bench; up to 4× with multi-GPU strong scaling on code completion.
- **Analogy [I]:**
  - Generate many candidate next steps from the information already in hand: the n-grams are IDs, names, and URLs mentioned in snippets but not yet opened.
  - Then verify them in parallel.
  - Our hop-to-record does this partly. Extending it to "every distinct record ID or URL seen in any snippet" is the lookahead analogue.

**7. Online Speculative Decoding (2023)**
URL: https://arxiv.org/abs/2310.07177
- **Mechanism:**
  - The draft model is distilled continuously on the live query traffic.
  - This keeps its distribution close to the target model's on the queries that actually arrive.
- **Bottleneck:** a mismatch between the drafter and the real traffic lowers α.
- **Gains [P]:** acceptance rate +0.10 to +0.65; latency 1.42–2.17× lower.
- **Analogy [I]:**
  - This is our route cache done right. Learn, per question type and domain, which drafted action (URL template, official domain, query shape) ended up verified, and use that to rank future drafts.
  - Caveat: on a fixed 150-question practice set, a warm cache equals test-set leakage. Measure with held-out splits only, as in Experiment 10.

### B. Cascades and routing

**8. FrugalGPT (Chen, Zaharia, Zou, 2023)**
URL: https://arxiv.org/abs/2305.05176
- **Mechanism:**
  - Query the APIs in order from cheapest to most expensive.
  - A small scoring model (DistilBERT regression, g(q, a) → [0,1]) decides whether each answer is reliable. If the score is ≥ τ_i the cascade stops; otherwise the next model is called.
  - The order and the thresholds are found by constrained optimization under a budget.
  - The paper also covers prompt reduction, query concatenation, and a completion cache.
- **Bottleneck:** paying for the most expensive model on every query.
- **Gains [P]:**
  - Matches GPT-4 with up to 98% lower cost (HEADLINES dataset), or +4% accuracy at the same cost.
  - Across datasets, savings to match the best single model are 50–98%.
- **Analogy [I]:**
  - Run a reader cascade: Haiku reads first, our code verifies the quote, and Sonnet reads only the sources or fields that are still unresolved or in conflict.
  - We already have something stronger than DistilBERT for one part of g: an exact check that the quote is on the page.
  - The missing part of g is "right entity, right date". It can be learned from logged judge labels.

**9. RouteLLM (2024)**
URL: https://arxiv.org/abs/2406.18665
- **Mechanism:**
  - A router picks between a strong and a weak model for each query.
  - Four router designs: similarity-weighted Bradley-Terry, matrix factorization, a BERT classifier, and a Llama-3-8B classifier.
  - Training uses Chatbot Arena preferences plus augmentation: about 1.5k golden-labeled MMLU items and about 120k GPT-4-judge labels, costing roughly $700.
- **Bottleneck:** cost.
- **Gains [P]:**
  - MT-Bench: 3.66× cost saving at 95% of GPT-4's score.
  - MMLU: 1.41×.
  - GSM8K: 1.49×.
  - Without in-domain augmentation, routers on MMLU and GSM8K were **close to random**.
- **Analogy [I]:**
  - Our easy/hard router gave mixed results. RouteLLM's lesson is that a router not trained on our own labeled outcomes is close to random.
  - We have judge-labeled runs in `results_v3*`, which is exactly the "golden-label augmentation".
  - Train the stop/route decision on those labels instead of on a planner prompt.

**10. AutoMix (NeurIPS 2024)**
URL: https://arxiv.org/abs/2310.12963
- **Mechanism:**
  - The small model checks its own answer against the context with a few-shot entailment-style prompt, sampled k times. The fraction of "correct" verdicts gives a score v.
  - Because v is noisy, a POMDP "meta-verifier" decides whether to escalate. Its observation model is estimated by kernel density estimation (KDE) from as few as 50 examples.
- **Bottleneck:** cost, given noisy self-verification.
- **Gains [P]:**
  - Over 50% lower cost for comparable performance.
  - About 122% average Δ incremental-benefit-per-cost on one dataset.
  - Still works with 50 training examples.
  - Router overhead under 1 ms.
- **Analogy [I]:**
  - Our verification has two layers.
    - Layer 1, "the quote exists on the page", is deterministic.
    - Layer 2, "the quote supports this value for this entity at this time", is noisy.
  - AutoMix says to treat layer 2 as a noisy observation and calibrate the escalation threshold on about 50 labeled cases. Do not trust raw confidence.

**11. Gupta et al. — Language Model Cascades: Token-Level Uncertainty and Beyond (ICLR 2024)**
URL: https://arxiv.org/abs/2404.10136
- **Mechanism:**
  - For generative cascades, a deferral rule based on whole-sequence confidence suffers from length bias.
  - Learned post-hoc deferral over token-level uncertainty does better.
  - Adding embeddings from the small model and intermediate layers of the large model helps further.
- **Bottleneck:** deciding when to defer, given poor single-scalar confidence.
- **Gains [P]:** better cost-quality trade-offs than sequence-level deferral on FLAN-T5 benchmarks. The abstract gives no headline figure.
- **Analogy [I]:**
  - Our "stop / keep researching" decision should be a small learned model over per-field features, not one scalar or a hand rule.
  - Example features: best tier, number of independent domains agreeing, presence of a conflict, source age vs "latest" wording, entity match, how many rounds have passed.
  - Analogous to length bias: questions with more fields are penalized by an "all fields confirmed" rule. Decide per field, not per question.

**12. Adaptive-RAG (NAACL 2024)**
URL: https://arxiv.org/abs/2403.14403
- **Mechanism:**
  - A small classifier predicts query complexity and routes each query to no retrieval, single-step RAG, or multi-step RAG.
  - Its labels come automatically from which strategy actually succeeded.
- **Bottleneck:** spending multi-step compute on simple questions.
- **Gains [P]:** the abstract claims better efficiency and accuracy than other adaptive-retrieval methods; I did not extract figures.
- **Analogy [I]:** the same lesson as RouteLLM. Label with outcomes ("did the low-effort preset get it right?"), not with a planner's guess.

### C. Early exit / adaptive computation

**13. CALM — Confident Adaptive Language Modeling (NeurIPS 2022)**
URL: https://arxiv.org/abs/2207.07061 (read in full)
- **Mechanism:**
  - Each decoding step may exit at an intermediate layer when a confidence measure passes a threshold. Three measures are tested: the softmax top-2 margin, hidden-state saturation, and a trained early-exit classifier.
  - Thresholds decay over the sequence.
  - The threshold is calibrated with Learn-then-Test, a multiple-testing procedure that gives a statistical guarantee that sequence-level quality stays within δ of the full model on a calibration set.
- **Bottleneck:** using the full depth on every token, including easy ones.
- **Gains [P]:**
  - Up to about 3× speedup, with quality controlled.
  - An oracle exit used only **1.53 of 8 decoder layers** on average with ROUGE-L 38.24 vs 38.32, showing up to 5.2× headroom.
  - Naive thresholds based on average calibration-set performance can be statistically invalid.
- **Analogy [I]:** this is the clearest model for our stopping problem.
  - A layer is a research round.
  - The exit confidence is the per-field stop score.
  - Learn-then-Test means choosing the stop threshold on a calibration split of the 150 questions so that, for example, the "stopped early but wrong" rate stays ≤ 5%.
  - It addresses both weaknesses: stopping at the first plausible answer when the confidence is low, and wasting rounds on easy questions.

### D. Caching

**14. vLLM / PagedAttention (SOSP 2023)**
URL: https://arxiv.org/abs/2309.06180
- **Mechanism:** the KV cache is stored in fixed-size blocks, like OS paging. This allows near-zero fragmentation and sharing of blocks across sequences and requests, with copy-on-write.
- **Bottleneck:** KV memory waste limits batch size and throughput.
- **Gains [P]:** 2–4× throughput at the same latency vs FasterTransformer and Orca; more with long sequences and complex decoding.
- **Analogy [I]:**
  - Weak on its face, because we do not run GPUs.
  - The transferable idea is sharing at block granularity. Store fetched pages and snippets as content-addressed chunks, so that a page re-surfaced by another query or round is never re-read or re-paid.
  - `ledger.add_source(...)` already returns `new_text`. Check that sources re-surfaced with the same content are not marked dirty again.

**15. SGLang / RadixAttention (2023–24)**
URL: https://arxiv.org/abs/2312.07104
- **Mechanism:**
  - A radix tree over token prefixes reuses KV cache across calls that share a prefix.
  - Compressed finite-state machines speed up constrained JSON decoding.
  - A front-end language exposes the parallelism inside an LLM program.
- **Bottleneck:** recomputing shared prefixes in multi-call LLM programs.
- **Gains [P]:** up to 6.4× throughput.
- **Analogy [I]:**
  - Our reader sends the same `system + task + slots` prefix in every batch of 6 sources. With Anthropic prompt caching (`cache_control` on that prefix), batches after the first would read it at a discount.
  - The gain is modest, because snippets dominate the tokens and differ per batch.
  - Order the prompt with static content first and sources last.
  - Check the minimum cacheable prefix length for each model in the current docs; short prefixes are not cached.

**16. GPTCache (NLP-OSS 2023)**
URL: https://aclanthology.org/2023.nlposs-1.24/
- **Mechanism:**
  - Embed the query and look up similar past queries in a vector store.
  - A similarity evaluator decides whether there is a hit; on a hit, return the stored response without calling the LLM.
- **Bottleneck:** repeated or similar queries.
- **Gains [P]:** 2–10× faster responses on cache hits; no hit-rate figure is reported.
- **Analogy [I]:**
  - This is our fact cache. On a benchmark of distinct questions, the hit rate is low and false hits are dangerous, especially for stale "latest" values.
  - Reusing routes (domain, URL template) generalizes better than reusing facts.
  - Every cached fact needs a TTL keyed to how volatile the field is.

### E. Scheduling and batching

**17. Orca — iteration-level scheduling (OSDI 2022)**
URL: https://www.usenix.org/conference/osdi22/presentation/yu
- **Mechanism:**
  - The scheduler works per model iteration, not per request. Finished sequences leave immediately and new ones join without waiting for the whole batch.
  - "Selective batching" batches only the operations that allow it.
- **Bottleneck:** request-level batching makes everything wait for the slowest member.
- **Gains [P]:** 36.9× throughput over FasterTransformer at the same latency (GPT-3 175B).
- **Analogy [I]:** **our rounds are request-level batches.**
  - Every `asyncio.gather` waits for the slowest search, fetch, or read, and only then do reflect and the next round start.
  - Iteration-level scheduling here means three things:
    - Each search result is passed to the reader as soon as it lands.
    - Each field's follow-up is launched as soon as that field's evidence is read.
    - The writer starts as soon as every field has passed the stop rule.

**18. DistServe — prefill/decode disaggregation (OSDI 2024)**
URL: https://arxiv.org/abs/2401.09670
- **Mechanism:**
  - Prefill and decode run on separate GPUs, with parallelism tuned to the time-to-first-token and time-per-output-token targets separately.
  - This removes interference between the two phases.
- **Bottleneck:** prefill and decode compete for the same resources.
- **Gains [P]:** 7.4× more requests, or a 12.6× tighter SLO, with >90% SLO attainment.

**19. Splitwise (ISCA 2024)**
URL: https://arxiv.org/abs/2311.18677
- **Mechanism:** compute-bound prompt processing runs on one machine pool and memory-bound token generation on another, cheaper and lower-power pool.
- **Gains [P]:** 1.4× throughput at 20% lower cost, or 2.35× throughput at the same cost and power.
- **Analogy for 18–19 [I]:** give each phase the resource that suits it.
  - **Reading is a prefill-heavy phase:** huge input, small output. It should go to the model with the cheapest and fastest input tokens, with input minimized (Section H).
  - **Writing is decode-heavy:** small input, long output, and Opus output tokens cost the most. Shorten the writer's output and give it only confirmed evidence.
  - Also check the reader's own decode side: one value plus a verbatim quote per field per source can add up to many output tokens, which cost about 5× input tokens. That cost is fully avoidable for fields already confirmed.

### F. Parallel generation and parallel tool calls

**20. Skeleton-of-Thought (ICLR 2024)**
URL: https://arxiv.org/abs/2307.15337 (HTML read)
- **Mechanism:**
  - The model first writes a short skeleton of points, then expands each point in parallel with separate API calls.
  - SoT-R adds a router (a GPT-4 prompt or a RoBERTa classifier) that uses SoT only when the answer is a list of independent points.
- **Bottleneck:** serial decoding latency for long answers.
- **Gains [P]:**
  - Up to 2.39× across 12 models; Claude went from 22 s to 12 s (1.83×).
  - Quality improves on knowledge, generic, and common-sense questions, and **degrades on math, coding, Fermi questions, and writing**, where points depend on each other.
- **Analogy [I]:**
  - For "find all" questions, first draft a skeleton of where the items live: the official registry or list page, filings by year, news by quarter, the Wikipedia list, the company "about" page.
  - Then search each branch in parallel.
  - This attacks the list-coverage gap (1.7 vs 4.9 items).
  - The router lesson also applies: skip the skeleton for single-value lookups.

**21. LLMCompiler (ICML 2024)**
URL: https://arxiv.org/abs/2312.04511 (HTML read)
- **Mechanism:**
  - A planner emits a DAG of tool calls, with `$1`-style placeholders for dependencies.
  - A task-fetching unit dispatches each task as soon as its inputs resolve; no LLM is involved in dispatch.
  - The planner streams tasks as it writes them, and a replanner handles dynamic cases.
- **Bottleneck:** ReAct's one-tool-call-per-LLM-turn serial loop.
- **Gains [P]:**
  - HotpotQA: 7.12 → 3.95 s (1.80×) and 3.37× lower cost, with accuracy flat (62.5 → 62.0).
  - Movie Recommendation: 3.74× latency and 6.73× cost.
  - ParallelQA: up to about 9% higher accuracy.
  - Streaming the planner alone gave only 1.01–1.30×.
- **Analogy [I]:**
  - The planner should emit a per-field DAG, for example "find official ID → fetch record page → read fields A, B, C" plus "independent: field D via news search".
  - Dispatch should be event-driven (see Orca).
  - Streaming the plan gives little; the win comes from removing the reflect turns between dependent steps.

**22. ParallelSearch (2025)**
URL: https://arxiv.org/abs/2508.09303
- **Mechanism:** reinforcement learning trains a search agent to split a question into independent sub-queries and issue them in parallel. The rewards cover correctness, decomposition quality, and parallel execution.
- **Gains [P]:** +2.9% average over 7 QA benchmarks; +12.7% on parallelizable questions while using 69.6% of the LLM calls.
- **Analogy [I]:** parallel decomposition improves accuracy, not just latency, on multi-part questions. This supports Experiments 3 and 6.

### G. Test-time compute

**23. Self-Consistency (Wang et al., ICLR 2023)**
URL: https://arxiv.org/abs/2203.11171
- **Mechanism:** sample several diverse reasoning paths and take the majority final answer, marginalizing over the paths.
- **Gains [P]:** +17.9 (GSM8K), +11.0 (SVAMP), +12.2 (AQuA), +6.4 (StrategyQA), +3.9 (ARC-c) over chain-of-thought.
- **Analogy [I]:** our "2 agreeing sites" rule is self-consistency over sources. Self-consistency only works when the samples are independent.
  - **Copycat and aggregator pages are correlated samples.** Agreement between them is one vote counted twice.
  - The agreement check must measure independence, using quote near-duplication and aggregator families. Counting distinct domains is not enough.

**24. Adaptive-Consistency (EMNLP 2023)**
URL: https://arxiv.org/abs/2305.11860
- **Mechanism:**
  - Sample one at a time and stop when a lightweight criterion says the majority is settled.
  - The criterion is a Dirichlet/Beta posterior over the vote distribution.
- **Gains [P]:** up to 7.9× fewer samples with an average accuracy drop under 0.1%, across 17 datasets and 3 LLMs.
- **Analogy [I]:**
  - The stop rule should be posterior-based: "probability the current leading value stays the leader if I fetch one more independent source".
  - Our current rule (2 domains agree) ignores how many sources disagreed and how independent the agreeing ones were.

**25. Snell et al. — Scaling LLM Test-Time Compute Optimally (2024)**
URL: https://arxiv.org/abs/2408.03314 (HTML read)
- **Mechanism:**
  - The best use of test-time compute depends on difficulty, binned by the model's own pass rate.
  - Easy questions do best with sequential revisions. Harder ones do best with a mix of sequential and parallel sampling and with PRM-guided beam search.
  - Best-of-N beats beam search on easy questions and at high budgets.
- **Gains [P]:**
  - Compute-optimal allocation is more than 4× as efficient as best-of-N.
  - At equal FLOPs, a small model plus test-time compute can beat a 14× larger model on questions it sometimes solves.
  - On the hardest bin, extra compute gives very little.
- **Analogy [I]:** spend the extra rounds on the medium bin.
  - Easy questions stop after one read.
  - Medium questions get parallel diverse branches.
  - Questions that are hopeless after N rounds should stop rather than burn budget.
  - The difficulty bin should come from our own outcome data (see 9, 11, and 13).

**26. Large Language Monkeys — repeated sampling (2024)**
URL: https://arxiv.org/abs/2407.21787
- **Mechanism:** repeated sampling raises coverage, the fraction of problems where at least one sample is right, roughly log-linearly in the number of samples.
- **Gains [P]:**
  - SWE-bench Lite went from 15.9% with 1 sample to 56% with 250 samples when a verifier was available.
  - Without a verifier, majority vote and reward models plateau after a few hundred samples.
- **Analogy [I]:** "find all" is a coverage problem with a **verifier we already have** (a quote check plus an entity check per item).
  - So the union of N independent search branches should keep gaining items, unlike a majority vote.
  - That is the main lever for list completeness.

### H. Prompt and context compression

**27. LLMLingua (EMNLP 2023)**
URL: https://arxiv.org/abs/2310.05736
- **Mechanism:**
  - A small LM's perplexity drives coarse-to-fine compression.
  - A budget controller sets per-section ratios.
  - Token-level compression runs iteratively, and instruction tuning aligns the small LM with the target LM.
- **Gains [P]:** up to 20× compression with little performance loss (GSM8K, BBH, ShareGPT, arXiv).

**28. LongLLMLingua (ACL 2024)**
URL: https://arxiv.org/abs/2310.06839
- **Mechanism:** question-aware coarse-to-fine compression, with document reordering to counter "lost in the middle".
- **Gains [P]:**
  - NaturalQuestions: up to +21.4% accuracy with about 4× fewer tokens (GPT-3.5).
  - LooGLE: 94% cost reduction.
  - About 10k-token prompts at 2–6× compression: 1.4–2.6× lower end-to-end latency.

**29. LLMLingua-2 (2024)**
URL: https://arxiv.org/abs/2403.12968
- **Mechanism:** compression is framed as token classification with a small bidirectional encoder (XLM-RoBERTa), trained on data distilled from an LLM.
- **Gains [P]:** 3–6× faster than earlier compressors; 1.6–2.9× end-to-end latency at 2–5× compression.

**30. RECOMP (ICLR 2024)**
URL: https://arxiv.org/abs/2310.04408
- **Mechanism:**
  - An extractive compressor picks the useful sentences from retrieved documents; an abstractive compressor writes a cross-document summary.
  - Both are trained for end-task utility.
  - **Selective augmentation:** the compressor may return an empty string when the documents do not help.
- **Gains [P]:** compression to as little as 6% of the original with minimal loss on language modeling and open-domain QA.

**31. Selective Context (EMNLP 2023)**
URL: https://arxiv.org/abs/2310.06201 (HTML read)
- **Mechanism:**
  - Score lexical units by self-information (−log p from a small causal LM) and drop those below a percentile.
  - Phrase-level units work best; sentence-level units are unstable.
- **Gains [P]:**
  - At 50% reduction: 36% less memory and 32% less inference time; BERTScore −0.023, faithfulness −0.038.
  - Degradation is marginal at ratios ≤ 0.35 and becomes noticeable at 0.5 and above, where unfaithfulness rises to 3.8–8.6%.
  - QA degrades more gracefully than reconstruction.

**Analogy for 27–31 [I].** About half our cost is the reader reading about 23k snippet tokens.
- Our reader must return **verbatim quotes that code verifies**. So the compressor must be **extractive, at sentence or phrase level, and keep the original text exactly**. LLMLingua-style token dropping would break quote verification.
- RECOMP-extractive plus "return empty" is the right model. Do it **in code, with no LLM**:
  - Split snippets into sentences.
  - Score each sentence by matches with the task keys (`_keys()`), the slot descriptions, and value-like tokens (numbers, dates, capitalized names).
  - Keep the top sentences plus ±1 neighbour, and drop sources that score zero.
- LongLLMLingua's reordering lesson: put official, high-relevance sources first and last, not in the middle.
- Selective Context's curve says to stay at or below about 50–60% reduction at first, then tighten if offline recall holds.

### I. Speculation at the agent / RAG level

**32. Speculative RAG (2024)**
URL: https://arxiv.org/abs/2407.08223
- **Mechanism:**
  - A small specialist model writes several drafts in parallel, each from a different subset of the retrieved documents.
  - A large generalist model scores the drafts in one pass.
- **Gains [P]:** PubHealth: up to +12.97% accuracy and 50.83% lower latency vs conventional RAG.
- **Analogy [I]:**
  - Split the evidence **by source class**: official vs independent secondary vs aggregator/copycat.
  - Draft each field from each partition separately with Haiku.
  - If the official partition yields a value, it wins. If the partitions disagree, that is the signal to escalate or hop to the record, not to take the majority.
  - This directly targets "answer taken from copycat instead of official record".

**33. Speculative Actions (ICLR 2026 oral)**
URL: https://arxiv.org/abs/2510.04371 (HTML read)
- **Mechanism:**
  - A fast Speculator predicts the agent's next tool calls and launches them in parallel with the slow Actor.
  - Results are used only if the Actor's actual call matches exactly (API name and parameters).
  - This keeps the method lossless.
- **Gains [P]:**
  - Up to 55% next-call prediction accuracy and up to 20% end-to-end lossless speedup (abstract).
  - HotpotQA/ReAct: top-3 next-call prediction up to 46%; no end-to-end speedup is given for that environment.
  - Exact matching is strict: "even minor parameter differences (synonyms, word order) count as mismatches".
- **Analogy [I]:**
  - Speculate **actions**, not answers. For example, while the reader runs, launch the 2–3 most likely gap searches for each unconfirmed field.
  - We do not need exact-match losslessness. Speculative results can simply join the evidence pool, because every value still has to pass quote verification.
  - So our effective α is "did this result yield verified evidence", which is much looser than "did it equal the reflect call", and therefore higher.

**34. SpecHop (2026)**
URL: https://arxiv.org/abs/2605.21965
- **Mechanism:**
  - Fast but unreliable "speculator tools" predict tool observations in multi-hop tool use.
  - Several speculative threads stay active at once; they are checked asynchronously as the real results arrive, and wrong threads are discarded.
- **Gains [P]:** up to 40% lower latency on retrieval-augmented multi-hop tasks (abstract).
- **Analogy [I]:**
  - A Linkup /search snippet is a cheap, unreliable predictor of what the official page says.
  - Start the next hop, the dependent search keyed on an ID read from a snippet, before the official fetch confirms the ID. Keep that thread only if the fetch agrees.

**35. AOSpec (2026)**
URL: https://arxiv.org/abs/2608.00881
- **Mechanism:**
  - Speculates on both actions and observations.
  - Expected Value Decoding picks which observations to speculate on by expected latency saved, not by probability.
  - A joint action-state check runs before a speculated result is reused.
- **Gains [P]:** mean end-to-end latency −11.8% to −32.5%; p99 up to −42.8% (Terminal-Bench).
- **Analogy [I]:** rank speculative fetches by (probability of being useful × serial time saved). An official record page that would otherwise be fetched 2 rounds later saves about 6–8 s; a third snippet search saves almost nothing.

---

## Part 2 — Cross-cutting lessons [I]

1. **Speculation only pays when α is high.** Our value-drafting failed because the strict verifier made α close to 0.
   - Actions (URLs, queries, record IDs) have far higher α than values.
   - The verifier for a speculated action is "did it yield quote-verified evidence", which needs no match against what the planner would have done.
   - Sources: Leviathan, EAGLE-2, Speculative Actions.
2. **A verifier is only as good as its independence.**
   - Self-consistency, best-of-N, and two-site agreement all assume independent samples. Copycats break this.
   - Fix the agreement check before adding more sampling.
   - Sources: Self-Consistency, Large Language Monkeys, Speculative RAG.
3. **Routers and stop rules must be trained or calibrated on our own outcomes.** Prompt-based routing is close to random without in-domain labels.
   - Calibrate the threshold for a target error rate on a held-out split (Learn-then-Test), rather than on average accuracy.
   - Sources: RouteLLM, AutoMix, CALM, Gupta et al.
4. **Lists have a verifier, so coverage scales with parallel branches.** Single-value questions need verification more than more sampling.
   - Sources: Large Language Monkeys, Snell et al.
5. **Round barriers are request-level batching.** Event-driven, per-field dispatch removes the wait for the slowest call.
   - Sources: Orca, LLMCompiler.
6. **The cheapest token is the one never sent.** Extractive, code-level compression that keeps quotes verifiable is the safe form for us.
   - Sources: RECOMP, Selective Context, LongLLMLingua.

---

## Part 3 — Proposed experiments, ranked by expected value

**Measurement protocol for all experiments [I]**
- **Noise floor.** With 150 questions at about 50–70% accuracy, one run's standard error is about 4 points.
  - Use **paired** comparisons on the same questions (McNemar on the discordant pairs).
  - Run baseline twice once to measure run-to-run noise. LLM nondeterminism plus live web results can move accuracy by several points on their own.
  - Treat anything under about 5 points on the hard set as noise unless it repeats.
- **Replay harness (strongly recommended before Experiments 2, 5, and 4b).**
  - Freeze the search and fetch results from one baseline run (they are in the traces/ledger).
  - Re-run only the reader or verifier variants on those frozen inputs.
  - This removes web variance, costs only LLM tokens (about $2–5), and gives a direct metric: **field-level evidence recall vs the frozen baseline**, plus judge accuracy.
- **Report for each run:**
  - hard and everyday accuracy
  - accuracy on subsets: list, "latest", official-record, and copycat-prone questions (tag these once)
  - p50 and p90 latency
  - $/question split by step (plan, search, fetch, read, reflect, write)
  - reader input and output tokens
  - list item count vs reference
- **Guardrail:** the everyday set (30 questions) must not regress by more than one question.

---

### 1. Calibrated per-field stop/continue rule (CALM + Learn-then-Test + post-hoc deferral)

**Change [I]:**
- Replace the hard rule "confirmed = tier-3 or 2 domains agree" and "stop when a round adds nothing" with a learned per-field score P(field correct). Features:
  - best tier
  - number of *independent* agreeing domains (see Experiment 4)
  - number of disagreeing values
  - whether the value came only from aggregator pages
  - source `published_at` age vs "latest/current" wording in the field description
  - entity-match score
  - round index
  - question type
- Fit a logistic regression on the judge-labeled `results_v3*` runs, per field where labels allow, otherwise per question.
- Choose the threshold on a calibration split, Learn-then-Test style: the highest-recall threshold whose "stopped but wrong" rate is ≤ target, for example 5%, with a binomial upper bound.
- Fields below the threshold keep researching (targeted official search or record hop) up to the round cap. Fields above it stop, even if only one source supports them.

**Expected effect [I]:**
- Hard-set accuracy +3 to +6 points, mostly from not stopping on a lone plausible copycat value.
- Cost: about −10% on everyday questions (earlier stop) and +5–15% on hard questions (more rounds when uncertain).
- Latency roughly flat on average, with a higher p90.

**Measure:**
- Offline first: AUROC/AUPRC of the score for predicting judge-correct on held-out questions, compared with the current rule's implied accuracy.
- Then one live run on 150+30, plus a second run with a different calibration split, to check that it generalizes.

**Risk:**
- Small label set: a few hundred fields can overfit. Keep it to fewer than 10 features and do not use trees.
- Label noise from the judge.
- The rule can only continue usefully if the follow-up actions find something new.

**EV: highest.** It attacks two of the four measured weaknesses (stopping at the first plausible answer, copycat answers), and it is mostly code plus one cheap fitting script.

---

### 2. Extractive, quote-preserving snippet compression before the reader (RECOMP-extractive + Selective Context + LongLLMLingua ordering)

**Change [I]:**
- In `_extract_batch`, before building `docs`, apply the code-only compression described in the Section H analogy:
  - Split each snippet into sentences.
  - Score each sentence by matches with task keys, slot descriptions, and value-like tokens: numbers, dates, money, capitalized multi-word names, and record-ID regexes from `sources.py`.
  - Keep the top-k sentences per source plus ±1 neighbour, joined by " … ".
  - Drop sources that score zero (RECOMP's empty string).
- Keep full text for tier-3 pages, but window them around matches.
- Order the prompt with the highest-tier and highest-relevance sources first.
- Output diet:
  - Tell the reader to emit evidence only for fields **not yet confirmed**.
  - Cap quotes at about 30 words, since output tokens cost about 5× input.
- Start at about 50% token reduction and tighten only if replay recall holds.

**Expected effect:**
- Reader input tokens −50–65%.
- Total cost −20–30% ($0.10–0.12 → about $0.08), because the reader is about half the cost.
- Latency −1 to −2 s from shorter reader prefill.
- Accuracy −1 to +1 point. LongLLMLingua reports gains from less distraction; Selective Context reports small losses at 50%.
- The quote check still works because the kept text is byte-identical.

**Measure:**
- Replay harness: field-level evidence recall vs the uncompressed reader on frozen inputs. Target ≥ 97% recall at the chosen ratio.
- Then one live 150+30 run for end-to-end cost and accuracy.

**Risk:**
- The answer sits in a sentence with no keyword overlap, for example "It was founded in 1998" where the subject is a pronoun. The ±1 neighbour window and staying at 50% limit this.
- Dates in tables lose their headers.

**EV: very high on cost, low risk.** It is pure code and can be tested offline for about $3.

---

### 3. Parallel, diverse branches with a verified union for "find all" lists (Large Language Monkeys + Skeleton-of-Thought + ParallelSearch)

**Change [I]:**
- For `list_task`, replace the serial `_list_rounds` loop with a skeleton step:
  - The planner (Haiku, one call) names 3–5 **independent places** where items are listed. Examples: official registry or list page, press releases or filings by year, a Wikipedia/aggregator list used only as leads, news by period, the domain-specific database.
  - Issue one search per branch in parallel, restricted to the official domain where one exists.
  - Fetch the top list page per branch, also in parallel.
  - Read all branches.
  - Take the union of items that pass the quote check and the entity check.
- Add a capture-recapture stop rule. This is **my proposal, not from the papers**: if branches A and B find n₁ and n₂ items with m in common, estimate the total as N ≈ n₁·n₂/m (Lincoln–Petersen).
  - Continue for one more round only if N − found ≥ 1.5 and budget remains.
  - Items found by an aggregator but not the official source are kept as leads and hop to the record.

**Expected effect:**
- List items 1.7 → 3.0–4.0 (vs Exa's 4.9).
- List-question accuracy and recall +10–20 points.
- Cost +$0.02–0.05 per list question (3–5 extra searches, 1–3 fetches, one bigger read).
- Latency +1–3 s, since it is parallel and not serial.
- No effect on non-list questions.

**Measure:**
- Item recall and precision against reference lists on the list subset of the 150.
- The everyday set as a guardrail.
- Can be run on only the list subset for about $5.

**Risk:**
- Lower precision: near-duplicate items and entities from neighbouring lists. Mitigate with entity normalization.
- The read grows with more branches; combine with Experiment 2.

**EV: high.** It addresses the biggest measured gap. The published coverage scaling with a verifier transfers directly because our quote check is a real verifier.

---

### 4. Independence-aware agreement and partitioned drafting against copycats (Self-Consistency independence + Speculative RAG)

**Change [I]:**
- **4a (code only).** In `confirmed_slots`, two sites count as agreeing only if:
  - their supporting quotes are **not near-duplicates** (for example, token-set Jaccard < 0.6 over the quote ±200 characters of context), and
  - neither domain is on an aggregator/copycat list, or they come from different "families".
  - The aggregator/copycat list should be learned from the traces: domains whose wrong values were judge-flagged.
- **4b.** Before writing, Haiku drafts each field separately from three partitions of the evidence: official, independent secondary, aggregator.
  - If the official partition has a value, use it.
  - If official and aggregator disagree, force one hop to the record for that field.
  - If only the aggregator has the field, mark it low-confidence for the stop rule (Experiment 1).

**Expected effect:**
- Hard-set accuracy +2 to +4 points on copycat-prone questions.
- 4a costs nothing.
- 4b adds about $0.003 and 1–3 s, and only on questions with conflicts.

**Measure:**
- Tag the copycat-prone subset from past failures, then compare wrong-from-aggregator counts.
- 4a can be replayed offline on frozen ledgers: count fields whose confirmed status flips, and check those flips against judge labels.

**Risk:**
- Too strict, causing more rounds on legitimate syndicated facts (wire stories). Exempt news wire syndication for news-type fields.

**EV: high, very cheap.** 4a also improves the features for Experiment 1.

---

### 5. Haiku-first reader cascade with escalation on uncertainty (FrugalGPT + AutoMix)

**Change [I]:** if the reader is currently Sonnet:
- Run Haiku as the first-pass reader on all (compressed) sources.
- Code verifies the quotes.
- Escalate to Sonnet only:
  - (a) sources for fields with no verified evidence after the Haiku pass,
  - (b) fields where Haiku returned conflicting values, and
  - (c) tier-3 pages, where reading errors are most costly.
- Calibrate the escalation set on about 50 replayed questions (AutoMix shows about 50 examples are enough).

**Expected effect:**
- Reader cost −40–60%, which is −15–25% total on top of Experiment 2.
- Latency −0.5 to −1.5 s, because Haiku is faster.
- Accuracy −0 to −2 points. The risk is entity or date confusion that a quote check cannot catch.

**Measure:**
- Replay harness: field-level agreement between the Haiku-cascade and the all-Sonnet reader, with judge accuracy on the disagreements.
- Then live.

**Risk:**
- Haiku extracts a correctly quoted but wrong-entity value. Mitigation: the entity check is in the escalation rule.
- If the reader is already Haiku in the preset being benchmarked, this experiment is moot; use the budget for 9 instead.

**EV: medium-high on cost.**

---

### 6. Event-driven, per-field pipeline instead of round barriers (Orca iteration-level scheduling + LLMCompiler DAG)

**Change [I]:**
- Replace `gather(search round) → _extract() → reflect → gather(...)` with an asyncio task graph:
  - Each search or fetch completion triggers a reader call on its sources, micro-batched to the 2–3 that arrive within about 300 ms.
  - Each field's state change triggers that field's next action (record hop, targeted official query) without waiting for the other fields.
  - The writer starts when every field has passed the stop rule (Experiment 1) or hit its cap.
- Have the planner emit dependencies explicitly ("needs record ID from field X"), as in LLMCompiler.

**Expected effect:**
- Latency −15–30% on multi-field hard questions, by removing waits on the slowest call and the global reflect turns.
- Cost roughly flat to +10%: more, smaller reader calls repeat the prefix (pair with Experiment 10).
- Accuracy flat.

**Measure:** p50/p90 latency on the 150. Check with a paired comparison that accuracy did not move.

**Risk:**
- Engineering complexity.
- Harder to debug and trace.
- Small reader batches lose cross-source context: the reader may not notice that two sources conflict. Keep the conflict check in code.

**EV: medium-high for latency, medium build cost.**

---

### 7. Speculate actions, not values, with confidence-gated breadth (Speculative Actions + SpecHop + EAGLE-2 + AOSpec)

**Change [I]:** while the reader is running, launch speculatively:
- (a) For every distinct record ID or official URL in snippets (lookahead n-grams), the record fetch.
- (b) For each field likely to be unconfirmed, 1–2 templated gap searches (`"<subject> <field>"` restricted to the authority domains, and a `date_from`-filtered variant for "latest" fields).
- (c) Rank (a) and (b) by P(yields verified evidence) × serial seconds saved, and launch the top 3–5.

Results simply join the evidence pool; no match against reflect is required. Then:
- Skip reflect when the speculative results already confirm every field.
- Log α per question type and disable speculation for types with α < 0.3.

**Expected effect:**
- Latency −2 to −4 s on hard questions, by removing about one reflect → search round.
- Cost +$0.01–0.02 for the extra searches and fetches, partly offset by skipped reflect calls.
- Accuracy 0 to +2 points, because more official pages get read.

**Measure:**
- α (share of speculative actions yielding verified evidence)
- the share of questions where reflect was skipped
- latency and cost deltas

**Risk:**
- More sources read, which raises reader cost. Gate this through Experiment 2's compression and relevance filter.

**EV: medium.** This is the reframe of the speculation idea that failed: our existing `fetch:speculative` covers about 2 official pages, and this generalizes it.

---

### 8. Recency check for "latest/current" fields (difficulty-dependent compute, Snell et al.; staleness as a deferral feature, Gupta et al.)

**Change [I]:** detect fields whose description or task says latest, current, most recent, as of, or now.
- For those fields, require evidence with `published_at` within N months (12 by default, tuned per type), or an official page that shows an "as of" or "updated" date.
- Otherwise run one `date_from`-filtered search plus one search on the official site's news or releases page, and prefer the newest dated value.
- Feed source age into Experiment 1's features.

**Expected effect:**
- +3–8 points on the "latest" subset, which is maybe +1–2 points overall.
- +$0.01 and +2 s on those questions only.

**Measure:** accuracy on the tagged "latest" subset, and the count of stale answers flagged by the judge.

**Risk:**
- `published_at` is missing or wrong on many pages.
- A newer page that repeats old data. Prefer an explicit "as of" date in the quote.

**EV: medium.** Narrow but direct, and cheap.

---

### 9. Writer cascade and writer diet (FrugalGPT; DistServe/Splitwise phase-appropriate resources)

**Change [I]:**
- If every field passed the stop rule with no conflicts and the answer is short, Sonnet writes. Otherwise Opus writes.
- Give the writer only the confirmed evidence (value, quote, URL, tier), not raw sources.
- Set an explicit output-length cap that depends on the answer type.

**Expected effect:**
- Writer cost −30–60% on easy questions, maybe −8–15% total.
- Latency −1 to −2 s from Sonnet decoding faster and from shorter outputs.
- Accuracy roughly flat on easy questions; there is a risk on nuanced synthesis.

**Measure:** paired accuracy on the questions routed to Sonnet. Run the judge on answer quality, not only correctness.

**Risk:** subtle loss in answer quality or format that the judge under-weights.

**EV: medium-low.** Measure the writer's share of cost first; if it is under 20%, skip.

---

### 10. Prompt-prefix caching and content-addressed source dedup (RadixAttention/PagedAttention; GPTCache-style route cache with held-out evaluation)

**Change [I]:**
- Add `cache_control` to the static reader prefix (system + task + slots), and reorder it to come before the sources.
- Do the same for the reflect prefix.
- Make sure re-surfaced identical source text is never re-read. Key on a content hash, not the URL.
- For the route cache, **evaluate only cold or held-out**. Split the 150 into folds, warm on fold A, test on fold B; never report warm-on-same-questions numbers, since that is leakage.

**Expected effect:**
- Cost −2–6%, larger if Experiment 6 makes reader calls smaller and more numerous.
- Latency −0.2 to −0.5 s.
- Accuracy unchanged.
- The route cache measured properly could be +0 to +3 points on held-out questions of a recurring type; there is no published number for this setting.

**Measure:** `cache_read_input_tokens` in the traces (already logged in `llm.py`), and cost per step.

**Risk:**
- Nearly none for prefix caching. Check the per-model minimum cacheable length; short prefixes silently do not cache.
- Stale-fact risk for the fact cache (GPTCache false hits). Add per-field TTLs.

**EV: low but nearly free.** Do it alongside Experiment 6.

---

### Suggested order and budget

| Rank | Experiment | Main target | Est. $ to test | Offline-testable first? |
|---|---|---|---|---|
| 1 | Calibrated stop rule | accuracy (premature stop, copycat) | $1 fit + $20 live (+$20 confirm) | yes (AUROC on logs) |
| 2 | Extractive compression + output diet | cost, latency | ~$3 replay + $20 live | yes |
| 3 | Parallel list branches + capture-recapture stop | list completeness | ~$5 list subset + $20 | partly |
| 4 | Independence-aware agreement / partitioned drafting | accuracy (copycat) | ~$1 replay + $20 | yes (4a) |
| 5 | Haiku-first reader cascade | cost | ~$3 replay + $20 | yes |
| 6 | Event-driven per-field pipeline | latency | $20 | no |
| 7 | Action speculation with α-gating | latency | $20 | partly (α from traces) |
| 8 | Recency check | stale "latest" | ~$5 subset | no |
| 9 | Writer cascade | cost | $20 | partly |
| 10 | Prefix caching + held-out route cache | cost | rides along | n/a |

- Experiments 2, 4a, and 10 are code-only and can ship together as a cost/latency baseline.
- Then run 1 on top, because 1 uses 4a's independence count as a feature.
- Then run 3.
- Total for the top five with confirmations is about $120–150.

**Expected combined effect [I], not measured:**
- Hard accuracy: +5 to +10 points.
- List items: about 3–4.
- Cost: about $0.07–0.09 per question.
- Latency: 12–15 s.
