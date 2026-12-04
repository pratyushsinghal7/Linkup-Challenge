# Papers on LLM agents, RAG and agent efficiency: what to borrow for the Linkup research agent

Written 2026-12-02. 32 primary sources were read. Full PDFs were downloaded from arXiv and converted with
`pdftotext`, then the abstract, method, results tables and ablations were read for each. One extra item
(Parallel's FindAll blog) was seen only in search results and is marked as such.

**Labels used throughout**
- **[P] Published:** a number or claim taken from the paper itself, with its benchmark and model named.
- **[I] Inference:** my reasoning about how the idea carries over to our agent. Nothing marked [I] has been
  tested.

**Our failure modes, with the codes used below.** Sources: `results_v3/loss_diagnosis.md` and
`results_v3/summary_matched.md`.

| Code | Failure mode | Size |
|---|---|---|
| F1 | Exa cited the official database and we did not | 84% of losses |
| F2 | Stopped early because every field had *some* evidence | 69% of losses |
| F3 | Never opened a page; worked from snippets only | 70% of losses |
| F4 | Right value was in our evidence but the writer wrote a different one | 38 losses; 35 of 114 in the matched comparison |
| F5 | Find-all lists too short | 1.7 items returned vs 4.9 that exist |
| F6 | Stale "latest" values | (no count) |
| F7 | Reached the right official site but not the right record | 59 of 114 matched losses, the largest bucket |
| F8 | Linkup never returned the official database | ~26% of losses |
| L | Latency (14–17 s per question) and cost ($0.10–0.12 per question) | — |

**Lessons from things already tried.** v2 combined official routing, trust tiers, record hops, a cache and a
find-all loop. It scored 50–60% on matched subsets and cost $0.15–0.18 per question, versus 63–65% for the
baseline and hybrid. Speculative guess-then-check scored 52%. Because v2 changed many things at once, nobody
knows which part hurt.

[I] Every experiment below is therefore a **single-variable change on top of the best current configuration
(hybrid, 65%)**, gated to the question types it targets.

---

## 1. Parallel and planned tool use

### ReWOO: Decoupling Reasoning from Observations (Xu et al., 2023)
URL: https://arxiv.org/abs/2305.18323
- **Mechanism.** The system has three parts:
  - A *Planner* writes the whole tool plan up front, using placeholders (#E1, #E2…) for evidence that later
    steps depend on.
  - *Workers* run the tool calls.
  - A *Solver* reads the plan plus the evidence and answers. It is told to use the evidence "with caution",
    which lets it partly make up for a bad plan.
- **Problem solved.** ReAct-style loops re-send the growing history on every step, so the token cost grows
  roughly quadratically.
- **[P] Gains.**
  - HotpotQA with GPT-3.5: accuracy 42.4 vs ReAct 40.8, using 1,986 vs 9,795 tokens (about 5× fewer). Cost per
    1k questions was $3.97 vs $19.59.
  - Robust when tools fail.
  - Planning was distilled into a 7B model.
- **Limitation.** The plan is static, so it cannot react to what it finds.
- **[I] Mapping.**
  - Targets L. Our plan → search → read → reflect → search loop pays serial latency at every hop.
  - The placeholder idea fits well: "fetch the record URL that appears in #E1 results" can be planned before
    #E1 exists.
  - It does not by itself fix F2 or F3. A static plan is exactly what stops early.

### LLMCompiler: An LLM Compiler for Parallel Function Calling (Kim et al., ICML 2024)
URL: https://arxiv.org/abs/2312.04511
- **Mechanism.** The system has three parts:
  - A *Function-Calling Planner* emits a task DAG with dependencies.
  - A *Task Fetching Unit* dispatches each task as soon as its inputs resolve. The planner output is
    streamed, so execution starts before planning finishes.
  - An *Executor* runs tasks in parallel.
  - Optional *dynamic replanning* sends intermediate results back to the planner.
- **Problem solved.** ReAct calls functions one at a time. ReAct also shows "looping and early stopping"
  (the paper's words) on intermediate results.
- **[P] Gains.**
  - HotpotQA: 1.80× speedup at equal accuracy (62.00 vs 62.47).
  - Movie Recommendation: 3.74× speedup and +4.7 accuracy (77.13 vs 72.47).
  - Up to 6.7× cost reduction and up to ~9% accuracy gain vs ReAct.
  - Faster than OpenAI parallel function calling on ParallelQA.
  - WebShop: up to 101.7× speedup and +25.7% success.
- **[I] Mapping.**
  - L: our kickoff already runs the initial search, the official search and the record fetch in parallel. The
    gap rounds and the reading do not.
  - Streaming matters: each source can be read as soon as it lands, instead of reading in batches after a whole
    round.
  - The paper also blames serial ReAct for premature stopping. That is our F2.

### Plan-and-Act (Erdogan et al., ICML 2025)
URL: https://arxiv.org/abs/2503.09572
- **Mechanism.** A Planner model writes a high-level plan and an Executor turns it into concrete actions. With
  *dynamic replanning*, the Planner rewrites the plan after every Executor step. This lets the plan carry
  forward what has been learned, such as "top contributor = X", which also acts as memory.
- **[P] Gains.** On WebArena-Lite:
  - Dynamic replanning raised success from 43.63% to 53.94% (+10.3 pp), the biggest single ablation step.
  - Adding CoT raised it to 57.58% (SOTA at the time).
  - WebVoyager text-only: 81.36%.
  - Error analysis: a *static* planner pushes analysis of dynamic content onto the Executor, which fails at it.
- **[I] Mapping.**
  - F7 and F2: our plan is made once before evidence exists. The record we need (for example, which of three
    Form D filings is the right one) is only identifiable after the first results.
  - Replanning after the first read lets the agent re-aim at the right record.
  - Use it in combination with LLMCompiler: plan a DAG, then replan once after the first read.

### ParallelSearch (Zhao et al., 2025)
URL: https://arxiv.org/abs/2508.09303
- **Mechanism.** RL training that rewards three things: (a) spotting independent sub-queries, (b) issuing them
  in one round, and (c) getting the answer correct.
- **[P] Gains.**
  - +2.9% on average over Search-R1-style baselines across 7 QA benchmarks.
  - On parallelizable questions: +12.7% while using 69.6% of the LLM calls.
- **[I] Mapping.**
  - We cannot train, but the behaviour can be prompted: the planner should emit all independent sub-queries
    (per field, per list partition) in one wave.
  - Strongest fit is F5 (lists) and multi-field enrichment rows.

---

## 2. Speculative actions and planning

### Speculative Actions: A Lossless Framework for Faster Agentic Systems (Ye et al., ICLR 2026 oral)
URL: https://arxiv.org/abs/2510.04371
- **Mechanism.** A fast *Speculator* model guesses the next API call(s), or the tool response, and those calls
  are run ahead of time in parallel. A result is *committed only if the real Actor's choice matches*;
  otherwise it is discarded. "Lossless" means the trajectory is identical to sequential execution.
- **[P] Gains.**
  - Up to 55% next-API-call prediction accuracy and up to 20% end-to-end latency reduction.
  - Chess: 19.5% average time saved with 3 predictions.
  - HotpotQA web search: up to 46% top-3 strict-match next-call accuracy. Weaker speculators matched more
    often because their phrasing was more predictable. No end-to-end speedup was reported for HotpotQA.
  - The paper gives a cost–latency analysis of how many branches to launch.
- **[I] Mapping.**
  - L only. Our existing "speculative prefetch" of the top-2 official URLs is a one-step version of this.
  - Our failed "guess-then-check" speculated *answers*. That is lossy (a guessed value can bias search or be
    confirmed by a copycat page).
  - This paper speculates *actions*, so a wrong guess wastes only money, never accuracy. That distinction is
    why it is worth revisiting.

### Interactive Speculative Planning (Hua et al., 2024)
URL: https://arxiv.org/abs/2410.00079
- **Mechanism.**
  - A cheap *approximation agent* proposes plan steps one after another.
  - A strong *target agent* checks each step asynchronously.
  - On a mismatch, the downstream work is cancelled and the target's step is used.
  - The UI shows approximate results to the user, who can interrupt.
- **[P] Gains.** The abstract gives no headline numbers. The body has a theoretical latency/token analysis:
  - Worst case is no slower than the target alone.
  - Extra tokens are paid for rejected speculative steps.
- **[I] Mapping.**
  - L, with Haiku as the approximation agent and Sonnet as the target.
  - Most useful as a UX idea: stream a provisional answer at about 5 s while verification continues.

### Dynamic Speculative Agent Planning, DSP (Guan, Hua et al., ICLR 2026)
URL: https://arxiv.org/abs/2509.01920
- **Mechanism.** This builds on ISP.
  - A small DistilBERT regressor predicts how many steps *k* to speculate from the current trajectory. It is
    trained online with TD(λ) and needs no pre-deployment data.
  - A knob (expectile τ, offset β) trades latency against cost.
- **[P] Gains.**
  - OpenAGI: about the same time reduction as fixed k=6 (25.3% vs 25.9%) at about 35% lower cost. Redundant
    cost fell by about 60%.
  - The headline is about 30% lower total cost at comparable speed.
- **[I] Mapping.** If we speculate, pick the depth per question type from logged hit rates (Form D vs EU
  tenders), not a constant.

---

## 3. Adaptive retrieval

### Self-RAG (Asai et al., ICLR 2024)
URL: https://arxiv.org/abs/2310.11511
- **Mechanism.** The LM is trained to emit reflection tokens:
  - Retrieve: whether to retrieve.
  - IsRel: whether a passage is relevant.
  - IsSup: whether the output is supported by the passage.
  - IsUse: whether the output is useful.
  
  A threshold δ on P(Retrieve) controls how often retrieval fires. Segment-level beam search is weighted by
  the critique scores.
- **[P] Gains (13B model).**
  - PopQA 55.8 vs ChatGPT 29.3 and retrieval-ChatGPT 50.8.
  - ASQA citation precision/recall 70.3/71.3 (Ret-ChatGPT 65.1/76.6).
  - Ablation: removing the IsSup-weighted selection drops ASQA precision.
  - Retrieving less hurts PopQA (long-tail facts) much more than PubHealth.
- **[I] Mapping.**
  - Our setting resembles PopQA: long-tail entities and fresh records, where retrieval and *support checking*
    matter most.
  - The useful idea is IsSup as a hard gate on each field: is this exact value supported by this exact quote
    from *this record*? Our reader already verifies quotes in code. The missing piece is "is this quote from
    the right record", which is F7.

### FLARE: Active Retrieval Augmented Generation (Jiang et al., EMNLP 2023)
URL: https://arxiv.org/abs/2305.06983
- **Mechanism.** Draft the next sentence. If any token falls below confidence θ, use the draft (with the
  low-confidence tokens masked, or turned into explicit questions) as the query, retrieve, and regenerate.
- **[P] Gains.**
  - 2WikiMultihopQA EM: 51.0 vs 39.4 for single-time retrieval and 28.2 for no retrieval.
  - Beats previous-window retrieval on all four tasks.
  - Retrieving on 40–80% of sentences works best. Above about 50%, StrategyQA gets *worse* because
    unnecessary retrieval adds noise.
  - The forward-looking query (the next sentence) beats the backward-looking one (the previous sentence).
- **[I] Mapping.**
  - F2 and F6: look forward from the draft answer. Draft the answer early, find the uncertain spans ("total
    offering amount = ?", "as of which date?"), and retrieve *for those spans*.
  - With the Claude API we have no token log-probs, so ask the writer to mark spans it is unsure of. This is
    the cheap version of FLARE's explicit-question mode.

### Adaptive-RAG (Jeong et al., NAACL 2024)
URL: https://arxiv.org/abs/2403.14403
- **Mechanism.** A small T5 classifier sorts each query into A (no retrieval), B (single-step) or C (multi-step,
  IRCoT). Labels come automatically from which strategy actually succeeded, plus dataset bias.
- **[P] Gains (GPT-3.5).**
  - F1 50.91 at 1.46 s per query, versus multi-step 50.87 at 3.33 s and single-step 46.99 at 1.00 s.
  - The adaptive *oracle* reaches F1 62.80 at 1.03 s.
  - Classifier accuracy is only 54.5%, which is the bottleneck. A perfect router would add about 12 F1 *and*
    cut time.
- **[I] Mapping.**
  - Our easy/hard router helped on everyday questions. The paper's lesson is to **train the router on logged
    outcomes**: which questions were already right after round 1 and which needed the full loop, rather than
    on a planner prompt's guess.
  - Category plus surface cues (an ID in the question, "latest", "all", a date window) are probably strong
    features for our benchmark.

### CRAG: Corrective Retrieval Augmented Generation (Yan et al., 2024)
URL: https://arxiv.org/abs/2401.15884
- **Mechanism.**
  - A lightweight *retrieval evaluator* (fine-tuned T5-large) scores retrieved documents and uses two
    thresholds to choose an action:
    - **Correct:** refine the documents (decompose into strips, filter, recompose).
    - **Incorrect:** discard them and run a web search with a *rewritten keyword query*.
    - **Ambiguous:** do both.
  - The design is plug-and-play.
- **[P] Gains.**
  - PopQA: CRAG 54.9 vs RAG 50.5 (LLaMA2-7B). Self-CRAG 61.8 vs Self-RAG 54.9.
  - Biography FactScore: Self-CRAG 86.2 vs Self-RAG 81.2.
  - Ablations on PopQA:
    - Removing refinement: −5.1 / −5.6.
    - Removing query rewriting: −3.2 / −3.6.
    - Removing any one of the three actions hurts.
  - The evaluator reaches 84.3% accuracy at judging retrieval relevance, vs 58–65% for ChatGPT prompting.
- **[I] Mapping.** This is the closest published template for F3, F7 and F1. A cheap per-source evaluator
  should decide one of three things:
  - (a) The snippet *is* the record and the value is complete: use it.
  - (b) Ambiguous, meaning the right site but possibly the wrong record, or a truncated or rounded value:
    **fetch the page**.
  - (c) Wrong: rewrite the query, domain-filtered to the official database.

  Today we use (a) for everything that has "some evidence".

### IRCoT: Interleaving Retrieval with Chain-of-Thought (Trivedi et al., ACL 2023)
URL: https://arxiv.org/abs/2212.10509
- **Mechanism.** Generate one CoT sentence, retrieve with it as the query, add K paragraphs, and repeat. The
  final answer reads everything collected.
- **[P] Gains.**
  - Retrieval recall up by 11–21 points (GPT-3: +11.3 HotpotQA, +22.6 2Wiki, +12.5 MuSiQue, +21.2 IIRC).
  - QA up to +15 F1 over one-step retrieval.
  - Up to 50% fewer factual errors in CoTs.
  - Works out of distribution and with Flan-T5.
- **[I] Mapping.** F7 is a 2-hop problem: entity → record ID → record page. The record ID only appears after
  the first hop. Each reflect step should issue the *next-hop* query ("Form D CIK 000…", "NIH project number
  R01…"), not a paraphrase of the original question.

### DRAGIN (Su et al., ACL 2024)
URL: https://arxiv.org/abs/2403.10081
- **Mechanism.** It has two parts:
  - RIND decides *when* to retrieve, using token entropy × attention influence × a semantic filter.
  - QFS decides *what* to retrieve, by building the query from the tokens with the most attention across the
    whole context.
- **[P] Gains (Llama2-13B-chat).**
  - 2Wiki EM 0.304 vs FLARE 0.224 vs per-sentence retrieval 0.270.
  - HotpotQA EM 0.314 vs FLARE 0.180.
  - FLARE made the fewest retrieval calls.
- **[I] Mapping.** It needs white-box attention and log-probs, so it cannot be used directly with the Claude
  API. The transferable point is that the query should come from the *whole* information need (entity +
  constraints + missing field), not the last sentence. Our gap queries sometimes lose the constraints (city,
  date window), which feeds F7.

---

## 4. Search agents built or trained for deep research

### Search-o1 (Li et al., 2025)
URL: https://arxiv.org/abs/2501.05366
- **Mechanism.**
  - A reasoning model calls search whenever it is uncertain.
  - A separate **Reason-in-Documents** step condenses the retrieved documents, conditioned on the current
    reasoning and query, before injecting them into the reasoning chain.
- **[P] Gains.**
  - Averaged over five reasoning datasets: +4.7% over agentic RAG without the refinement step, and +3.1% over
    no-retrieval QwQ.
  - Standard one-shot RAG often *underperforms* direct reasoning on these tasks.
- **[I] Mapping.** F4: the writer sees long, noisy evidence and picks the wrong value. A per-field condensation
  step ("candidates for field X with source tier, date and quote") before Opus writes is the same idea. It is
  also cheaper, because Opus reads fewer tokens.

### Search-R1 (Jin et al., COLM 2025)
URL: https://arxiv.org/abs/2503.09516
- **Mechanism.** RL training with outcome reward. The model interleaves `<search>` calls with reasoning.
  Retrieved tokens are masked out of the loss.
- **[P] Gains.** Across 7 QA datasets: +24% (Qwen2.5-7B) and +20% (3B) over RAG baselines.
- **[I] Mapping.** We cannot train Claude. The insight is that prompting alone is "often suboptimal": models do
  not search enough or well, which is the motivation for an explicit controller (BATS-style) rather than
  relying on the model to keep going.

### WebThinker (Li et al., NeurIPS 2025)
URL: https://arxiv.org/abs/2504.21776
- **Mechanism.**
  - A **Deep Web Explorer** sub-agent searches *and navigates*: it clicks links and buttons on opened pages,
    and its own reasoning chain extracts information.
  - Think-search-draft interleaving produces reports.
  - Online DPO training.
- **[P] Gains.**
  - Beats Search-o1 by 21.9% on GAIA and 36.2% on HLE.
  - Ablations (average over GPQA, GAIA, WebWalkerQA, HLE):
    - Full system: 45.4.
    - Without link clicking: 42.6.
    - Without the Deep Web Explorer: 38.3.
- **[I] Mapping.** F3 and F7: **opening pages and following links matters**. Our record-page hop is the same
  idea, but limited to known URL patterns. A cheap "explorer" step would open the official search/listing page,
  read its links and open the matching record. That would cover F7 ("right site, wrong record").

### DeepResearcher (Zheng et al., 2025)
URL: https://arxiv.org/abs/2504.03160
- **Mechanism.**
  - End-to-end RL in the *real* web, with search plus browsing agents that read pages.
  - Multi-agent: browsing agents extract from pages segment by segment.
- **[P] Gains.**
  - Up to +28.9 points over prompt-engineered agents and +7.2 over RL agents trained in a RAG setting.
  - Behaviours that emerged: making plans, **cross-validating across sources**, self-reflection to redirect,
    and honesty when nothing is found.
- **[I] Mapping.** F2 and F1: the behaviours RL discovered are the ones our loss analysis lacks, namely
  cross-validation before stopping and redirecting after weak evidence.

### WebSailor (Li et al., Tongyi Lab, 2025)
URL: https://arxiv.org/abs/2507.02592
- **Mechanism.** Synthesizes "Level-3" high-uncertainty tasks from sampled knowledge-graph subgraphs plus
  information obfuscation. RFT cold start, then the DUPO RL algorithm.
- **[P] Gains.** BrowseComp-en/zh: WebSailor-72B 12.0/30.1, 32B 10.5/25.5, 7B 6.7/14.2. It beats all
  open-source agents and matches some proprietary ones. Its training tasks often need 40+ tool calls.
- **[I] Mapping.** The relevant lesson is a taxonomy:
  - Level 1: a single lookup.
  - Level 2: multi-hop along a clear path.
  - Level 3: high uncertainty, no clear path.

  Most of our hard benchmark is Level 2: the path entity → database → record is clear. That argues for a
  *structured* hop policy (IRCoT/Plan-and-Act style), not open-ended exploration.

### Tongyi DeepResearch Technical Report (Tongyi Lab, 2025–26)
URL: https://arxiv.org/abs/2510.24701
- **Mechanism.**
  - A 30B-A3B agentic model with agentic mid-training plus post-training.
  - **Context management** via "Markovian state reconstruction": at each step the workspace holds only the
    question, an evolving compressed report S_t, and the last action and observation.
  - **Heavy Mode:** n parallel agents each produce a compressed report, and a synthesis model merges them.
- **[P] Gains.**
  - HLE 32.9, BrowseComp 43.4, BrowseComp-ZH 46.7, WebWalkerQA 72.2, GAIA 70.9, FRAMES 90.6.
  - Heavy Mode: HLE 38.3, BrowseComp-ZH 58.1.
- **[I] Mapping.**
  - F4: an evolving per-field "report" (the candidate table) is a cleaner input to the writer than raw
    evidence.
  - Accuracy: a 2-way Heavy-lite on hard questions only is a test-time-scaling option, but expensive.

---

## 5. Query rewriting and expansion

### HyDE: Hypothetical Document Embeddings (Gao et al., ACL 2023)
URL: https://arxiv.org/abs/2212.10496
- **Mechanism.** An LLM writes a *hypothetical* answer document, which is embedded and used for retrieval.
  The dense encoder filters out the hallucinated details.
- **[P] Gains.** TREC DL19 nDCG@10: 61.3 vs Contriever 44.5 and BM25 50.6. That is comparable to fine-tuned
  Contriever-FT (62.1) with no relevance labels.
- **[I] Mapping.** F8 and F7: Linkup is a black-box search engine, so we cannot embed. The analogue is to have
  Haiku write a *pseudo record page* for the official database, then search using its **field labels and
  identifier formats** (e.g., "Total Offering Amount" "Industry Group" site:sec.gov). Never search with the
  hallucinated *values*.

### Query2doc (Wang et al., EMNLP 2023)
URL: https://arxiv.org/abs/2303.07678
- **Mechanism.** Few-shot prompt an LLM to write a pseudo-document, then concatenate it to the query (BM25:
  repeat the query to keep its weight).
- **[P] Gains.** BM25 improves by 3–15% on MS MARCO and TREC DL with no fine-tuning. Also helps dense retrievers.
- **[I] Mapping.** As for HyDE. Sparse or keyword-like search engines benefit from vocabulary expansion.
  Official databases use fixed field names ("Obligated Amount", "Award ID", "Date Signed", "Numéro SIREN")
  that users never type.

### Related evidence on query expansion: Efficient Agents (see §7)
- **[P]** On GAIA, growing the number of reformulated queries from 3 to 10 improved accuracy (49.09 → 53.33)
  *and* cost-of-pass (1.31 → 0.98).

---

## 6. Verification and attribution

### Chain-of-Verification, CoVe (Dhuliawala et al., 2023)
URL: https://arxiv.org/abs/2309.11495
- **Mechanism.**
  1. Draft an answer.
  2. Plan verification questions.
  3. Answer them *independently*. In the "factored" variant the draft is not in context, so its errors are
     not copied.
  4. Revise. "Factor+revise" adds an explicit cross-check step.
- **[P] Gains.**
  - List questions from Wikidata (Llama-65B): precision 0.17 → 0.36 (two-step); hallucinated entities fall from
    2.95 to 0.68.
  - MultiSpanQA F1: +23%.
  - Biography FactScore: 55.9 → 71.4 with factor+revise (63.7 with factored alone).
- **[I] Mapping.**
  - F4: verify each written field against the evidence *without showing the draft*. Ask "what does the
    official record say the total offering amount is?" independently, then compare to the draft.
  - F5: the list result is a warning. Verification *raises precision but shortens lists*. Pair it with
    recall-raising enumeration, or lists will shrink further.

### FActScore (Min et al., EMNLP 2023)
URL: https://arxiv.org/abs/2305.14251
- **Mechanism.** Split long-form output into atomic facts and check each against a knowledge source.
  Automated estimator.
- **[P] Gains.** The estimator has under 2% error vs humans. Biographies: InstructGPT 42.5%, ChatGPT 58.3%,
  PerplexityAI (search-augmented) 71.5%.
- **[I] Mapping.**
  - Measurement: score each *field* (atomic fact) separately, and classify every miss as wrong value, stale
    value, missing, or wrong record.
  - The F4 count can be automated: is the gold value present in any retrieved text while the answer differs?

### SAFE: Long-form factuality in LLMs (Wei et al., NeurIPS 2024)
URL: https://arxiv.org/abs/2403.18802
- **Mechanism.** An LLM agent splits a response into facts, then for each fact issues multi-step Google
  searches and decides supported or not. Also proposes the F1@K metric.
- **[P] Gains.** Agrees with crowdworkers 72% of the time and wins 76% of disagreements. More than 20× cheaper
  than humans ($0.19 per response vs $4).
- **[I] Mapping.** A cheap search-based per-fact verifier is practical. For our hard questions the check should
  be "does the *official* source support it" (fetch the record), not generic search, because copycat sites
  will "support" wrong values (F1).

### RARR: Retrofit Attribution using Research and Revision (Gao et al., ACL 2023)
URL: https://arxiv.org/abs/2210.08726
- **Mechanism.**
  1. Research stage: generate queries for each claim and retrieve evidence.
  2. Revision stage: an agreement model checks each (claim, evidence) pair, and an edit model fixes only the
     disagreeing span, preserving the rest.
- **[P] Gains.**
  - NQ: attribution 45.6 → 54.9 with about 90% preservation. Prior editors such as EFEC reached higher
    attribution but preserved only 10–16%.
  - Reasoning chains: 37.6 → 45.1.
- **[I] Mapping.** F4 is exactly a post-write agreement check. For every written field, compare it to the
  best-tier verified candidate in our ledger. If they disagree, run a minimal edit (or flag it), and leave the
  rest of the answer untouched.

---

## 7. Agent cost and efficiency

### BATS: Budget-Aware Tool-Use Enables Effective Agent Scaling (Liu et al., Google, 2025–26)
URL: https://arxiv.org/abs/2511.17006
- **Mechanism.**
  1. **Budget Tracker.** After every tool response, append a block like
     `<budget>search used: 4, remaining: 6 …</budget>`. The first turn carries a policy describing what to do
     in each budget regime.
  2. **BATS.**
     - Plan by splitting the question's clues into *exploration* clues and *verification* clues, kept in a
       tree-structured checklist.
     - When an answer is proposed, run a **constraint-by-constraint backward check**, marking each constraint
       satisfied, contradicted or unverifiable.
     - Decide **SUCCESS** (all satisfied), **CONTINUE** (some unverifiable, the path looks promising and budget
       remains) or **PIVOT** (contradiction, or the budget cannot support more).
     - On CONTINUE or PIVOT, replace the trajectory with a compact summary.
  3. **Budget forcing.** When the agent tries to stop with budget left, append "Wait, you still have remaining
     tool budget…".
- **Problem solved.** Standard agents "perform shallow searches", hit a performance ceiling, and *terminate
  prematurely because they believe they have found a sufficient answer*, even with unused budget.
- **[P] Gains.**
  - Budget Tracker alone, BrowseComp: +2.0 (Gemini-2.5-Pro, 12.6 → 14.6), +1.0 (Flash) and +1.8
    (Claude-Sonnet-4, 12.2 → 14.0). HLE-Search with Sonnet: +2.5.
  - With a budget of 10, accuracy matches ReAct with a budget of 100 (12.8 vs 12.6), with 40.4% fewer
    searches, 19.9% fewer browses and 31.3% lower cost.
  - BATS: BrowseComp 24.6, BrowseComp-ZH 46.0, HLE-Search 27.0.
  - Removing verification drops BrowseComp from 18.7 to 15.4. Verification-guided retries add 5.9 pp.
  - On SWE-bench Verified, Budget Tracker added +18.6 pp at a budget of 50.
- **[I] Mapping.** **The best single match for F2.** Our stop rule ("every field has some evidence") is the
  shallow-stop behaviour the paper describes.
  - The SUCCESS/CONTINUE/PIVOT verifier gives a principled stop.
  - The constraint check (entity, city, date window, "latest", record type) also targets F7 and F6.
  - The budget block keeps everyday questions cheap.

### Efficient Agents (Wang et al., OPPO, 2025)
URL: https://arxiv.org/abs/2508.02694
- **Mechanism.** A systematic GAIA study of agent components using cost-of-pass (expected $ per correct
  answer).
- **[P] Findings.**
  - Efficient Agents keeps 96.7% of OWL's performance while cutting cost from $0.398 to $0.228 (cost-of-pass
    improves 28.4%).
  - Best-of-N 1→4 gives marginal gains; cost-of-pass rises from 0.98 to 1.28.
  - Max steps 4→8 raises Level-1 accuracy from 58.5% to 69.8%; beyond that, cost rises with no gain.
  - More search sources: accuracy 53.3 → 59.4 and cost-of-pass 1.32 → 0.81.
  - Simple crawling beats complex browser operations on both accuracy and cost.
  - Query reformulations 3 → 10 improve both accuracy and cost-of-pass.
  - Claude 3.7 Sonnet is most accurate (61.8%) but its cost-of-pass is 3.6× GPT-4.1's.
- **[I] Mapping.**
  - Use cost-of-pass as our headline efficiency metric (accuracy alone hides v2's regression in $/correct).
  - Simple page fetching is the right primitive; Linkup's /fetch is fine.
  - Avoid Best-of-N everywhere; reserve it for hard questions only.

### AgentPrune: Cut the Crap (Zhang et al., ICLR 2025)
URL: https://arxiv.org/abs/2410.02506
- **Mechanism.** One-shot pruning of a spatial-temporal message-passing graph in multi-agent systems, which
  removes redundant or malicious inter-agent messages.
- **[P] Gains.** Comparable results to state-of-the-art topologies at $5.6 vs $43.7. Token use falls 28.1–72.8%
  when added to existing frameworks. +3.5–10.8% under adversarial agents.
- **[I] Mapping.** L (cost): our reader → reflect → writer hand-offs pass a lot of redundant evidence. Prune
  what reaches Opus to the per-field candidate table. That is a cost lever that could pay for extra fetches.

### Runaway is Ashamed, But Helpful: early exit for LLM agents (Lu et al., 2025)
URL: https://arxiv.org/abs/2505.17616
- **Mechanism.** Two kinds of exit:
  - *Intrinsic:* prompt instructions telling the agent when to exit.
  - *Extrinsic:* a verifier module decides when to stop.
  
  Two metrics measure the effect: redundant steps saved, and progress lost.
- **[P] Gains.** Large reductions in redundant steps with small drops in success in embodied environments. A
  stronger agent taking over after the exit improves results within the same budget.
- **[I] Mapping.** **Inverse caution.** Our problem is exiting too *early*, not too late. The useful part is the
  measurement pair: track "progress lost by stopping" (questions where one more round would have fixed the
  answer) as the stop-rule metric.

### AgentStop (Pham et al., CAIS 2026)
URL: https://arxiv.org/abs/2605.15206
- **Mechanism.** A gradient-boosted classifier on execution-trace features (log-probs, step counts, etc.)
  predicts which episodes will fail and stops them early.
- **[P] Gains.** 15–20% less wasted energy with under 5% utility drop on web QA and coding.
- **[I] Mapping.** The same predictor shape works for *continue* decisions. Train on our traces: features
  observed at the end of round 1, labelled with whether that round's answer was already correct. Use it to
  route budget (compare Adaptive-RAG).

---

## 8. List completeness and wide search

### WideSearch (Wong et al., ByteDance Seed, 2025)
URL: https://arxiv.org/abs/2508.07999
- **Mechanism.** A benchmark of 200 table-filling tasks of "wide" collection, with item-, row- and table-level
  scoring. It compares single-agent, multi-agent (a planner splits the query into parallel sub-agents) and
  commercial end-to-end systems.
- **[P] Findings.**
  - Table success rate is at most 5% for the best system; humans reach 20% alone and close to 100% with cross-
    validation.
  - **The multi-agent setup beats single-agent with the same model.**
    - Claude Sonnet 4: row F1 31.7 → 38.5 and item F1 57.9 → 62.2, with about 3× the search calls (8.2 → 27.6).
    - o3: SR 4.5 → 5.1.
  - Item F1 can approach 80 with 128 attempts, so *individual* facts are findable. Failures come from:
    - Incomplete query decomposition.
    - **Lack of reflection.** Agents give up after one failed search and "answer based on incomplete
      information or their internal knowledge".
    - Failure to use the evidence they found.
    - Hallucination.
- **[I] Mapping.** F5 is a textbook WideSearch failure.
  - Decompose the list into partitions (date windows, regions, sub-agencies, listing pages and pagination).
  - Search them in parallel.
  - Keep a reflection loop specifically for empty partitions.
  - The "failure in evidence utilization" category is our F4.

### DeepSearchQA (Gupta et al., Google DeepMind, 2026)
URL: https://arxiv.org/abs/2601.20975
- **Mechanism.** A benchmark of 900 prompts across 17 fields with exhaustive answer *sets* along causal chains.
  It tests collation, de-duplication and entity resolution, and **stopping criteria**.
- **[P] Findings.**
  - Gemini Deep Research is fully correct on 66.1% (fully incorrect 9.95%); GPT-5 Pro on 65.2%; o3 Deep
    Research on 44.2%.
  - Sampling n=1 → 8 raises fully correct from 67.2% to 85.7%.
  - The two opposite failure modes are:
    - **Under-retrieval:** premature stopping that misses the long tail.
    - **Hedging and over-retrieval:** listing low-confidence extras.
  - Entity-resolution failures inflate lists.
- **[I] Mapping.** F5: our lists sit at the under-retrieval end (1.7 vs 4.9). The fix must raise recall while
  keeping a per-item verification gate (CoVe-style) so precision is not lost, and it needs an explicit stopping
  rule: "a parallel wave produced no new verified items".

### FindAll API (Parallel; vendor blog, not peer-reviewed; seen in search results only, not read in full)
URL: https://parallel.ai/blog/introducing-findall-api
- **[P, from the search snippet]** An entity-discovery API over its own index, evaluated on 40 multi-criteria
  "find all" queries. Recall ranges from about 30% (Base) to about 61% (Pro).
- **[I]** Even dedicated systems reach only about 60% recall. Expect list gains to be partial and measure
  recall, not just "correct".

---

## 9. Cross-cutting takeaways [I]

1. **Stopping is the main lever (F2, F6, F7).**
   - BATS, DeepResearcher, WideSearch, DeepSearchQA and LLMCompiler all report premature stopping as a primary
     failure of prompted agents.
   - The fix that works is a *constraint-level* verifier with explicit continue/pivot decisions plus budget
     awareness. "More rounds" alone does not work: ReAct plateaus, and our v2 got more expensive.
2. **Read the record, not the snippet (F3, F7).**
   - Removing page navigation in WebThinker costs 2.8–7.1 points.
   - CRAG's "ambiguous → fetch/refine" action is a cheap, principled trigger.
   - Fetches are our cheapest action ($0.001–0.005, 0.5 s); Sonnet *reading* the page is the real cost.
     Condense with Haiku first (Search-o1).
3. **Bind answers to evidence (F4).**
   - Search-o1 (condense), Tongyi (evolving report), CoVe (factored checks) and RARR (agreement plus minimal
     edit) all separate "what the evidence says" from "what the writer writes".
4. **Lists need parallel partitioned enumeration plus per-item verification (F5).**
   - WideSearch's multi-agent gains and ParallelSearch's call savings point the same way.
5. **Latency headroom comes from DAG and streaming, not fewer steps (L).**
   - LLMCompiler (1.8–3.7×) and Speculative Actions (about 20%) can pay back the time that items 1–4 add.
6. **Routers are only as good as their labels.**
   - Adaptive-RAG's oracle gap (+12 F1) says train the router on our own logged outcomes.

---

## 10. Proposed experiments, ranked by expected value

### Common measurement protocol (applies to every experiment)
- **Sets.** The 150-question hard practice set (`bench/tasks_practice.csv`, 18 categories) plus 30 everyday
  questions. About $20 per run.
- **Step 0, before any experiment: an A/A run.** Run the current best configuration twice to measure noise,
  i.e. the per-question flip rate between identical runs. [I] With 150 questions at about 65%, one run's
  binomial standard error is about 3.9 pp. Paired comparison on the same questions is much tighter.
- **Statistics.**
  - Use a paired McNemar test on question-level correct/incorrect against the baseline from the same day.
  - Call a win only if the gain exceeds the A/A flip noise *and* the discordant pairs split at least 2:1.
  - Gains under about 4 pp need the full 491-question run to confirm.
- **Report for every run.**
  - Accuracy and fully-correct, overall and per category.
  - Everyday accuracy. This must stay at or above 29/30.
  - p50/p90 latency.
  - $ per question.
  - **Cost-of-pass** ($ per correct answer).
  - Made-up-fact count.
- **Mechanism metrics, so a win can be attributed.**
  - Stop-reason mix (F2).
  - Share of questions with at least one fetch of a tier-3 page (F3).
  - Share of losses where the gold value appears in any retrieved text (F4). Automate with normalized string
    or number match.
  - List item recall and precision (F5).
  - Share of answers whose source is an official domain (F1).
  - Share of "latest" questions answered with the newest record (F6).
- **Gating.** Every hard-path change is gated by route, so everyday questions take the old path. Check that the
  30 everyday questions do not regress in accuracy or latency.

---

### #1. Constraint-checked stopping with a budget tracker (BATS-style) — highest expected value
- **Change.**
  - Replace the stop rule "every field has some evidence" with a verifier call (Sonnet, or Haiku as an
    ablation) after each read.
  - **Constraints come from the question:** entity name, location, ID, date window, "latest", and record type
    (e.g., "Form D, not Form D/A").
  - **For each field, the verifier marks each constraint** satisfied, contradicted or unverifiable, and records
    the *source kind*: opened official record, official snippet, or third-party.
  - **Decision rules:**
    - SUCCESS: every field is satisfied from an official record, or from two independent sites when no
      official source exists.
    - CONTINUE: emit one targeted next action per unresolved field (fetch a URL, or run a domain-filtered or
      date-filtered search).
    - PIVOT: on a contradiction, rewrite the query from the remaining constraints.
  - **Budget block.** Append `<budget>searches used x/N, fetches y/M, time t/T</budget>` to every reflect
    prompt. Set N and M by route: everyday 3/2, hard 10/8.
  - **Budget forcing.** If the model wants to stop while fields are unverifiable and budget remains, inject
    "you still have budget; open the official record / check for a newer version".
- **Published basis.**
  - BATS: verification adds 3.3–5.9 pp on BrowseComp.
  - The Budget Tracker alone adds 1–2.5 pp, or matches accuracy at 10× less budget with 31% lower cost.
  - DeepResearcher: cross-validation is an emergent behaviour of strong agents.
- **Expected effect [I].**
  - Hard accuracy: +4 to +8 pp. Mainly F2, F7 and F6; it is aimed at the 69% "stopped early" and the 59
    "right site, wrong record" cases.
  - Hard latency: +2–5 s. Cost: +$0.01–0.03 per question.
  - Everyday: about neutral, because the budget is small there.
- **Measure.**
  - Stop-reason mix.
  - The "progress lost" rate (from the early-exit paper): rerun 20 losses with forced extra rounds to estimate
    the ceiling.
  - Accuracy on the subset of hard questions where the baseline stopped with no fetch.
- **Risk.**
  - v2's "official or two independent sources" rule likely over-searched and still lost. The difference here is
    the *constraint* check (right record, newest) plus targeted next actions rather than generic gap rounds.
    Run it alone, with no tiers and no cache changes.
  - The verifier can hallucinate "satisfied". Mitigation: the verifier may only cite quotes the code has
    already verified.

### #2. Answer-evidence binding: candidate table, constrained writer, post-write agreement check (Search-o1 + CoVe + RARR)
- **Change.**
  1. After reading, build a **per-field candidate table**. Each row holds value, verbatim quote, URL, tier,
     record date, and the constraints it satisfies (the latter from #1 if available).
  2. The writer (Opus) receives the table, not the raw evidence (Search-o1 condensation, Tongyi "report"). For
     each field it must **pick a candidate ID** or write "not found".
  3. A **code-level agreement check** follows (RARR): if the chosen candidate is not the top candidate by
     (constraint-satisfied, tier, newest date, agreement count), or the written text does not contain the
     chosen value, send that field alone back for a minimal edit with both candidates shown. This is CoVe
     factored: the draft prose is not shown.
- **Published basis.**
  - Search-o1 Reason-in-Documents: +4.7% vs agentic RAG without it.
  - CoVe factor+revise: FactScore 55.9 → 71.4.
  - RARR: attribution +9 pp at about 90% preservation.
- **Expected effect [I].**
  - Hard accuracy: +2 to +4 pp. F4 is 38 of 491 questions (7.7%); recovering half gives about 4 pp.
  - Opus reads fewer tokens: cost −$0.005 to −$0.015. Latency about 0 to −1 s.
- **Measure.**
  - The F4 rate (gold value in retrieved text but not in the answer). It should fall by at least 40%.
  - Made-up-fact count.
  - Honesty traps should not regress: "not found" must remain available.
- **Risk.**
  - If the right value never made it into the table (the reader missed it), this cannot help.
  - The tie-break rule can lock in a wrong "official" record. Gate on the constraint check from #1.

### #3. CRAG-style fetch gate: triage snippets into Correct / Ambiguous / Incorrect
- **Change.**
  - After the first search wave, Haiku labels each top source per field with one of three labels:
    - **Correct:** the snippet *is* the record and contains the exact, complete, dated value.
    - **Ambiguous:** the right site or entity, but a truncated, rounded or undated value, or possibly the
      wrong record.
    - **Incorrect:** off-topic or copycat.
  - Ambiguous → **fetch the page**, in parallel, about 0.5 s.
  - Incorrect → rewrite into a keyword query with the official-domain filter.
  - On fetched pages, Haiku extracts the relevant passages before Sonnet reads them (keeps cost flat).
  - Optional explorer step (WebThinker): if the fetched page is an official *search or listing* page, follow
    the one link matching the entity and constraints.
- **Published basis.**
  - CRAG: +4.4 to +7 on PopQA; removing refinement costs 5 pp; its evaluator beats ChatGPT judging by about
    20 pp.
  - WebThinker: removing link clicking costs 2.8 points on average and removing the explorer costs 7.1.
  - Efficient Agents: simple crawling is the most cost-effective.
- **Expected effect [I].**
  - Hard accuracy: +3 to +6 pp (F3, F7). It aims at the 70% of losses with no page opened.
  - Latency: +0.5–1.5 s. Cost: +$0.005–0.02, depending on how much Sonnet reads.
- **Measure.**
  - Fetch rate on hard questions (target: at least 80% open at least one tier-3 page).
  - Accuracy split by whether a fetch happened.
  - Per-category accuracy for Form D, NIH, USAspending, SAM, EU TED and the INSEE registry, where records hold
    exact numbers.
- **Risk.**
  - Official pages can be large, JavaScript-heavy or blocked, so fetches may return little. Log fetch
    failures per domain.
  - It overlaps with the record hop that "hurt some types". Gate it by category from the A/A data.

### #4. Wide-search list mode: partitioned parallel enumeration plus per-item verification (WideSearch, ParallelSearch, DeepSearchQA, CoVe)
- **Change.** For list tasks only:
  1. The planner emits **partitions**: date windows using Linkup date filters, sub-regions or sub-agencies,
     official listing pages and their page 2/3, and synonyms or local-language terms.
  2. Run one **parallel wave** of 6–10 searches.
  3. Haiku extracts candidates and code de-duplicates them (normalized name plus ID).
  4. A second parallel wave **verifies each candidate** against the question's constraints: snippet or fetch,
     CoVe-style independent check.
  5. **Stopping rule:** stop when a wave yields no new *verified* item, or the list budget is spent.
  6. Empty partitions get one reformulation (the WideSearch "lack of reflection" fix).
- **Published basis.**
  - WideSearch multi-agent vs single-agent: Claude row F1 31.7 → 38.5 and item F1 57.9 → 62.2, at about 3×
    the calls.
  - ParallelSearch: +12.7% on parallelizable questions with 30% fewer LLM calls.
  - CoVe on lists: precision 0.17 → 0.36.
  - DeepSearchQA: under-retrieval vs hedging.
- **Expected effect [I].**
  - exhaustive_lists (19/150): items returned rise from 1.7 to about 3–3.5 of 4.9, with precision at least
    0.8. Accuracy on that category +10 to +20 pp, which is about +1.5 to +2.5 pp overall.
  - Cost on list questions: +$0.03–0.06. Latency: +3–5 s (two parallel waves).
- **Measure.**
  - Item recall and precision on the 19 list questions (primary).
  - Fully-correct rate.
  - Items per wave, to tune the stopping rule.
- **Risk.**
  - Hedging: extra unverified items lower precision. Keep the verification gate.
  - The current list loop already exists; make sure this replaces it rather than stacking on it.

### #5. Record-vocabulary query expansion: a pseudo record (HyDE and Query2doc for a keyword engine)
- **Change.**
  - For hard categories, Haiku writes a *template* of the official record. Example for Form D: "Form D Notice of
    Exempt Offering · Issuer: <entity> · Total Offering Amount · Industry Group · Date of First Sale".
  - Build 2–3 queries from the entity plus the record's **field labels, document-type names and ID formats**,
    with a domain filter.
  - Never include guessed values. CoVe and our own spec experiment show that guessed values bias results.
- **Published basis.**
  - Query2doc: BM25 +3–15%.
  - HyDE: zero-shot retrieval on par with fine-tuned retrievers.
  - Efficient Agents: more reformulations improve both accuracy and cost-of-pass.
- **Expected effect [I].**
  - Hard accuracy: +1 to +3 pp (F8, F7). It targets the 26% "official database never appeared" and moves record
    pages up the rankings.
  - Cost: +$0.01–0.015 for 2–3 extra searches. Latency: about 0 if run in the kickoff wave.
- **Measure.**
  - Share of hard questions where a tier-3 record URL appears in any result (recall@search).
  - Accuracy on the F8 subset from `results_v3/losses.csv`.
- **Risk.**
  - Field labels can be language-specific (EU TED, INSEE), so the template must be in the database's language.
  - Searches cost a few cents more per question.

### #6. DAG execution with streaming reads and one replan (LLMCompiler, ReWOO, Plan-and-Act)
- **Change.**
  - The planner emits a DAG with placeholders, e.g. "S1 search entity on sec.gov → F1 fetch first EDGAR record
    URL from S1 → R1 read F1".
  - Code dispatches each node as soon as its inputs are ready, and the reader processes each source **as it
    lands**, not batch by batch.
  - After the first read, **replan once** with the evidence (Plan-and-Act).
  - This is mainly a latency change that pays for #1, #3 and #4.
- **Published basis.**
  - LLMCompiler: 1.8× (HotpotQA) to 3.7× speedups, up to 6.7× cheaper.
  - ReWOO: 5× fewer tokens.
  - Plan-and-Act: dynamic replanning +10.3 pp.
- **Expected effect [I].**
  - Latency: −20 to −35% on hard questions (16 s → 11–13 s). Cost: about flat.
  - Accuracy: neutral to +2 pp from the replan.
- **Measure.**
  - p50/p90 latency.
  - Critical-path breakdown from the traces (time in LLM vs tools vs waiting).
  - Accuracy must not drop by more than the A/A noise.
- **Risk.**
  - Engineering effort.
  - Static plans can't adapt (ReWOO), so keep the replan.
  - Streaming reads multiply reader calls; batch the small sources.

### #7. Evidence pruning and writer cost cut (AgentPrune, Tongyi context management)
- **Change.**
  - Send Opus only the candidate table from #2 plus at most 2 supporting quotes per field.
  - As an ablation, let Sonnet write easy-route answers.
  - Compress reflect-step context into an evolving per-field state (Tongyi's Markovian workspace) instead of
    the full history.
- **Published basis.**
  - AgentPrune: 28–73% fewer tokens at parity.
  - Tongyi: context management is central to its long-horizon performance.
  - Efficient Agents: model choice dominates cost-of-pass (3.6× between backbones).
- **Expected effect [I].**
  - Cost: −20 to −30% per question (−$0.02 to −$0.035). Latency: −0.5 to −1.5 s.
  - Accuracy: neutral (±1 pp).
- **Measure.**
  - Cost-of-pass.
  - Tokens into the writer.
  - F4 rate, which must not rise.
- **Risk.**
  - Pruning can drop the one quote that disambiguates. Keep the source URL so the writer can ask for more.

### #8. Router trained on outcomes (Adaptive-RAG, AgentStop)
- **Change.**
  - Label every practice and benchmark question from existing traces: "already correct after round 1 / needed
    the full loop / still wrong".
  - Fit a small classifier (logistic regression or few-shot Haiku) on features: category, whether the question
    contains an ID, "latest/current", "all/list", date-window words, language, and the round-1 signals (number
    of tier-3 sources, fetch happened, conflicts between candidates).
  - Use it to set the budget tier from #1 (0 / small / large) instead of the planner's lookup/research guess.
- **Published basis.** Adaptive-RAG: a learned router gives multi-step accuracy at 44% of the time, and the
  oracle router adds a further +12 F1. AgentStop: trace-feature predictors work.
- **Expected effect [I].**
  - Cost: −10 to −20% overall, because everyday and easy-hard questions stop sooner. Latency drops on easy
    questions.
  - Accuracy: +0 to +2 pp, because budget is reallocated to the questions that need it.
- **Measure.**
  - Use held-out folds: train on the 491-question benchmark traces excluding the practice set, then test on the
    practice set.
  - Report router precision and recall for "needed full loop".
  - Report cost-of-pass.
- **Risk.**
  - Overfitting to benchmark categories, so real traffic looks different.
  - Labels depend on the agent version, so retrain after #1 to #3.

### #9. Lossless speculative actions (Speculative Actions, DSP)
- **Change.**
  - While Sonnet reads, Haiku predicts the top-k next actions (next gap queries and record URLs).
  - Run those searches and fetches, but **use them only if the real reflect step chooses the same action**
    (normalize queries; for URLs, an exact match). Otherwise discard them.
  - Choose k per category from logged match rates (DSP).
  - This differs from the failed guess-then-check: it never speculates *values*, so it cannot change answers.
- **Published basis.** Up to 55% next-call prediction and about 20% lossless latency reduction. DSP: adaptive k
  cuts cost by about 30% vs fixed k.
- **Expected effect [I].**
  - Latency: −10 to −20% on hard questions with two or more rounds. Cost: +$0.005–0.02 for wasted
    searches/fetches.
  - Accuracy: 0 (lossless by design).
- **Measure.**
  - Speculation hit rate per category.
  - Latency saved per hit.
  - $ wasted per question.
  - Assert identical answers on a 30-question replay with the cache frozen.
- **Risk.**
  - Low accuracy risk, but the gain is small if #6 already removes most serial waits. Do it after #6.

### #10. Heavy-lite: two parallel trajectories plus a synthesizer, hard route only (Tongyi Heavy Mode, DeepSearchQA sampling)
- **Change.**
  - For questions the router marks hard (or where #1's verifier ends in PIVOT with budget exhausted), run 2
    independent compact trajectories with different query seeds and source orders, in parallel.
  - Each returns a per-field candidate table.
  - A synthesizer picks per field by (constraints satisfied, tier, newest, agreement across trajectories).
- **Published basis.**
  - Tongyi Heavy Mode: HLE 32.9 → 38.3 and BrowseComp-ZH 46.7 → 58.1.
  - DeepSearchQA: n=1 → 8 raises fully correct from 67.2% to 85.7%.
  - Counterpoint: Efficient Agents found Best-of-N costly for marginal gains.
- **Expected effect [I].**
  - Hard accuracy: +2 to +5 pp on the routed subset. Cost: about ×1.8 on that subset. Latency: +0–2 s
    (parallel).
- **Measure.**
  - Accuracy and cost-of-pass on the routed subset only.
  - Agreement rate between trajectories, which also works as a confidence signal.
- **Risk.**
  - Pushes us above Exa's $0.10 per question.
  - Copycat errors are correlated across trajectories (both find the same aggregator), so agreement ≠
    correctness.
  - Run only after #1 to #3.

---

### Ranking summary [I]

| Rank | Experiment | Main targets | Expected Δ hard accuracy | Δ latency | Δ cost per question | Risk |
|---|---|---|---|---|---|---|
| 1 | Constraint-checked stopping + budget tracker | F2, F7, F6 | +4 to +8 pp | +2–5 s (hard) | +$0.01–0.03 | Medium (v2 history) |
| 2 | Answer-evidence binding (table + constrained writer + RARR check) | F4 | +2 to +4 pp | 0 to −1 s | −$0.005 to −$0.015 | Low |
| 3 | CRAG fetch gate (+ explorer hop) | F3, F7, F1 | +3 to +6 pp | +0.5–1.5 s | +$0.005–0.02 | Medium |
| 4 | Wide-search list mode | F5 | +1.5 to +2.5 pp overall (+10 to +20 on lists) | +3–5 s (lists) | +$0.03–0.06 (lists) | Medium |
| 5 | Record-vocabulary query expansion | F8, F7 | +1 to +3 pp | ~0 | +$0.01–0.015 | Low |
| 6 | DAG + streaming reads + one replan | L (pays for 1–4) | 0 to +2 pp | −20 to −35% | ~0 | Medium (engineering) |
| 7 | Evidence pruning / writer cost cut | L (cost) | ±1 pp | −0.5 to −1.5 s | −20 to −30% | Low |
| 8 | Outcome-trained router | L, budget allocation | 0 to +2 pp | −(easy) | −10 to −20% | Medium (overfit) |
| 9 | Lossless speculative actions | L | 0 | −10 to −20% | +$0.005–0.02 | Low |
| 10 | Heavy-lite (2 trajectories) | residual hard | +2 to +5 pp (subset) | +0–2 s | ×1.8 (subset) | Medium (cost) |

**Suggested order and budget.**
- Runs 1–2: A/A baseline.
- Runs 3–5: #2, #3 and #1, one at a time.
- Run 6: the best two of those combined.
- Run 7: #4 (lists; can run on the 19 list questions plus 30 everyday questions for about $6).
- Run 8: #5.
- Runs 9–10: #6 or #7 to recover latency and cost.
- Confirm the final combination on the full 491 set.

That is about 10 practice runs (~$200) plus one full run.
