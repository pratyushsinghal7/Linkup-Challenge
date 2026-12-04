# Competitor research: how research and deep-research agents work, as published (2026-11-30)

Purpose: find ideas for an open-source research agent that uses only Linkup `/search` and `/fetch`, exposes Exa Agent's interface, and will be benchmarked against Exa Agent.

## How to read this

- **[FACT]**: published or documented at the URL given (docs, engineering blog, paper, README, source code).
- **[MARKETING]**: a vendor claim that can't be checked independently. This includes self-run benchmarks with an undisclosed method.
- **[INFERENCE]**: my own reasoning.
- All benchmark numbers are self-reported by the vendor unless marked otherwise. Every vendor benchmark has a conflict of interest.

**Method and caveats**
- Pages were read with WebSearch/WebFetch on 2026-11-30. WebFetch returns a model's summary of a page, so short quotes may be lightly paraphrased. Recheck anything load-bearing in a browser before citing it publicly.
- I re-fetched and confirmed these:
  - Exa pricing and the WideSearch chart
  - Parallel's benchmark tables
  - Perplexity's effort presets
  - Linkup's depth semantics
  - the Exa ATLAS post
- Model names like `gpt-6-luna`, `gpt-5.6-sol` and `claude-opus-5-5` are copied as the vendors' docs print them.

---

## 0. TL;DR

1. **Exa publishes almost nothing about Exa Agent's internals.** The API contract is fully documented: effort tiers, `output.grounding[]` with per-field citations and confidence, `stopReason`, `usage` and `costDollars`. The architecture is described only in marketing terms ("subagents", "model fusion", "highlights"). The only Exa agent architecture ever published is for the now-retired Research API: planner → parallel tasks → observer, snippets first. It appears in a LangChain case study.
2. **Every vendor that does publish its effort tiers implements them as a bundle of hard caps,** not a different pipeline:
   - Perplexity: model + max steps + reasoning effort + tools, as versioned presets.
   - Jina: token budget + max bad attempts.
   - Valyu: credits + max steps + wall-clock.
   - Parallel: one harness with a dollar budget and injected budget warnings.
   - Gemini: standard ≈ 80 searches / 250k input tokens vs Max ≈ 160 searches / 900k.
3. **Per-field sourcing is rare.** Only Exa Agent (`grounding`), Parallel (`basis`, with excerpts, reasoning and calibrated confidence), Nimble (trust report) and Sixtyfour (`field_confidence`) return a citation per field. Linkup's `/search` structured output returns only a flat source list. This is the main gap the Linkup agent has to close itself.
4. **Context discipline is the most-repeated architecture lesson.** Each vendor does it differently:
   - Tavily: keep only distilled "reflections" in context; claims about 66% fewer tokens than LangChain ODR.
   - Parallel: code-execution harness where raw data stays in interpreter variables.
   - Anthropic: subagents return 1–2k-token condensed findings.
   - Tongyi IterResearch: rebuild the workspace every round.
   - Perplexity: query-focused fetch extraction gave +4.5 points while halving input tokens.
5. **Exa's own eval stack is the playing field you'll be judged on.**
   - The Exa Agent page benchmarks on WideSearch Row-F1 against $/query.
   - Exa published ATLAS (547 list-and-enrich tasks, 9% memorized, mostly deterministic grading).
   - Exa open-sourced a provider-swappable harness, "Scout". Linkup is not supported in it.
   - Exa itself shows that swapping the search backend under a fixed harness moves scores by about 16%.
6. **Price anchors for the effort tiers:**
   - Exa Agent: low $0.025, medium $0.10, high $0.50.
   - Nimble: low $0.025, medium $0.10, high $0.50 (identical to Exa).
   - Perplexity Agent API, measured: low ≈ $0.006, medium ≈ $0.016–0.031, high ≈ $0.07–0.14.
   - Linkup raw calls: `/search` standard $0.005, deep $0.05; `/fetch` $0.001–0.01.
   - A Linkup-based agent can therefore be cost-competitive at every tier if LLM tokens are controlled.

---

## 1. Exa

### 1.1 Exa Agent (current flagship, launched 2026-06-16)

**API contract**
- [FACT] Endpoints: `POST /agent/runs`, `GET /agent/runs/{id}`, `GET /agent/runs/{id}/events` (SSE), plus list, cancel, stop and delete. There is also an OpenAI Responses-compatible model, `exa-agent`. https://exa.ai/docs/agent/quickstart , https://exa.ai/docs/reference/agent-api/create-a-run.md
- [FACT] Request (`query` is the only required field):

  | Field | Notes |
  |---|---|
  | `query` | required |
  | `systemPrompt` | |
  | `effort` | `minimal\|low\|medium\|high\|xhigh\|auto`(default)`\|ultra` |
  | `input.data` | array of arbitrary JSON rows, e.g. `{"company":"Ramp","domain":"ramp.com"}` |
  | `input.exclusion` | rows to skip |
  | `outputSchema` | JSON Schema draft-07 / 2019-09 / 2020-12 |
  | `previousRunId`, `metadata`, `dataSources`, `userIdentifier` | |
  | `budget.maxCostDollars` | $1–$100 |
  | `budget.maxDurationSeconds` | 300–10,800 s, ultra only |

  Source: https://exa.ai/docs/reference/agent-api/create-a-run.md , https://exa.ai/docs/agent/examples.md
- [FACT] Response (`AgentRun`):
  - `status`, `stopReason`, `output.text`, `output.structured`
  - **`output.grounding[] = {field, citations:[{url,title?}], confidence: low|medium|high|null}`**, kept outside the user's schema
  - `usage {agentComputeUnits, searches, emails, phoneNumbers, dataSources}`
  - `costDollars {total, agentCompute, search, …}`
  - Source: https://exa.ai/docs/reference/agent-api/create-a-run.md. The field-path convention (e.g. `companies[0].amount`) is documented for Deep Search at https://exa.ai/docs/search/deep-search.md
- [FACT] `stopReason` values: `schema_satisfied | budget_reached | time_limit_reached | iteration_limit_reached | token_limit_reached | stopped | error | cancelled`.
  - "As a run nears a limit, the agent stops starting new work and returns what it has found."
  - Every stop reason except error and cancelled returns partial findings.
  - https://exa.ai/docs/agent/agent-ultra.md
- [FACT] The schema checks shape, not truth. The agent "may return `null` for a field the evidence doesn't support, even if the schema marks it required", and "`schema_satisfied` doesn't guarantee strict validation". The docs also advise:
  - Don't put citation or confidence fields in your own schema; Exa adds them.
  - Use a `cannot_verify` value that is distinct from `absent`.
  - https://exa.ai/docs/agent/best-practices.md
- [FACT] SSE events: `agent_run.created/started/completed/failed/cancelled` and `agent_run.source.added`. Events for one step share a `callId`, and `Last-Event-ID` replays the stream. No full step-by-step trace schema is published. https://exa.ai/docs/agent/quickstart

**Effort and pricing**
- [FACT, verified] Fixed price per request:

  | Effort | Price |
  |---|---|
  | minimal | $0.012 |
  | low | $0.025 |
  | medium | $0.10 |
  | high | $0.50 |
  | xhigh | $1.00 |

  Metered modes: `auto` (default $5 cap) and `ultra` (default $20 cap), at $0.10/ACU + $0.005/search (+ $0.02/email, $0.07/phone). https://exa.ai/docs/admin/pricing.md
- [FACT] On fixed efforts, `maxCostDollars` only caps spend on contact enrichment. https://exa.ai/docs/agent/quickstart
- [FACT] How the tiers differ (from the product page):
  - low: "simple lookups, narrow factual tasks"
  - medium: "default starting point"
  - high: "harder research, more citations, stricter completeness"
  - xhigh: "completeness matters more than cost or latency"
  - **What changes internally (models, searches, iterations) is not published.** https://exa.ai/products/agent
- [FACT] Latency: "seconds to minutes". Ultra is typically about 30 minutes and can run up to 3 hours. No per-tier latency is given. https://exa.ai/docs/agent/best-practices.md , https://exa.ai/docs/agent/agent-ultra.md

**Architecture (marketing only)**
- [MARKETING] For large datasets it "divides the task into many subtasks and assigns subagents to research various domains at once". It uses "a fusion of frontier and cost-effective models" and the Exa highlights model, which gives "up to 94% reductions in token usage". https://exa.ai/blog/exa-agent , https://exa.ai/blog/exa-agent-ultra
- [FACT] No planner, verifier, stopping or context-management design is published for Exa Agent.

**Benchmarks**
- [MARKETING, verified chart values] WideSearch Row-F1 against $/query:

  | System | Row-F1 | $/query |
  |---|---|---|
  | Exa low | 36.2 | $0.025 |
  | Exa medium | 43 | $0.10 |
  | Exa high | 52 | $0.50 |
  | Perplexity Pro | 26.5 | $0.10 |
  | Perplexity Advanced | 49.5 | $0.90 |
  | Parallel Ultra | 39.4 | $0.30 |
  | Opus 4.8 | 52.4 | $2.16 |
  | GPT 5.5 | 51.8 | $1.90 |

  The page does not say how answers were graded or which judge was used. https://exa.ai/products/agent
- [FACT] Method stated in the blog: 100 English WideSearch tasks with 3–14 columns. "A row is counted as successful only if the matched entity and all required enrichment columns are valid." Exa rejected cell-level F1 as "too permissive". https://exa.ai/blog/exa-agent
- [MARKETING] Exa Agent Ultra results are given only as relative deltas: WANDR +12.6% over Opus 5.5, DeepSearchQA +4.7% over Perplexity, WideSearch +5.2%. The judge is "gpt-6-luna" with the "same vendored evaluation logic as the upstream repository". https://exa.ai/blog/exa-agent-ultra
- [FACT, third-party adversarial] On Parallel's 100-question subsets, "Exa Agent Max" scored BrowseComp 78% at $1,043.5 per 1k tasks and DeepSearchQA 65% at $1,506.5 per 1k. The judge is not named. https://parallel.ai/benchmarks

### 1.2 Exa Deep Search (`/search` with `type: deep*`)
- [FACT] Four steps:
  1. Plan: query expansion, with up to 10 `additionalQueries`.
  2. Search and inspect.
  3. Refine "if evidence is incomplete or contradictory".
  4. Select and synthesize.
- [FACT] With `outputSchema` it returns `output.content` + `output.grounding`. Limits: at most 10 properties and 2 levels of nesting.
- Source for both: https://exa.ai/docs/search/deep-search.md
- [FACT, verified] Price and latency:

  | Mode | Price per 1k | Latency |
  |---|---|---|
  | `deep-lite` | $12 | about 4 s |
  | `deep` | $12 | 4–15 s |
  | `deep-reasoning` | $15 | 12–40 s |

  https://exa.ai/docs/admin/pricing.md . The launch post gives slightly different ranges. https://exa.ai/blog/exa-deep
- [MARKETING] "Multiple search agents in parallel". Results on HLE-Search, DeepSearchQA and FRAMES are shown only in charts, with no judge named. https://exa.ai/blog/exa-deep

### 1.3 Exa Research API (retired)
- [FACT] `/research/*` now returns HTTP 410 (announced 2026-04-01). Users are told to migrate to Deep Search or Agent. https://exa.ai/docs/reference/deprecations.md
- [FACT, via LangChain case study] Architecture. **This is the only Exa agent architecture ever published.**
  - A **planner** "dynamically generates multiple parallel tasks", and their number scales with complexity.
  - Tasks have a required JSON output.
  - An **observer** "maintains full context across all planning, reasoning, outputs, and citations".
  - Tasks receive "only the final cleaned outputs from other tasks, not intermediate reasoning states".
  - The agent works from snippets first and "only requests full content when snippet-level reasoning proves insufficient".
  - Latency was 15 s to 3 min.
  - https://www.langchain.com/blog/exa
- [MARKETING] "94.9% on SimpleQA … cheaper models for easier tasks, smarter models for harder tasks." https://x.com/ExaAILabs/status/1930691085476745605

### 1.4 Websets
- [FACT] Item schema:
  - `evaluations[] = {criterion, reasoning, satisfied: yes|no|unclear, references[{title,snippet,url}]}`
  - `enrichments[] = {format, result[], reasoning, references[]}`
  - https://exa.ai/docs/websets/api/websets/items/get-an-item.md
- [FACT] "Only matching results become items". `count` is "a target, not a guarantee". https://exa.ai/docs/websets/quickstart.md
- [MARKETING] The 2025 eval: 200 o1-generated queries. GPT-4o broke each query into criteria and judged the results, and a result counted only if every criterion passed. Average correct results per query: Google 16, Websets low 66, Websets high 320. The comparison is not budget-matched. https://exa.ai/blog/websets-evals
- [MARKETING] Websets V2 (2026-11-17): "4x faster, 2x cheaper". https://exa.ai/blog/websets-v2

### 1.5 Exa's evaluation infrastructure (important for your benchmark)
- [FACT, verified] **ATLAS** (2026-10-08). https://exa.ai/blog/atlas-benchmark
  - **Tasks:** 547, each "find every entity meeting conditions, then enrich each with 2–10 multi-hop attributes".
  - **Metrics:** Row F1 is the headline (a row counts only if all its cells are correct), plus Discovery F1 and Item F1.
  - **Grading:**
    - Entity alignment by name and aliases, with an LLM fallback (GPT-6 Luna).
    - Cells graded deterministically. The LLM judge decides only 4.5% of cells.
    - A correct blank earns credit. 7.1% of cells are ungraded.
    - Re-grading agreement is 98.6%. Cost is about $0.0004 per answer.
  - **Results:** the best system reached 0.66 Row F1 at $8.92 and 18 min per task. "No run under $1/task exceeded 0.5 Row F1."
  - **Closed-book memorization:** BrowseComp 48%, WideSearch 59%, DeepSearchQA 61%, ATLAS 9%.
  - **Search-dependence test:** hiding the top 7 of 10 results halves the ATLAS score, while other benchmarks keep 81–89%.
  - **Backend swap:** under a fixed harness, swapping the search backend changed scores by about 16%.
  - **Availability:** dataset and grader "in the coming weeks", not yet public.
- [FACT] **Open harness** https://github.com/exa-labs/benchmarks
  - The "Scout" agent loop swaps the provider (Exa, Perplexity, Parallel, Brave, Tavily) while keeping model, prompts and budgets fixed.
  - Default judge is `gpt-6-luna`. Results come with 95% bootstrap CIs, and failures score 0.
  - **No Linkup adapter.**
- [MARKETING] Exa 3.0: Dynamic Highlights use "95% fewer tokens than full page text". https://exa.ai/blog/exa-3

---

## 2. Linkup (your own platform)

**`/search`**
- [FACT, verified] Depths:

  | Depth | Latency | What it does |
  |---|---|---|
  | `flash` (alpha) | <200 ms | "no query reinterpretation, no LLM" |
  | `fast` | about 1 s | "one-shot retrieval … no agentic planning" |
  | `standard` | 1–3 s | "single-iteration agentic search … can run parallel sub-searches"; can scrape one URL given in the query |
  | `deep` | 5–30 s | "multi-iteration agentic search-and-scrape chaining with evaluation" |

  https://docs.linkup.so/pages/documentation/endpoints/search/overview.md
- [FACT] Snippets are made per query: Linkup's models "read the full page at query time and keep only the parts relevant to your query". Same URL.
- [FACT] Parameters:
  - `outputType`: `searchResults | sourcedAnswer | structured`
  - `structuredOutputSchema`: passed as a string, root must be an object
  - `includeSources` (structured only), `includeInlineCitations`, `maxResults`
  - `includeDomains` / `excludeDomains` (up to 100), `fromDate` / `toDate`
  - Structured + sources returns `{data, sources}`. **There are no per-field citations.**
  - https://docs.linkup.so/pages/documentation/endpoints/search/reference.md
- [FACT] Price per call:
  - flash, fast and standard: $0.005 for searchResults, $0.006 for answer or structured.
  - deep: $0.05 for searchResults, $0.055 for answer or structured.
  - The default `maxResults` changes from 20 to 10 on 2026-12-01.
  - https://docs.linkup.so/pages/documentation/platform/pricing.md
- [FACT] Deep search is described as "a short agent loop inside a single API call … returns when it has the answer or runs out of budget". https://linkup.so/blog/what-is-deep-research-deep-search-vs-deep-research
- [FACT] Guidance for agents:
  - "Queries should describe what the search must find, not what the model should conclude."
  - Parallel `standard` calls are an efficient way to combine search and scrape.
  - Date filters drop results that have no known date.
  - https://docs.linkup.so/pages/documentation/endpoints/search/for-agents.md

**`/fetch`**
- [FACT] Parameters: `url`, `mode` (`standard|pro`), `renderJs`, `includeRawHtml`, `extractImages`, `schema` (object root), and `instructions` (max 4,000 chars, needs `schema`).
- [FACT] Returns `markdown`, plus `data` when a schema is given. Fields with no grounded value are omitted even if required.
- [FACT] Price: $0.001 (standard, no JS); $0.005 (JS or pro); $0.01 (pro + JS); +$0.001 with a schema.
- [FACT] HTML and PDF only, no link following, no auth. `renderJs: true` is recommended for agents.
- Source for all four: https://docs.linkup.so/pages/documentation/endpoints/fetch/overview.md

**`/research` (Linkup's own deep-research agent; a natural third baseline)**
- [FACT] Parameters: `mode` (`answer|investigate|research|auto`), `reasoningDepth`, `outputType` (`sourcedAnswer|structured`). It is async: POST, then poll `GET /v1/research/:id`.
- [FACT] Reasoning depths:

  | Depth | Latency | Price |
  |---|---|---|
  | S | 2–5 min | $0.25 |
  | M | 3–7 min | $0.50 |
  | L (default) | 5–10 min | $1.50 |
  | XL | 10–20 min | $2.50 |

  Higher depths "perform more iterations and cross-checking".
- [FACT] The response has no usage, token or cost fields, and structured output has no per-field sources.
- Sources: https://docs.linkup.so/pages/documentation/endpoints/research/overview.md , https://docs.linkup.so/pages/documentation/platform/pricing.md
- [MARKETING] It decomposes the question into sub-questions and runs parallel threads, spending "minutes … on planning, breadth, and verification". No mechanics are published. https://linkup.so/blog/what-is-deep-research-deep-search-vs-deep-research

**Linkup benchmarks**
- [MARKETING] Results claimed at https://www.linkup.so/benchmarks. The judge is not named for SimpleQA or SealQA.

  | Benchmark | Linkup | Comparison |
  |---|---|---|
  | SimpleQA F1 | Fast 94% | Exa Fast 63%, Tavily Fast 79% |
  | SealQA-0 | Research 61% | Exa Research Pro 45%, Parallel Ultra8x 56% |
  | FinSearchComp T2 | 82.4% | Exa research_pro 42.0% |
  | GTM freshness | 74% | Exa 14% |

- [FACT] The earlier SimpleQA post reports deep 90.10% and standard 85%. Competitor numbers are taken from vendors' own publications, except Tavily, which Linkup ran itself. https://www.linkup.so/blog/linkup-establishes-sota-performance-on-simpleqa ; harness at https://github.com/LinkupPlatform/eval-simpleQA (Linkup and Tavily only; grader model not stated in the README).
- [FACT] "Evaluating AI search systems on complex queries":
  - 600 queries: 150 from real traffic and 450 synthetic.
  - Lowest-cost tiers only.
  - Blinded GPT-4o-mini judge, with atomic-claim faithfulness.
  - Linkup says it "measures cost-equivalent performance, not maximum capability".
  - https://linkup.so/blog/evaluating-ai-search-systems-on-complex-queries
- [FACT, independent] Artificial Analysis Search Index:
  - Method: a fixed "Stirrup" harness with a 25-turn budget. Every provider's `web_fetch` goes through a common extractor. Not calling `finish` scores 0.
  - Linkup standard: 68, $0.081/task, 36.7 s.
  - Linkup flash: 47.
  - Provider median: 74. Exa auto with highlights: about 80.
  - https://artificialanalysis.ai/agents/search-api/linkup , https://artificialanalysis.ai/methodology/search-api
- [INFERENCE] Neither vendor's SimpleQA claim carries over to the other's products. Linkup's "Exa 63%" is Exa's fast search, while Exa's 90–95% is its research product. SimpleQA is also close to saturated. As the search-API layer, Linkup scores mid-pack on the independent AA index. That makes **the harness, not the index, the place where your agent has to win.**

---

## 3. Parallel (parallel.ai)

**Products and tiers**
- [FACT] Task API processors:

  | Processor | $ per 1k | p50 / p90 latency | Max fields |
  |---|---|---|---|
  | lite | $5 | 45 s / 1.5 min | ~2 |
  | base | $10 | 50 s / 2 min | ~5 |
  | core | $25 | 1.5 / 3 min | ~10 |
  | core2x | $50 | | |
  | pro | $100 | 3.5 / 7.5 min | ~20 |
  | ultra | $300 | 4 / 10 min | ~20 |
  | ultra2x | $600 | | |
  | ultra4x | $1,200 | | |
  | ultra8x | $2,400 | | ~25 |

  "Simple fields like dates or booleans use less capacity than complex fields requiring extensive research." https://docs.parallel.ai/getting-started/pricing , https://docs.parallel.ai/task-api/guides/choose-a-processor
- [INFERENCE] Parallel sizes tiers by **number of output fields**, not only depth. That is a good rule for budgeting schema and enrichment runs.

**Architecture (the most detailed vendor write-up)** https://parallel.ai/blog/deep-research
- [FACT] "The model writes Python that calls search and extract as functions." "Only the final output of each code block re-enters the model's context." Raw data stays in variables inside a sandboxed Rust-based Python runtime.
- [FACT] **Budget-aware execution:** cost is tracked across all LLM calls. Budget warnings are injected as the limit nears, and the agent then writes its answer from what it has. Higher processors get larger budgets, "letting the agent pursue more research paths". Older turns are compacted, and prompt caching is used.
- [FACT] The same architecture was run "at a budget level far beyond our Ultra processor with no changes to the underlying architecture". https://parallel.ai/blog/deep-research-browsecomp
- [INFERENCE] Effort here is one agent loop plus a dollar budget.

**Basis: per-field sourcing and confidence**
- [FACT] `output.basis[] = {field, citations[{url,title,excerpts[]}], reasoning, confidence}`. Each array element gets its own entry (e.g. `key_executives.0`). https://docs.parallel.ai/task-api/guides/access-research-basis
- [FACT] Confidence levels:
  - High: "strong evidence from multiple authoritative sources that agree"
  - Medium: adequate evidence with some inconsistency
  - Low: limited, conflicting or less reliable evidence
  - Same URL as above.
- [FACT] Calibration study:
  - Error rates on high-confidence answers were 2.76% / 9.19% / 14.1% (easy / medium / hard), against overall rates of 9.28% / 17.6% / 30%.
  - Suggested use: send only low-confidence answers to human review.
  - Caveat: about 64.5% of "low" answers in one tier were actually correct.
  - https://www.parallel.ai/blog/introducing-basis-with-calibrated-confidences

**Schemas, batches and discovery**
- [FACT] Output schema modes:
  - `auto`: the processor designs the schema.
  - `text`: a markdown report with inline citations.
  - A custom JSON Schema.
  - Runs can take up to 45 minutes.
  - https://docs.parallel.ai/task-api/task-deep-research
- [FACT] **Task Groups** for enrichment: shared input and output schemas, up to 1,000 runs per POST, a processor per run, and SSE progress. "A completed run without output counts as unsuccessful." https://docs.parallel.ai/task-api/group-api
- [FACT] **FindAll** works in three steps: generate candidates from the index → evaluate each match against all conditions ("only candidates which satisfy all conditions reach matched status") → enrich through the Task API.
  - Recall on 40 internal queries: Pro 61.3%, OpenAI DR 19.5%, Exa 19.2%.
  - No precision figure; grading method not given.
  - https://parallel.ai/blog/introducing-findall-api
- [FACT] The Search API takes both an `objective` and 1–3 short `search_queries`, which "do different jobs". https://docs.parallel.ai/search/search-quickstart

**Benchmarks**
- [FACT, verified] Fixed 100-question subsets, tested 2026-08-26. CPM = measured end-to-end spend per 1k questions. **The judge is not named.** https://parallel.ai/benchmarks

  | System | BrowseComp | DeepSearchQA |
  |---|---|---|
  | Lite ($5 CPM) | 88% | 76% |
  | Core ($25) | 91% | |
  | Pro ($100) | | 83% |
  | Ultra4x ($1,200) | 94% | 86% |
  | Perplexity high | 86% @ $441.5 | 68% @ $371.9 |
  | Exa Agent Max | 78% @ $1,043.5 | 65% @ $1,506.5 |
  | GPT-5.6 Sol | 85% | 85% |

  The setup text mentions configurations that are missing from the tables (Ultra8x, Perplexity xhigh).
- [INFERENCE] The flat curve (Lite at $5 CPM scoring 88% on BrowseComp) suggests either saturation or contamination of BrowseComp. Parallel itself moved toward DeepSearchQA because "some models may have memorized portions of BrowseComp". https://parallel.ai/blog/deep-research
- [FACT] **Search API eval method (worth copying):**
  - Every provider's search tool goes into the same agent, run at two model tiers.
  - Cost = LLM tokens + tool fees. Graded by an LLM judge.
  - Parallel admits the bias and lists what it doesn't publish (judge prompt, turn budget, question IDs, variance).
  - https://parallel.ai/articles/how-we-evaluate-web-search-apis
- [FACT] Earlier results:
  - DeepResearch Bench RACE win rate against the reference: Ultra 82% → Ultra8x 96%. https://parallel.ai/blog/deep-research-benchmarks
  - SealQA-0: Ultra8x 56.8%. https://parallel.ai/blog/benchmarks-task-api-sealqa

---

## 4. Perplexity

- [FACT] Sonar Deep Research is retired and maps to the Agent API's `high` effort; `xhigh` is the recommended setting for top-tier deep research. https://docs.perplexity.ai/getting-started/models/models/sonar-deep-research
- [FACT, verified] **Effort presets are published and versioned (the most transparent tiering anywhere).** https://docs.perplexity.ai/docs/agent-api/effort.md

  | Effort | Model | Max steps | Reasoning | Tools |
  |---|---|---|---|---|
  | fast | gpt-6-luna | 1 | none | 1 fast search |
  | low | gpt-6-luna | 5 | minimal | web_search + fetch_url (1 URL, 10k-token budget) |
  | medium | gpt-6-luna | 15 | medium | same as low |
  | high | gpt-6.1-terra | 40 | medium | same as low |
  | xhigh | gpt-6.2-sol | 300 | high | + finance_search, sandbox |
  | ultra | claude-opus-5-5 | not frozen | not frozen | not frozen |

  - Step-budget reminders are on for every level from low upward.
  - xhigh starts "context compaction … at 150,000 tokens".
  - Presets can be pinned, e.g. `effort="xhigh@2026-11-18.0"`, and fields can be overridden.
  - `ultra` has "no frozen configuration".
- [FACT] Effort-level results. Judge, sample size and dates are not given. https://docs.perplexity.ai/docs/agent-api/migrate-from-sonar/benchmarks.md

  | Effort | BrowseComp | $/req | DeepSearchQA F1 | $/req |
  |---|---|---|---|---|
  | fast | 26.7% | $0.0014 | 53.3 | $0.0018 |
  | low | 48.7% | $0.006 | 64.9 | $0.012 |
  | medium | 71.7% | $0.016 | 85.9 | $0.031 |
  | high | 78.0% | $0.136 | 89.6 | $0.121 |
  | xhigh | 85.3% | $0.78 | 93.0 | $0.218 |

- [FACT] Nov 2026 update. https://perplexity.ai/hub/blog/improvements-to-every-agent-api-effort-level
  - `ultra` is "three parallel agents plus a fourth that merges": WANDR 85.9% at $21.71/task.
  - `high` with query-focused `fetch_url` extraction rose from 83.5 to 88.0, cost fell from $0.094 to $0.073, and input tokens dropped about 50%.
- [FACT] Structured output uses `response_format: json_schema`. Citations are flat (`search_results`/`citations`). The docs warn that URLs generated inside JSON "can be invalid or hallucinated". `usage.cost` is itemized, including `tool_calls_cost` and `tool_calls_details`. https://docs.perplexity.ai/docs/agent-api/output-control.md
- [FACT] Search API architecture paper:
  - Hybrid lexical + semantic retrieval → multi-stage ranking at document and span level, over 200B+ URLs.
  - SimpleQA/FRAMES/BrowseComp/HLE: Perplexity .930/.453/.371/.288; Exa .781/.399/.265/.242.
  - Graded with the original papers' classifiers. p50 latency 358 ms.
  - Open harness `search_evals`.
  - https://www.perplexity.ai/hub/blog/architecting-and-evaluating-an-ai-first-search-api
- [FACT] **DRACO** benchmark (Perplexity authors). https://arxiv.org/html/2602.11685v1
  - 100 tasks drawn from Deep Research queries that got thumbs-down feedback.
  - Expert rubrics average 39 criteria each, including **negative criteria** (Factual Accuracy weights from −500 to +20).
  - Judge: Gemini-3-Pro gives MET/UNMET per criterion, cross-checked with GPT-5.2 and Sonnet-4.5. The ranking held across judges.
  - Scores: Perplexity DR 70.5, Gemini DR 59.0, OpenAI DR 52.1.
- [FACT] The 2025 Deep Research launch "iteratively searches, reads documents, and reasons about what to do next", in 2–4 minutes. https://www.perplexity.ai/hub/blog/introducing-perplexity-deep-research

---

## 5. Tavily

- [FACT] `/research` parameters:
  - `model`: `mini|pro|auto`. mini is "targeted, efficient"; pro is "comprehensive, multi-angle".
  - `output_schema`, `citation_format`, `include_domains` (a soft preference) and `exclude_domains` (a hard filter).
  - Async: 201 with status pending, then poll.
  - https://docs.tavily.com/documentation/api-reference/endpoint/research
- [FACT] Streaming shows the steps `Planning → WebSearch → ResearchSubtopic (pro only) → Generating → Content → Sources → Done`, and nested tool calls carry `parent_tool_call_id`. With a schema, `content` becomes an object, and sources stay one flat list. https://docs.tavily.com/examples/quick-tutorials/research-streaming
  - [INFERENCE] pro looks like a planner that fans out to subtopic sub-agents; mini looks like a single loop.
- [FACT] Pricing is a variable credit range because "the agent decides": mini 4–110 credits, pro 15–250, at $0.008/credit. https://docs.tavily.com/documentation/api-credits
- [FACT] **Architecture post**, "Building Deep Research" (2025-11-24). https://tavily.com/blog/research-en
  - Tool outputs are distilled into **reflections**, and "only the set of past reflections should be used as context for your tool caller". Raw sources come back only for the final write-up.
  - Token use is claimed to grow linearly rather than quadratically, about 66% fewer tokens than LangChain ODR.
  - Global state with source deduplication.
  - A small tool set, and "the best tools should perform some context engineering on the tool side".
  - Retries plus a cascade to other models when a call fails.
  - LLM-as-judge evals are "difficult to trust", so they "optimized for directional feedback".
- [FACT] SealQA-Hard 55.7%, SimpleQA Verified 97.6%. The search API answered at `max_results=10`, a GPT-5.4 Mini reader wrote answers, and gpt-4.1-mini graded them with the official SealQA prompt. https://tavily.com/blog/tavily-ranks-1-on-sealqa-and-simpleqa
- [FACT] Open harness with a gpt-4.1 grader: Tavily 93.3%, Exa 71.24% (SimpleQA). https://github.com/tavily-ai/tavily-search-evals

---

## 6. You.com

- [FACT] Research API `research_effort` tiers. "Pricing is fixed per tier", and "agent scaling is the primary mechanism". https://you.com/docs/research/overview.md

  | Tier | $ per 1k | Latency |
  |---|---|---|
  | lite | $12 | <10 s |
  | standard | $50 | 10–30 s |
  | deep | $100 | <120 s |
  | exhaustive | $450 | <300 s |
  | frontier | $1,200 | p50 300 s, background only |

- [FACT] The system puts "more effort to verifying ambiguous or high-stakes claims". Output is markdown with `[[1,2]]` citations plus `sources[]`. `output_schema` is in beta, is rejected on lite, and has no documented per-field sourcing. Same URL.
- [FACT] Architecture:
  - A **single-agent** design that "scales to 1,000 reasoning turns", using up to 10M tokens/query.
  - Context masking and compaction, "without losing track of verified and unresolved findings".
  - Retry from a checkpoint.
  - https://you.com/resources/the-ydc-research-api-frontier-tier-reaches-a-new-level-of-state-of-the-art-performance
- [FACT] They rejected multi-agent ensembles as "generally compute-inefficient for agentic search tasks". https://about.you.com/resources/agentic-deep-research-how-llm-search-agents-plan-retrieve-and-synthesize-across-dozens-of-sources
- [FACT] ARI and the DeepConsult evaluation. https://you.com/articles/o3-mini-judges-ari-enterprise-winner-over-openai-deep-research
  - ARI does grounding research *before* planning, and the plan is editable.
  - DeepConsult judging: o3-mini compares pairs 6 times per query with positions swapped, and a win needs at least 4 of 6.
  - ARI won 76% against OpenAI DR.
- [MARKETING] DeepSearchQA 83.67% (later 86.61%) and FinSearchComp T2 89.95%. The judge is not disclosed.
- [FACT] Open harness. Answers are written by gpt-5.4-nano and graded by gpt-5.4-mini: "Consistent grading requires a fixed, third-party model that is not tied to any vendor being evaluated." https://you.com/resources/the-you-dot-com-web-search-eval-harness

---

## 7. Jina AI: DeepSearch and node-DeepResearch (the best open write-up of a single-loop agent)

Sources:
- Guide: https://jina.ai/news/a-practical-guide-to-implementing-deepsearch-deepresearch/
- Code: https://github.com/jina-ai/node-DeepResearch
- Follow-up post: https://jina.ai/news/snippet-selection-and-url-ranking-in-deepsearch-deepresearch/

**Loop**
- [FACT] One `while (tokenUsage < budget && badAttempts <= max)` loop. Each step, the LLM picks one action via JSON-schema output: `search | visit | reflect | answer | coding`.
- [FACT] **Gap questions** go into a FIFO queue. New gaps go to the front and the original question rotates to the back. Everything shares one context, so each later question sees what earlier ones found.
- [FACT] Recursion was rejected because budget allocation across sub-questions became intractable.
- [FACT] Actions are disabled based on state:
  - No `visit` without URLs in memory.
  - No `answer` on the step right after a rejected answer.
  - No `search`, `visit` or `reflect` on the next step if their last call added nothing new.

**Effort tiers**
- [FACT] From `src/app.ts`:

  | Effort | Token budget | Max bad attempts |
  |---|---|---|
  | low | 100k | 1 |
  | medium | 500k | 2 |
  | high | 1M | 4 |

  The API page calls effort "a preset combination of budget_tokens and max_attempts".
- [FACT] **Reserve for the answer:** normal research runs only to 85% of the budget.
- [FACT] **Beast mode** at the limit: every action except `answer` is disabled, under a stricter schema, so "we always provide some answer rather than giving up".
- [FACT] With `team_size > 1`, subproblems run in parallel (`Promise.all`) and their answers are concatenated.

**Answer evaluation**
- [FACT] Answering and evaluating use **separate prompts**; same-prompt self-evaluation was less reliable.
- [FACT] An LLM first decides which checks a question needs: `definitive`, `freshness`, `plurality`, `completeness`. The checks then run in sequence and stop at the first failure (`src/tools/evaluator.ts`).
  - Freshness uses a maximum age per topic: financial data 0.1 days, breaking news 1, tech news 7, API docs 90.
  - Plurality maps wording to item counts: "few" = 2–4, "comprehensive" = 10+.
  - A rejected answer becomes a "bad attempt", and its lessons go into the prompt.

**Memory, snippets and URL ranking**
- [FACT] No vector database. The knowledge store holds `{question, answer, references, type}` items plus a step "diary".
- [FACT] Prompts are built from XML sections: `<knowledge>`, `<bad-attempts>`, `<learned-strategy>`, `<actions>`.
- [FACT] Snippet selection: late-chunked embeddings and a sliding window that picks the span most similar to the query. The chosen window is then masked so the next snippet comes from different content.
- [FACT] URL ranking signals:
  - frequency across SERPs, domain frequency, path similarity
  - reranker score, recency
  - top-k per hostname
  - "we found LLMs essentially pick URLs at random"
- [FACT] Queries are de-duplicated with embeddings. Expanding queries across languages and tones is "surprisingly crucial".

**Structured output, cost and benchmarks**
- [FACT] Structured output is a **post-hoc** extraction from the final text answer. References carry an `exactQuote` and pass a relevance threshold of 0.80.
- [INFERENCE] There is no per-field provenance.
- [FACT] Typical run is about 500k tokens and 50 s.
- [FACT] **No benchmarks are published.**

---

## 8. Valyu DeepResearch

- [FACT] Modes. Approximate prices are fast $0.10, standard $0.50, heavy $2.50, max $15. https://docs.valyu.ai/guides/deepresearch

  | Mode | Credits | Max steps | Wall-clock limit |
  |---|---|---|---|
  | instant | 8 | 1 | 2 min |
  | fast | 25 | 12 | 10 min |
  | standard | 100 | 25 | 20 min |
  | heavy | 500 | 45 | 45 min |
  | max | 2,500 | 75 | 90 min |

- [FACT] JSON-schema output (cannot be mixed with markdown/pdf). Numbered citations plus `sources`, which can include `locations` with an excerpt and page number. No per-field sourcing. `cost_detail` itemizes each tool's units and USD. Same URL.
- [MARKETING] "Numerical claims are verified before they enter the deliverable." The loop itself is not described. https://www.valyu.ai/blog/introducing-deepresearch
- [FACT] DRACO 72.7% (heavy) vs Perplexity DR 70.5%. https://www.valyu.ai/blog/introducing-deepresearch . Linkup's own comparison post lists Valyu DRACO at 53.1, which conflicts. https://linkup.so/blog/best-researcher-api-in-2026-deep-research-apis-compared
- [FACT] Search-API benchmark:
  - FreshQA: Valyu 79, Parallel 52, Exa 24.
  - SimpleQA: Valyu 94, Exa 91.
  - Graded by three judges (Gemini 2.5 Pro, Sonnet 4, GPT-4.1) as correct, partially correct or incorrect.
  - Linkup was not included.
  - https://www.valyu.ai/blogs/benchmarking-search-apis-for-ai-agents

---

## 9. Firecrawl

- [FACT] `/v1/deep-research` (`maxDepth`, `timeLimit`, `maxUrls`; returns typed `activities[]`) is **deprecated**, with removal on 2026-12-10. Users should migrate to `/v2/agent`. https://docs.firecrawl.dev/features/alpha/deep-research
- [FACT] `/v2/agent`:
  - Inputs: `prompt`, optional `urls`, JSON `schema`, `effort` low/medium/high, `maxCredits` (default 2,500).
  - Model `spark-2`.
  - Hitting the credit limit returns `stopReason: "credit_limit_reached"` plus a best-effort `partial`.
  - Ordered trace events. Failed runs aren't billed.
  - The docs don't describe per-field citations.
  - https://docs.firecrawl.dev/features/agent
- [MARKETING] Spark 1 Pro has about 50% recall against 15–37% for Manus, Parallel and Exa. The method is not given. https://firecrawl.dev/blog/introducing-spark-1
- [FACT] Open-source dzhng/deep-research on Firecrawl: recursion over breadth (default 4) × depth (default 2). Each level extracts "learnings" and new directions. https://github.com/dzhng/deep-research

---

## 10. Other players

- **Nimble Web Search Agents.** A near-clone of Exa Agent, launched July 2026.
  - [FACT] Modes `research | enrichment | dataset_building`, with an `output_schema` where "every value cited". A **trust report** gives verbatim excerpts per claim, graded confidence and every source consulted. https://docs.nimbleway.com/nimble-sdk/web-search-agents/overview
  - [FACT] Pricing and time by effort (**the same low/medium/high prices as Exa**). Effort "widens the fan-out, adds research rounds, and raises the bar on source verification". https://docs.nimbleway.com/nimble-sdk/web-search-agents/efforts

    | Effort | Price | Typical time |
    |---|---|---|
    | low | $0.025 | 10–30 s |
    | medium | $0.10 | 1–3 min |
    | high | $0.50 | 5–15 min |
    | x-high | $2.00 | 15–30 min |

  - [FACT] No benchmarks published.
- **Sixtyfour** (people/company enrichment).
  - [FACT] `tier` micro…xhigh, a `fields` schema and a `research_plan`. Returns `enrichment_references` ("what each source supports") and a 0–10 confidence. Per-field sources and justification come only with `field_confidence` or on xhigh. https://docs.sixtyfour.ai/api-reference/endpoint/enrich-lead
- **Brave AI Grounding (`enable_research`).** https://brave.com/blog/ai-grounding/
  - [FACT] Averages 7 queries and 210 pages per SimpleQA question, at 74 s.
  - [FACT] F1 94.1% with multi-search vs 92.1% with single search. "More than half" of questions need only one search.
  - [FACT] Grading: an LLM judge, then **human audit**. 167 of the 292 judge rejections turned out to be judge errors or bad gold answers. They also filtered for contamination and measured noise at about ±0.2%.
- **Bright Data Deep Lookup.**
  - [FACT] Preview 10 records → refine → full run, plus an "enrich column" endpoint. No loop internals. https://docs.brightdata.com/api-reference/deep-lookup/overview
- **Mistral Agentic Search.**
  - [FACT] A loop over an index with `search/open/navigate/read/grep`. FinanceBench 26.7% → 86%, with an LLM judge calibrated to human labels. It is document retrieval, not web research. https://www.mistral.ai/news/agentic-search
- **Azure Foundry Deep Research.**
  - [FACT] Now deprecated. Published pipeline: gpt-4o clarifies and scopes → Bing grounding → o3-deep-research. https://learn.microsoft.com/en-us/azure/ai-foundry/agents/how-to/tools/deep-research
- **Nothing substantive published about research-loop internals:** xAI (search tool pricing only, https://docs.x.ai/developers/pricing), Kagi (Research Assistant not in the API, https://help.kagi.com/kagi/api/fastgpt.html), Cohere, Zhipu, Olostep, Spider, Clado, LightOn.

---

## 11. Frontier labs

### 11.1 Anthropic: "How we built our multi-agent research system" (2025-06-13)
https://www.anthropic.com/engineering/multi-agent-research-system

**Architecture**
- [FACT] Orchestrator-worker: a lead agent (Opus 4) plans and spawns subagents (Sonnet 4). A separate **CitationAgent** attaches sources at the end.
- [FACT] The lead saves its plan to Memory because context over 200k tokens gets truncated.
- [FACT] Stopping: "once sufficient information is gathered".

**Effort scaling written into the prompt**
- [FACT] "Simple fact-finding requires just 1 agent with 3-10 tool calls; direct comparisons might need 2-4 subagents with 10-15 calls each; complex research might use more than 10 subagents."
- [FACT] An early failure mode was "spawning 50 subagents for simple queries".

**Parallelism**
- [FACT] The lead spins up 3–5 subagents in parallel, and each subagent runs 3+ tools in parallel. This cut time by up to 90% on complex queries.
- [FACT] Limitation: subagents run synchronously, so the lead waits for each batch to finish.

**Tokens and models**
- [FACT] "Token usage by itself explains 80% of the variance" on BrowseComp. Tokens + tool calls + model explain 95%.
- [FACT] Multi-agent uses about 15× the tokens of chat. Upgrading the model beats doubling the token budget.
- [FACT] Multi-agent beat single-agent Opus 4 by 90.2% on an internal eval (not reproducible).

**Prompting**
- [FACT] Each subagent brief needs "an objective, an output format, guidance on the tools and sources to use, and clear task boundaries".
- [FACT] "Start with short, broad queries … then progressively narrow."
- [FACT] Interleaved thinking after tool results.
- [FACT] An agent that rewrote tool descriptions gave a 40% cut in task time.

**Evaluation**
- [FACT] Start with about 20 real queries.
- [FACT] LLM judge rubric: factual accuracy, citation accuracy, completeness, source quality, tool efficiency. "A single LLM call … outputting scores from 0.0-1.0 and a pass-fail grade was the most consistent."
- [FACT] Humans caught a bias toward SEO content farms that the judge missed.

**Long runs**
- [FACT] Summarize completed phases into external memory, and spawn fresh subagents when context runs out.
- [FACT] Subagents can write to a filesystem and return lightweight references.
- [FACT] Resume from failure, full tracing, and rainbow deployments.

**Cookbook prompts** https://github.com/anthropics/claude-cookbooks/tree/main/patterns/agents/prompts
- [FACT] `research_lead_agent.md`:
  - Classifies each query as depth-first, breadth-first or straightforward.
  - Subagent counts: 1 / 2–3 / 3–5 / 5–10, with a hard limit of 20.
  - "STOP FURTHER RESEARCH" when returns diminish.
  - The lead writes the report itself and never delegates it.
  - No citations in the draft.
- [FACT] `research_subagent.md`:
  - Tool-call budget: <5 simple, about 10 hard, 15 very hard. Hard limit of 20 calls or about 100 sources.
  - OODA loop each step.
  - Use `web_fetch` to read full pages instead of relying on snippets.
  - Flag speculative or aggregator sources.
  - Pass conflicts up to the lead.
- [FACT] `citations_agent.md`: the report text must stay "100% identical, only add citations".

**Related Anthropic posts**
- [FACT] "Effective context engineering": just-in-time retrieval by identifier (URLs), compaction, clearing old tool results, note-taking. Subagents return "1,000-2,000 tokens". https://www.anthropic.com/engineering/effective-context-engineering-for-ai-agents
- [FACT] "Writing effective tools": a `response_format` concise/detailed option, truncation defaults, actionable errors, and tracking runtime, call count, tokens and errors per run. https://www.anthropic.com/engineering/writing-tools-for-agents

### 11.2 OpenAI Deep Research
- [FACT] An o3 variant trained end-to-end with RL on browsing and Python. It can backtrack. It takes 5–30 min and cites specific passages. https://openai.com/index/introducing-deep-research/
  - Scores: HLE 26.6%, GAIA pass@1 67.36.
  - Pass rate rises with the number of tool calls.
  - 2026 updates: MCP support, trusted-site restriction, interrupt and steer.
- [FACT] The system card covers training to resist prompt injection while browsing. https://openai.com/index/deep-research-system-card/
- [FACT] **BrowseComp.** https://openai.com/index/browsecomp/ , https://arxiv.org/html/2504.12516
  - 1,266 questions, "hard to find but easy to verify". Humans solved 29.2%.
  - Deep Research scores 51.5% with a calibration error of 91%.
  - Grader: an LLM judge with the HLE prompt, extracting `{extracted_final_answer, reasoning, correct, confidence}`.
  - Best-of-N over 64 samples adds 15–25%.
- [FACT] The API models (`o3-deep-research`, `o4-mini-deep-research`) **shut down on 2026-07-23**. https://developers.openai.com/api/docs/models/o3-deep-research
  - The cookbook pattern added two gpt-4.1 pre-steps: **clarify**, then **rewrite the prompt into research instructions**. https://developers.openai.com/cookbook/examples/deep_research_api/introduction_to_deep_research_api
  - The replacement is a reasoning model with web search at high/xhigh effort, plus `return_token_budget`, `search_context_size` and `background`. It returns a `sources` list separate from citations. https://developers.openai.com/api/docs/guides/tools-web-search?api-mode=responses

### 11.3 Google Gemini Deep Research
- [FACT] "A multi-step research plan for you to either revise or approve", then search, read and repeat. https://blog.google/products/gemini/google-gemini-deep-research/
- [FACT] Architecture claims from the product page. https://gemini.google/overview/deep-research/
  - The planner decides which sub-tasks run in parallel and which in sequence.
  - An "asynchronous task manager that maintains a shared state between the planner and task models" recovers from errors without restarting.
  - Long context plus RAG.
  - "Multiple passes of self-critique."
- [FACT] Developer agent (Dec 2025). https://blog.google/technology/developers/deep-research-agent-gemini-api/
  - Loop: "formulates queries, reads results, identifies knowledge gaps, and searches again".
  - HLE 46.4%, DeepSearchQA 66.1%, BrowseComp 59.2%.
  - The post claims JSON schema output.
- [FACT] Current docs list **"Structured output: Not supported"**, which contradicts that post. https://aistudio.google.com/docs/deep-research
  - Two tiers, published per task:

    | Tier | Cost/task | Searches | Input tokens | Output tokens |
    |---|---|---|---|---|
    | Standard | about $1–3 | about 80 | about 250k (50–70% cached) | about 60k |
    | Max | about $3–7 | up to about 160 | about 900k | about 80k |

  - `collaborative_planning` returns a plan for approval first.
  - Maximum 60 min; most tasks finish in under 20.
- [FACT] Deep Research Max (Apr 2026) "leverages extended test-time compute to iteratively reason, search and refine". https://blog.google/innovation-and-ai/models-and-research/gemini-models/next-generation-gemini-deep-research/
- [FACT] **TTD-DR** (Google Research). https://research.google/blog/deep-researcher-with-test-time-diffusion/
  - Draft first: "a messy first draft is gradually polished". The draft drives the next query, and findings revise the draft.
  - Component self-evolution: multiple variants are scored by an LLM judge and merged.
  - 74.5% win rate against OpenAI DR.
- [FACT] `gemini-fullstack-langgraph-quickstart`:
  - Loop: generate queries → search → reflect on knowledge gaps → follow-up queries → answer with citations.
  - Defaults: `number_of_initial_queries=3`, `max_research_loops=2`.
  - Models: flash for queries, 2.5-flash for reflection, pro for the answer.
  - https://github.com/google-gemini/gemini-fullstack-langgraph-quickstart

---

## 12. Open-source harnesses (brief)

- **LangChain open_deep_research.** https://www.langchain.com/blog/open-deep-research , https://github.com/langchain-ai/open_deep_research
  - [FACT] Three phases: scope (clarify, then write a **research brief**) → research (supervisor plus subagents with isolated context, which **compress** their findings before returning) → one-shot write. Parallel section-writing was dropped because the sections came out disjoint.
  - [FACT] DeepResearch Bench RACE, reported with cost:
    - gpt-4.1: 0.4309, $45.98, 58M tokens
    - sonnet-4: 0.4401, $187
    - gpt-5: 0.4943
- **Hugging Face Open DeepResearch.** https://huggingface.co/blog/open-deep-research
  - [FACT] A smolagents **CodeAgent** with a text browser, scoring 55.15% on GAIA validation.
  - [FACT] Switching to JSON tool calls dropped the score to 33%, and code actions need about 30% fewer steps.
- **STORM / Co-STORM.** https://github.com/stanford-oval/storm
  - [FACT] Discovers perspectives from similar articles, then simulates writer↔expert conversations grounded in search, then builds an outline, then writes a cited article.
  - [FACT] Co-STORM adds a moderator and a mind map.
- **GPT Researcher.** https://github.com/assafelovic/gpt-researcher
  - [FACT] A planner writes the questions, execution agents research each one in parallel, and a publisher assembles the report.
  - [FACT] About 1 min and $0.08 for a standard report. The deep tree mode takes about 7–12 min and $1.30.
- **Tongyi DeepResearch / IterResearch.** https://github.com/Alibaba-NLP/DeepResearch , https://arxiv.org/html/2509.13309v2
  - [FACT] Each round rebuilds the workspace as the question, the evolving report and the last action and observation, dropping earlier history to avoid "cognitive suffocation".
  - [FACT] Heavy mode runs n parallel agents, and a synthesis agent merges their *final reports*. Returns diminish beyond n=8.
  - [FACT] BrowseComp 43.4–51.7.
- **OpenResearcher.** https://arxiv.org/abs/2603.20278
  - [FACT] Three primitives (search, open, find) over an offline corpus. 54.8% on BrowseComp-Plus.
  - [INFERENCE] These map almost one-to-one onto Linkup `/search` + `/fetch` + local grep.

---

## 13. Benchmarks: what they measure and how they're graded

| Benchmark | Measures | Grading | Notes for Linkup vs Exa |
|---|---|---|---|
| SimpleQA (https://openai.com/index/introducing-simpleqa/) | 4,326 short facts | Classifier: correct / incorrect / not attempted | Saturated (most systems 90%+); use only as a sanity check |
| FRAMES (https://arxiv.org/abs/2409.12941) | Multi-hop RAG questions | LLM judge | Good mid-difficulty set |
| BrowseComp (https://openai.com/index/browsecomp/) | 1,266 hard-to-find short answers | LLM judge with HLE prompt; calibration from confidence | 48% memorized (Exa ATLAS); vendors trained on it |
| BrowseComp-Plus (https://arxiv.org/abs/2508.06600) | BrowseComp over a fixed ~100k-document corpus | gpt-4.1 judge; reports search calls and recall | Separates the retriever from the agent, but doesn't use live Linkup |
| DeepSearchQA (https://arxiv.org/abs/2601.20975) | 900 exhaustive-list tasks; tests stopping and de-duplication | LLM autorater; precision, recall, F1 and fully-correct rate | 61% memorized per ATLAS; dataset card warns that changing the judge shifts results |
| WideSearch | 100 English table-building tasks | Row-F1 (all cells correct) | **Exa's chosen benchmark for Exa Agent** |
| ATLAS (https://exa.ai/blog/atlas-benchmark) | 547 find-all + enrich tasks | Mostly deterministic; 4.5% LLM judge | 9% memorized; not public yet |
| DeepResearch Bench (https://github.com/Ayanami0730/deep_research_bench) | 100 PhD-level report tasks | RACE (reference-relative report quality) + FACT (statement–URL support check) | Judges switched to GPT-5.5 / GPT-5.4-mini in 2026, so older scores aren't comparable |
| DRACO (https://arxiv.org/html/2602.11685v1) | 100 failed real-world deep-research queries | Expert rubric MET/UNMET with negative criteria; multiple judges | Built by Perplexity |
| SealQA (https://arxiv.org/abs/2506.01062) | Questions with conflicting or noisy search results | LLM judge | Tests verification |
| HLE / GAIA / WebWalkerQA | Expert reasoning / tool use / site traversal | Judge, exact match, or judge | Less relevant to schema enrichment |

---

## 14. Comparison table

Legend: — = not published. "Flat" = one source list for the whole answer.

| Vendor / system | Loop architecture (published?) | Effort / compute tiers | Structured output | Per-field sourcing | Verification / self-critique | Stopping | Context management | Benchmarks and grader | Cost / latency anchors |
|---|---|---|---|---|---|---|---|---|---|
| **Exa Agent** | Marketing only: subagents, "model fusion", highlights | minimal…xhigh fixed price; auto/ultra metered; **internals —** | JSON Schema; nulls allowed | **Yes**: `grounding[{field, citations, confidence}]` | — | `stopReason` enum; budget/time caps; partial results | Highlights (marketing) | WideSearch Row-F1 (judge —); Ultra: relative deltas, gpt-6-luna judge | $0.025 / $0.10 / $0.50 (low/med/high); "seconds to minutes" |
| Exa Deep Search | Plan → search → refine → synthesize | deep-lite / deep / deep-reasoning | ≤10 properties, 2 nesting levels | Yes (`grounding`) | "refine if incomplete/contradictory" | — | — | Charts only | $12–15 per 1k; 4–40 s |
| Exa Research (retired) | Planner → parallel tasks → observer (LangChain post) | research / pro | JSON per task | Citations | — | — | Tasks see only cleaned outputs; snippets first | SimpleQA 94.9% (marketing) | 15 s–3 min |
| **Linkup /search, /research** | deep = "multi-iteration search-and-scrape with evaluation"; research = sub-questions plus parallel threads (marketing) | flash/fast/standard/deep; research S/M/L/XL | Yes | **No** (flat) | "cross-checking" at higher depths | "has the answer or runs out of budget" | Query-time snippets | SimpleQA, SealQA, FinSearchComp (judge —); AA index 68 (independent) | $0.005 / $0.05 per search; research $0.25–2.50, 2–20 min |
| **Parallel Task** | **Detailed**: code-exec harness, budget warnings, compaction | 9 processors = budget size; max fields per tier | auto / text / JSON | **Yes**: Basis with excerpts, reasoning, calibrated confidence | Basis reasoning; FindAll checks every condition | Budget warning → write answer | Data in interpreter variables; compaction; caching | BrowseComp, DeepSearchQA, DRB, SealQA; judge unnamed | $5–2,400 per 1k; 45 s–2 h p50 range |
| **Perplexity Agent API** | Tool loop; ultra = 3 agents + merger | **Versioned presets**: model, max steps, reasoning, tools | json_schema | No (warns that URLs in JSON may be hallucinated) | — | Step cap + budget reminders | Compaction at 150k (xhigh); query-focused fetch | BrowseComp / DSQA per effort; DRACO (Gemini-3-Pro judge) | $0.0014–0.78 per request |
| Tavily /research | Planner → subtopic sub-agents (pro), inferred from stream | mini / pro; variable credits | output_schema | No (flat) | — | — | **Reflections-only context**; dedup global state | SealQA / SimpleQA, gpt-4.1-mini judge | $0.03–2.00 per request |
| You.com Research | Single agent, up to 1,000 turns | lite → frontier, fixed price | Beta schema | No (flat) | Extra effort on ambiguous claims | — | Masking + compaction; checkpoints | DSQA, FinSearchComp (judge —); harness gpt-5.4-mini | $0.012–1.20 per request; <10 s to 300 s+ |
| Jina DeepSearch | **Open code**: single loop with gap-question queue | Token budget + bad attempts (100k/1, 500k/2, 1M/4) | Post-hoc extraction | No | **Separate evaluator**: definitive / fresh / plural / complete | 85% budget then beast mode | Knowledge items + diary; snippet windows | **None published** | about 500k tokens, about 50 s |
| Valyu DeepResearch | — | Credits + max steps + wall-clock | JSON Schema | No (flat, with excerpts) | "Numerical claims verified" (marketing) | Step / time caps | — | DRACO, ScholarQA; 3-judge search eval | $0.10–15 per task |
| Firecrawl /v2/agent | — | low/med/high + maxCredits | JSON schema | Not documented | — | `credit_limit_reached` + partial | — | Recall claim only | A few hundred credits |
| Nimble Agents | Plan into goals → search/extract → cross-check | low/med/high/x-high (same prices as Exa) | Yes | **Yes**: trust report with verbatim excerpts | Cross-check, authority ranking | — | — | None | $0.025–2.00; 10 s–30 min |
| Anthropic Research | **Detailed**: lead + parallel subagents + CitationAgent | Prompt rules: 1 / 2–4 / 10+ subagents | — | Citation pass at the end | Interleaved thinking; lead resolves conflicts | Diminishing returns; tool-call caps | Memory, fresh subagents, 1–2k-token returns | Internal eval; BrowseComp variance analysis; 0–1 LLM rubric | about 15× chat tokens |
| OpenAI DR | RL-trained single agent (o3) | o3 vs o4-mini; now effort + `return_token_budget` | — | Passage citations | Backtracking (learned) | Learned | — | HLE, GAIA, BrowseComp (HLE-prompt judge) | 5–30 min; $10/$40 per M tokens |
| Gemini DR | Plan → parallel/serial sub-tasks; async task manager | Standard vs Max (80 vs 160 searches) | Docs say not supported | Claims granular sourcing | "Multiple passes of self-critique" | — | 1M context + RAG | HLE, DSQA, BrowseComp; TTD-DR | $1–3 vs $3–7; <20 min |
| LangChain ODR | Brief → supervisor + subagents → single writer | Configurable | — | Citations | — | Iteration caps | **Compression step** | DRB RACE with cost | $46–187 per 100 tasks |
| Tongyi IterResearch | Round-based workspace rebuild; heavy = n agents + synthesis | n parallel agents | — | — | Synthesis across reports | Agent decides | **Workspace rebuilt each round** | HLE, BrowseComp | Open weights |

---

## 15. Top 10 ideas to borrow for the Linkup agent

1. **Copy Exa's output and trace contract exactly, then do better on transparency.**
   - Return `output.text`, `output.structured` and `output.grounding[] = {field: JSONPath, citations[{url,title,excerpt}], confidence}`.
   - Return a `stopReason` drawn from Exa's enum, plus `usage` and `costDollars`.
   - Add what Exa doesn't expose: a full step trace (tool, args, latency, tokens in/out, $ per step), like Perplexity's `tool_calls_details` and Valyu's `cost_detail`.
   - Allow `null` or `cannot_verify` instead of guessing (Exa best practices).
   - Sources: §1.1, §4, §8.
2. **Define effort as a versioned, published budget preset, and enforce it in code.**
   - Example: `low@v1` is ≤3 `/search` (fast/standard), ≤1 `/fetch`, small model, no verifier, target about $0.01. `medium@v1` is ≤10 searches, ≤4 fetches, one reflect/gap round, verifier on required fields. `high@v1` is a planner plus 3–6 parallel workers, ≤40 tool calls, Linkup `deep` allowed, full per-field verification and a stronger model.
   - Print the preset in the trace.
   - Models: Perplexity presets, Jina budgets, Anthropic's scaling rules, Gemini's per-tier search and token counts.
   - Sources: §4, §7, §11.1, §11.3.
3. **Use budget-aware execution with a reserved final answer.**
   - Track $ and tokens live. Inject "budget reminder" messages at 50% and 80%.
   - At 85% of budget, enter Jina-style **beast mode**: answer only, from collected evidence.
   - Never return empty. Return partial results with `stopReason: budget_reached`.
   - Sources: Parallel §3, Jina §7, Exa §1.1.
4. **Build an evidence ledger, not a transcript.**
   - When a page is read (Linkup snippet or `/fetch`), write `{claim/field, value, url, verbatim excerpt, published_at}` records to a ledger.
   - Keep only the ledger and a short plan in the LLM context, Tavily-reflections style. Raw page text lives outside context and is re-read only when needed (Parallel interpreter variables, Anthropic just-in-time retrieval).
   - Fill schema fields *only* from ledger records. Per-field citations then come for free and can't be hallucinated (the risk Perplexity warns about).
   - Sources: §3, §4, §5, §11.1.
5. **Work from snippets first, fetch on demand, and cascade fetch modes by cost.**
   - Linkup already returns query-specific snippets.
   - Call `/fetch` only when a field can't be grounded from snippets (Exa Research's published rule). Try `standard`, no JS ($0.001) first, and escalate to `renderJs`/`pro` only on failure.
   - Consider `/fetch` with `schema` + `instructions` for cheap field extraction on a known page.
   - Sources: §1.3, §2.
6. **Treat each `input.data` row as an independent sub-task, and size the budget by field count.**
   - Fan out one worker per row (or per batch of rows), with the shared schema and per-row trace and status, like Parallel Task Groups.
   - Scale each row's budget with the number and difficulty of schema fields: Parallel's guidance is about 2 fields for lite, about 10 for core, about 20 for pro.
   - Workers return compact JSON plus ledger IDs, never their reasoning (Exa Research observer pattern, Anthropic's 1–2k-token returns).
   - Sources: §1.3, §3, §11.1.
7. **Run a separate verifier that checks each field.**
   - The verifier is a different prompt from the answerer (Jina found self-evaluation in the same prompt less reliable).
   - For each field, check: is the value non-null? Does the cited excerpt literally appear in fetched text? Does the excerpt entail the value? Is it fresh enough (Jina's freshness table)? Is the list complete (Jina plurality)?
   - Failures become targeted gap queries (Jina gap queue, Gemini quickstart reflection).
   - Assign confidence like Parallel Basis: high when ≥2 independent domains agree, low when there is one source or a conflict.
   - Spend extra effort only on contested fields (You.com).
   - Sources: §3, §6, §7, §11.3.
8. **Plan and rewrite the query first, and start wide before narrowing.**
   - A cheap model turns the query and schema into a research brief: sub-questions, per-field search hints, expected list size. This follows the OpenAI cookbook's rewrite step and LangChain's brief, with no clarifying questions since the API is non-interactive.
   - Start with short broad Linkup queries, then narrow (Anthropic).
   - Use multilingual and rephrased query expansion with embedding dedup (Jina).
   - Send Linkup queries that "describe what the search must find" (Linkup docs).
   - Sources: §2, §7, §11.1, §11.2, §12.
9. **Rank URLs before fetching, and diversify domains.**
   - Score candidate URLs by frequency across searches, domain authority and diversity (top-k per host), recency (`publishedAt`), and a penalty for content farms and aggregators.
   - Don't let the LLM pick URLs freely ("LLMs essentially pick URLs at random").
   - Sources: Jina §7, Anthropic §11.1.
10. **At `high`, run parallel branches and merge them, but only for list-building and enrichment.**
    - Run 2–4 independent branches with different query angles, then merge their *final* outputs. Resolve field conflicts by source authority and agreement. This follows Perplexity ultra (3 + merger), Tongyi Heavy, and Anthropic's lead plus subagents.
    - For single-fact questions, stay single-loop. You.com found ensembles compute-inefficient, and Anthropic says multi-agent costs about 15× chat tokens.
    - Sources: §4, §6, §11.1, §12.

Honorable mentions:
- Add a CitationAgent-style pass for the free-text answer (§11.1).
- At high effort, try TTD-DR's draft-first loop, where the draft drives the next query (§11.3).
- Use a code-execution harness so raw `/fetch` results stay out of context (Parallel §3, HF CodeAgent §12). This is a bigger lift, so do it only if time allows.

---

## 16. Benchmark design for a fair Linkup-agent vs Exa Agent evaluation

1. **Match on cost and show the Pareto frontier.**
   - Run Exa Agent at low/medium/high ($0.025 / $0.10 / $0.50, fixed and known) and your agent at low/medium/high. Measure your actual $ per task (LLM tokens + Linkup calls at list price).
   - Plot score against log($/task), with p50/p90 latency as a second chart. Every vendor uses this chart, and Exa uses it for WideSearch.
   - Optionally add Linkup `/research` S/M and Perplexity Agent low/medium/high as reference points.
2. **Use a task mix that matches the interface:**
   - (a) Short-answer factual and multi-hop: a FRAMES and SealQA subset. Only a small SimpleQA sanity slice, because it is saturated.
   - (b) Schema output: WideSearch-style tables (Exa's own benchmark, which signals good faith).
   - (c) `input.data` enrichment: about 20–50 rows × 3–6 fields. Build these yourself from fresh, verifiable facts (e.g. 2026 funding rounds, current CEOs, headcounts), so neither system has memorized them.
   - ATLAS is the ideal benchmark if it is released in time.
3. **Grade structured output deterministically where possible.** Use ATLAS-style rules: alias-matched entities, normalized cell comparison, and an LLM judge only for leftover cells. Report Row-F1 (headline), Item/cell F1 and Discovery F1. Score correct blanks explicitly, so `null` beats a confident wrong answer. Report how often the judge is used.
4. **Grade citations per field.** For each field, fetch the cited URL and have a judge check that the excerpt supports the value (DeepResearch Bench FACT style). Report **citation precision**, and the share of fields with no citation. Exa's `grounding` makes this measurable on both systems. Your evidence ledger should win here.
5. **Use one judge from a third party, and validate it.**
   - Use one pinned judge model from a vendor not under test (You.com and Tavily practice), with the benchmark's original grading prompt (HLE/BrowseComp prompt for short answers).
   - Re-grade with a second judge and check the ranking holds (DRACO practice).
   - Hand-audit a sample of judge rejections. Brave found 167 of 292 were judge or gold-answer errors.
6. **Control for contamination and dependence on search.**
   - Run a closed-book baseline (no tools) on every item, and drop or flag items the LLM answers without search (Exa's ATLAS memorization test).
   - Avoid relying on BrowseComp: 48% memorized, and vendors trained on it.
7. **Report variance and failures.**
   - At least 3 runs per item, or bootstrap 95% CIs (Exa Scout harness). Count timeouts and errors as 0.
   - Run everything on the same day, because live-web answers drift.
   - Publish question IDs, prompts, judge prompt, raw traces and per-run cost. That covers everything Parallel admits it doesn't publish.
8. **Separate the harness from the index.**
   - Exa showed that swapping the search backend under a fixed harness moves scores by about 16%.
   - Run a **cross-ablation** to explain wins and losses: your harness on Linkup vs your harness on the Exa Search API (same model, same budget). Then any gap against Exa Agent can be split into "index quality" and "agent loop quality".
   - Optionally add a Linkup adapter to Exa's open Scout harness (https://github.com/exa-labs/benchmarks), so Linkup search is also measured on Exa's own ruler.
9. **Measure calibration.** Bucket fields by the reported `confidence` (both systems emit one) and report the error rate per bucket, as Parallel does for Basis. A well-calibrated "low" lets users route fields to human review, which is a real product win even where accuracy ties.
10. **Be explicit about where each system should win.**
    - Expected wins for Exa: large list-building and recall, because of its index and Websets heritage.
    - Expected wins for Linkup: freshness, cost per correct field, and citation precision.
    - Pre-register these hypotheses before running, so the explainer reads as analysis rather than post-hoc spin.
