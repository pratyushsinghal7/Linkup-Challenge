# Who pays for AI web-research APIs, and for what tasks

Research date: 2026-12-01. Every claim has a URL. Almost all sources are vendor-published (case studies, testimonials, benchmark pages), so treat metrics and "beats X" claims as **marketing claims** unless noted otherwise. Vendor benchmarks are self-run on harnesses each vendor controls, and different vendors report contradictory rankings on the same benchmark (see section 8).

---

## 1. Exa (exa.ai)

Products: Search, Contents, Agent API (launched June 2026), Monitors, Websets ([exa.ai](https://exa.ai), [Exa Agent launch](https://exa.ai/blog/exa-agent)). Segments named on the homepage: Enterprise, Finance, Consulting/research, Legal, Recruiting ([exa.ai](https://exa.ai)).

### (a) Named customers and segments
From [exa.ai/customers](https://exa.ai/customers):

| Customer | Segment | Use |
|---|---|---|
| HubSpot | CRM | Real-time people and company search for Breeze agents, plus Monitors ([case](https://exa.ai/customers/hubspot)) |
| monday.com | CRM / Work OS | Lead agents that find, enrich, qualify and route prospects ([case](https://exa.ai/customers/monday)) |
| 11x | AI SDR | Buying-signal lead discovery, account research ([case](https://exa.ai/customers/11x)) |
| HockeyStack | Revenue intelligence | Search data for revenue intel ([customers](https://exa.ai/customers)) |
| Obvious | Data platform | Lookalike company cohorts and contacts for BD ([case](https://exa.ai/customers/obvious)) |
| Revolut | Fintech | Explaining stock moves in push alerts ([case](https://exa.ai/customers/revolut)) |
| WhyHow.AI | Legal tech (plaintiff litigation intel) | Early class-action and mass-tort signals ([case](https://exa.ai/customers/whyhow)) |
| Cognition (Devin), CodeRabbit | Coding agents | Web search for coding agents ([customers](https://exa.ai/customers)) |
| Firefox, OpenRouter, Stack AI | Browser / API platform / agent platform | Cited AI search; grounding ([customers](https://exa.ai/customers)) |
| Anara | Healthcare / science AI | Research-paper retrieval ([customers](https://exa.ai/customers)) |
| Mercor, Aaru, WebFX | Hiring, simulation, marketing agency | Curated web data; research briefs ([customers](https://exa.ai/customers)) |
| Salesloft, Clay | GTM | Logos on the GTM page only ([GTM page](https://exa.ai/use-cases/gtm)) |

VCs and recruiters: Exa markets Websets for deal sourcing and recruiting ([Exa insights, promotional](https://insights.exa.ai/10-early-stage-sourcing-strategies-vc-teams-can-use-today); [G2 listing](https://www.g2.com/sellers/exa)). Public sample Websets include "AI founders funded by 16vc" ([websets.exa.ai](https://websets.exa.ai/websets/cmaygmxvv000fjf0isz2po7tn)). **I found no named VC-firm or recruiting-firm case study.**

### (b) Concrete tasks and example queries
- monday.com: "VPs of RevOps at Series B SaaS companies in North America that recently hired a CRO"; daily top-10 ICP leads per rep; resolving partial records or emails into full profiles ([case](https://exa.ai/customers/monday)).
- GTM page examples: "Accounts that posted SDR roles this quarter, plus the RevOps lead at each", "Series B fintechs in the EU building payments in-house", "Developer tools adding a sales team for the first time" ([GTM](https://exa.ai/use-cases/gtm)).
- 11x: turning a customer's description of a strong prospect into matching accounts, then finding triggers such as hiring for a function, using certain tooling, entering a new market, or showing operational needs on their website. Volumes: 7.2M+ searches, 2.7M+ Webset items ([case](https://exa.ai/customers/11x)).
- Obvious: "companies similar to a known product across a niche market", then the decision-makers ([case](https://exa.ai/customers/obvious)).
- Revolut: explaining an 8% one-day stock move from news, filings, central-bank statements or analyst notes, using multi-hop links from a macro event to a sector to the company. Runs 1,500+ alerts a week ([case](https://exa.ai/customers/revolut)).
- WhyHow: weak signals of emerging drug reactions, latent auto defects and privacy abuses in niche articles, forums and regulatory filings ([case](https://exa.ai/customers/whyhow)).
- HubSpot: monitoring companies for funding, leadership changes and launches to trigger workflows ([case](https://exa.ai/customers/hubspot)).
- Exa Agent example: "Research all publicly available information on Databricks: recent funding, product launches, partnerships, executive hires, conference talks, and public GitHub activity" ([launch](https://exa.ai/blog/exa-agent)).

### (c) What ordinary search could not do (customer-stated)
- **Long-tail or niche company coverage.** Purchased lists left out known in-market companies, and classification systems missed firms that straddle services and software. Market maps had cost "hundreds of thousands" ([Obvious](https://exa.ai/customers/obvious)).
- **Criteria that fixed DB filters can't express, plus freshness.** Generic LLMs returned plausible lists without emails or firmographics, and static imports went stale ([monday](https://exa.ai/customers/monday); [GTM](https://exa.ai/use-cases/gtm)).
- **Customer-specific triggers.** Commoditised signals (funding, hiring) no longer separate good prospects. Fixed enrichment fields can't capture bespoke triggers ([11x](https://exa.ai/customers/11x)).
- **Recall in weak-signal monitoring.** Keyword search missed niche forums that lacked legal terms. "DIY stacks that re-rank Bing or Google results" lacked context-rich recall ([WhyHow](https://exa.ai/customers/whyhow)).
- **Multi-hop and recency.** Revolut's evaluation criteria were multi-hop retrieval, semantic context and recency ([Revolut](https://exa.ai/customers/revolut)).
- **Beating native model search.** HubSpot found Exa better than "the native model search experience" ([HubSpot](https://exa.ai/customers/hubspot)).

### (d) Benchmarks (vendor-reported)
- Homepage, Exa 3.0 vs Perplexity, Brave and Parallel: BrowseComp 91.8, DeepSearchQA 88.2, WideSearch 56.1, WebCode 85.5, FinSearchComp 71.4, ATLAS 44.5, Company FindAll 15.4, People FindAll 7.6 ([exa.ai](https://exa.ai)). A third-party review notes the page gives no dataset sizes or scoring rules for FindAll ([explainx](https://explainx.ai/blog/exa-3-0-search-api-lite-auto-pricing-benchmarks-claimed-vs-verified-2026)).
- Exa Agent: WideSearch Row-F1 against cost. A row counts only if the entity and all enrichment columns are correct. The English split is 100 tasks with 3–14 columns each ([launch](https://exa.ai/blog/exa-agent)).
- Company Search Benchmark (~800 queries, open-sourced) ([blog](https://exa.ai/blog/company-search-benchmarks)):
  - Retrieval queries: "fintech companies in Switzerland", "Israeli security companies founded after 2015", "Companies like Bell Labs".
  - RAG queries: founding year, employee count, "Has [Company] raised over $500M?"
  - It deliberately excludes famous companies so that LLM memory can't answer.
- People Search benchmark: 1,400 role-based queries such as "mid-level onboarding specialists based in San Diego", plus targeted lookups such as "VP Operations at [Co]" ([blog](https://exa.ai/blog/people-search-benchmark)).
- Earlier: SimpleQA ([api-evals](https://exa.ai/blog/api-evals), [evals at exa](https://exa.ai/blog/evals-at-exa)).

---

## 2. Parallel (parallel.ai)

Products: Search, Extract, Task (deep research and structured enrichment), FindAll (entity discovery), Monitor, plus Index, a publisher-compensation program.

### (a) Named customers
- Homepage logos: Granola, Lovable, Harvey, Notion, Pfizer, LangChain, Modal, Replit, Vercel, Rogo ([parallel.ai](https://parallel.ai)).
- Homepage testimonials:
  - Taktile: KYB checks for banks ([parallel.ai](https://parallel.ai))
  - Starbridge: government procurement
  - Gumloop: obscure companies, ambiguous names, conflicting sources
  - Poke/Interaction: Monitor for a proactive assistant
  - Bretton AI: entity research
  - Genpact, Profound, AirOps, Amp, ModelML, Convoke, Actively
- FindAll launch customers: "Fortune 100 and 500 companies in insurance, finance, and retail", plus Clay, Starbridge and Sourcegraph ([FindAll launch](https://parallel.ai/blog/introducing-findall-api.md)).

Case studies (fetched):

| Customer | Segment | API | Task |
|---|---|---|---|
| Harvey | Legal AI | Search, Extract, private index | Court rulings and regulations in civil-law countries (Brazil, Argentina, S. Korea), aiming for 60+ countries ([case](https://parallel.ai/blog/case-study-harvey.md)) |
| Rogo | IB / PE / AM (450+ institutions) | Search, Extract | Meeting prep, market monitoring, IC memos, sell-side buyer lists from PE-firm websites ([case](https://parallel.ai/blog/case-study-rogo)) |
| GC AI | In-house legal (2,200+ depts) | Search, Extract | Regulatory updates and agency guidance across jurisdictions; scheduled monitoring ([case](https://parallel.ai/blog/case-study-gc-ai)) |
| Eve | Plaintiff law (1,700+ firms) | Search, Extract | Legal, medical and VA-benefits research inside firm-approved source collections ([case](https://parallel.ai/blog/case-study-eve)) |
| Finch | Plaintiff law back office | Task | Repeatable schema-based case research ([case](https://parallel.ai/blog/case-study-finch)) |
| Starbridge | GovTech GTM | Task, Deep Research | Government staff-directory contacts, scans of 5,000+ county sites for AI adoption, grants and budgets ([case](https://parallel.ai/blog/case-study-starbridge)) |
| AcuityMD | Medtech data | Search, Extract, Task | ~574k records: health-network websites, clinic→system mapping, open/closed checks, physician fellowships ([case](https://parallel.ai/blog/case-study-acuitymd)) |
| Genpact | P&C insurance claims | Task | Like-kind-and-quality replacement product and price matching under insurer rules ([case](https://parallel.ai/blog/case-study-genpact)) |
| Opendoor | Real estate | Task (ultra) | HOA research: status, management company, Secretary of State portals, county litigation ([case](https://parallel.ai/blog/case-study-opendoor)) |
| Nooks | AI sales | Search | Current leadership, recent news, compliance posture; replaced OpenAI built-in search ([case](https://parallel.ai/blog/case-study-nooks)) |
| Day AI | AI CRM | Task | SOC2 status checks, multi-step sales narratives, brand voice ([case](https://parallel.ai/blog/case-study-day-ai)) |

Search results also list Bretton (compliance and fraud investigations), Build (geofenced real-estate alerts), AirOps, Actively, Modal and Macroscope case studies. I did not fetch these ([search index](https://parallel.ai/blog?tag=customers)).

### (b) Example queries
FindAll launch ([source](https://parallel.ai/blog/introducing-findall-api.md)):
- "Find all S&P 500 companies that cited tariffs as a key risk in their latest 10-K"
- "Find all F500 companies with a senior AI leader that joined the company in the last 6 months"
- "Find all residential roofing companies in Charlotte, NC with 10-50 employees"
- "Find all environmental lawsuits in the United States where a court ruling was reached in 2025"
- "Find all climate technology startups that have active pilot programs with Fortune 500 companies"

Monitor ([product](https://parallel.ai/products/monitor)):
- "New blog posts from competitor.com"
- "SEC filings mentioning [company]"

### (c) What ordinary search could not do (customer-stated)
- **Unindexed, non-English, JS-heavy and PDF-heavy legal sites.** "Dynamically rendered pages, deep PDF archives, and complex navigation," and domains "never been indexed by Google" ([Harvey](https://parallel.ai/blog/case-study-harvey.md)).
- **Complex government websites.** Starbridge tested OpenAI, Anthropic and Exa, and said the "depth of the crawling and coverage made a huge difference" ([Starbridge](https://parallel.ai/blog/case-study-starbridge)).
- **Hallucinated or dead URLs at scale.** A frontier model returned 5–10% broken URLs and got expensive beyond a few hundred records ([AcuityMD](https://parallel.ai/blog/case-study-acuitymd)).
- **Freshness of time-sensitive facts.** "An outdated contact name can make an outreach email fail" ([Nooks](https://parallel.ai/blog/case-study-nooks)).
- **Structured extraction with rules across hundreds of thousands of retailer sites** ([Genpact](https://parallel.ai/blog/case-study-genpact)).
- **JS-heavy sites.** This was one of Rogo's evaluation criteria ([Rogo](https://parallel.ai/blog/case-study-rogo)).
- **Source control and model-agnostic search.** Eve chose Parallel over model-native search ([Eve](https://parallel.ai/blog/case-study-eve)).
- **Proprietary data.** Index launched May 2026 with publishers (The Atlantic, Fortune, PR Newswire) and data providers (PitchBook, ZoomInfo, RocketReach, Tracxn, Enigma, Fiscal AI). Publishers are paid per agent use ([Fortune](https://fortune.com/2026/05/19/parag-agrawal-parallel-startup-pay-publishers-when-ai-agents-use-their-work/), [MarTech Series](https://martechseries.com/predictive-ai/ai-platforms-machine-learning/parallel-launches-index-a-new-model-for-compensating-content-owners/)).

### (d) Benchmarks (vendor-reported)
- [parallel.ai/benchmarks](https://parallel.ai/benchmarks) lists 21. Highlights:
  - Artificial Analysis Search Index #1
  - SimpleQA Verified 97
  - BrowseComp: Search 74, Task Ultra4x 94
  - WideSearch 57.6
  - DeepSearchQA 86
  - FinSearchComp T3 57.4
  - LitQA3, TrialQA, MedBrowseComp (FDA approvals)
  - LegalBench citation, legal hallucinations
  - Private PWS-Finance, PWS-Health and PWS-Legal sets
- FindAll: 40 multi-criteria queries; Pro recall 61% vs OpenAI Deep Research 19.5%, Exa 19.2% ([launch](https://parallel.ai/blog/introducing-findall-api.md)). A later Parallel comparison page cites a third-party NewsCatcher test where Exa Websets had higher recall than Parallel Core ([search summary of parallel.ai/articles/exa-vs-parallel-findall](https://parallel.ai/articles/exa-vs-parallel-findall.md)). The FindAll numbers are contested.

---

## 3. Tavily (tavily.com), now "Tavily by Nebius"

### (a) Named customers
- Logos: WRITER, MongoDB, JetBrains, Groq, Rox, LangChain, monday, Bell Cyber, AWS, Mastercard, IBM, Ironclad, Troutman Pepper Locke, BMO, Tide, Heidi Health, Symphony AI, Inflection AI, and others. "3M+ developers"; Databricks MCP Marketplace partner. The header reads "Tavily by Nebius" ([tavily.com](https://www.tavily.com)).
- Framework distribution (LangChain, IBM CUGA) is a major channel ([IBM CUGA story](https://tavily.com/customer-stories/IBM-CUGA)).

### (b) Tasks
- **BMO (AML).** Screening counterparty names for convictions, enforcement actions and adverse press. Volume grew from 40 calls to 129k+ calls a month ([case](https://tavily.com/customer-stories/BMO-AML)).
- **Bell Cyber (SOC).** Researching incidents across vulnerability databases, threat intel and vendor docs. Investigations dropped from 30 minutes to under 5 ([case](https://tavily.com/customer-stories/bell-cyber)).
- **Rox (revenue agents for the Global 2000).** Fresh company news per account, plus nightly and weekly change digests covering leadership, funding and launches. Runs millions of requests a day ([case](https://tavily.com/customer-stories/rox)).
- **JetBrains (Junie coding agent).** Current docs for libraries released after the model's cutoff and niche SDKs ([case](https://tavily.com/customer-stories/jetbrains)).
- **monday.com.** Agent retrieval hardening ([case](https://tavily.com/customer-stories/monday.com)).
- **Peerbound.** Description accuracy went from 20% to 100% (vendor claim) ([tavily.com](https://www.tavily.com)).

### (c) Ordinary-search gaps cited
- Stale results and cost at scale; a second provider bundled reasoning tokens ([Rox](https://tavily.com/customer-stories/rox)).
- Model hallucinated methods of new or niche libraries ([JetBrains](https://tavily.com/customer-stories/jetbrains)).
- Link-only results waste context. Model-vendor-tied search causes lock-in ([JetBrains](https://tavily.com/customer-stories/jetbrains)).
- For BMO, the pain was manual scale rather than search quality ([BMO](https://tavily.com/customer-stories/BMO-AML)).

### (d) Benchmarks
- Claims #1 on SealQA-Hard 55.7, SealQA-0 49.5 and SimpleQA 97.6 ([blog](https://tavily.com/blog/tavily-ranks-1-on-sealqa-and-simpleqa)).
- Also has a company-search benchmark with graded relevance ([tavily.com](https://www.tavily.com)).

---

## 4. "Autumn AI": disambiguation

Candidates:
1. **Autumn (autumn.ai), YC W26: "The people-intelligence company."** Research agents answer questions about people and companies over a live index it claims covers 1B+ people and 100M+ companies. Offers an API, MCP and a Task API ([YC](https://ycombinator.com/companies/autumn-ai), [autumn.ai](https://autumn.ai), [Jentic API listing](https://jentic.com/apis/autumn.ai/autumn.md)). **This is the most plausible web-research competitor.** It overlaps directly with Exa's people and company search and Websets, Parallel FindAll, and Linkup GTM.
2. **Autumn (useautumn.com), YC S25.** Open-source billing infrastructure over Stripe for AI startups ([YC](https://ycombinator.com/companies/autumn)). Not a search competitor. It may be a Linkup vendor, but not a competitor.

### Autumn AI (autumn.ai)
- **(a) Customers.**
  - Brex, Corgi, Mintlify and Concentrate AI ([autumn.ai](https://autumn.ai)).
  - YC lists Brex, Rippling and PostHog for sourcing, enrichment and identity verification ([YC](https://ycombinator.com/companies/autumn-ai)).
  - Brex case study: finding startups "the week they incorporate" by watching Delaware filings and linking each to founders, domains, LinkedIn and GitHub ([case](https://autumn.ai/customers/brex)).
  - Segments in its FAQ: sales, recruiters, investors, risk teams ([autumn.ai](https://autumn.ai)).
- **(b) Example queries** ([startup data](https://autumn.ai/verticals/startup-data), [sales](https://autumn.ai/verticals/sales-prospecting), [prompts](https://autumn.ai/resources/articles/research-prompts)):
  - "Find every Delaware C-corp incorporated in the last 14 days whose name or registered agent suggests AI infrastructure. Resolve each to its founders…"
  - "Track stealth startups whose domains went live in the last 30 days where at least one founder left Stripe, Ramp, or Brex…"
  - "Build a list of 50 mid-market companies … running Snowflake without dbt" with the data-platform owner and a verified email
  - "Find every company that lists Segment in its security trust center or subprocessor page"
  - "Which engineers have left OpenAI, Anthropic, or Google DeepMind in the last 90 days"
  - "For this list of 40 candidates, tell me who has worked with each other before"
  - "Find former founders whose company shut down or was acquired in the last 18 months"
- **(c) Claimed gaps.**
  - Static databases (ZoomInfo, Clay, Apollo) "get the rows they already have." Autumn instead runs live research over filings, registries, job posts, code and social content ([startup data](https://autumn.ai/verticals/startup-data)).
  - Its Exa comparison says a general search API leaves you to handle identity resolution, joining people to companies, and per-field evidence ([Autumn vs Exa](https://autumn.ai/resources/articles/autumn-vs-exa-people-search)).
  - The original YC launch pitched signal monitoring: "signals decay fast" ([YC launch](https://www.ycombinator.com/launches/PNL-autumn-ai-stalk-your-prospects-at-scale)).
- **(d) Benchmarks.** None published ([resources](https://autumn.ai/resources)).

---

## 5. Linkup (linkup.so), for comparison

### (a) Customers
- Logos: McKinsey, Databricks, KPMG, EY, Legora, Artisan, Blackfin, Die Bundesregierung (the German federal government) ([linkup.so](https://www.linkup.so)).
- Segments: Fortune 500, frontier labs (RL against a fixed index), government, finance, legal AI, GTM ([linkup.so](https://www.linkup.so)).
- 14 case studies ([index](https://www.linkup.so/case-studies)):
  - **Legora (legal).** Multi-hop legal research across jurisdictions with regional endpoints. Claims 2–3x more source diversity and the lowest hallucination ([case](https://www.linkup.so/case-studies/delivers-up-to-date-web-data-legal-ai)).
  - **KPMG / "leading Big 4" (professional services).** Example task: strategic analysis of a company's 2024 water policy from disclosures, ESG reports and filings. Reports +27% factual accuracy ([case](https://www.linkup.so/case-studies/built-internal-productivity-deep-research-tool)).
  - **BlackFin (fintech VC).** Qualifies thousands of weekly LinkedIn signals (is it fintech, founded when, based where), enriches ~10k Attio records, and writes a weekly news brief ([case](https://www.linkup.so/case-studies/blackfin-case-study)).
  - **Artisan (AI BDR).** Domain → business model, products and ICP; live prospect signals. Enrichment dropped from 10+ minutes to under 10 seconds ([case](https://www.linkup.so/case-studies/sales-enablement-enriched-pipeline-real-time-intent)).
  - **GitGuardian (security).** Parent, subsidiary and ownership mapping at leak-detection time to scope the "blast radius" ([case](https://www.linkup.so/case-studies/gitguardian-corporate-entity-mapping)).
  - **Middle East bank.** 120+ agents for M&A, marketing intel, prospect enrichment and macro research, limited to approved sources ([case](https://www.linkup.so/case-studies/how-a-leading-middle-east-bank-powers-ai-agents-with-linkup)).
  - **Omniscient (reputation).** Verifying flagged reputational claims across sources. Claims 3x fewer hallucinated signals ([case](https://www.linkup.so/case-studies/omniscient-reputation-monitoring)).
  - **Barebone (retail investing app).** Breaking news and recent filings that paid feeds miss, plus portfolio morning briefs ([case](https://www.linkup.so/case-studies/user-story-barebone-linkup)).
  - **Aleph Alpha (sovereign EU AI).** EU-hosted search with zero data retention ([case](https://www.linkup.so/case-studies/aleph-alpha-sovereign-search)).
  - **Polymarket/Floquer (prediction markets).** The case page has no content ([case](https://www.linkup.so/case-studies/Polymarket)).
  - Also listed: Pennylane, Boulanger, H Company, Sapiom ([index](https://www.linkup.so/case-studies)).

### (c) Gaps customers cite
- **Paywalls.** "Native LLM web search was blocked by paywalled and restricted domains" ([BlackFin](https://www.linkup.so/case-studies/blackfin-case-study)).
- **Data leakage.** Internal data must never flow out to the web ([BlackFin](https://www.linkup.so/case-studies/blackfin-case-study)).
- **Coverage of small and new companies.** Other providers fell back to generic context for these ([Artisan](https://www.linkup.so/case-studies/sales-enablement-enriched-pipeline-real-time-intent)).
- **Stale model knowledge and niche topics.** Model-only output missed recent moves and niche or local topics ([KPMG](https://www.linkup.so/case-studies/built-internal-productivity-deep-research-tool)).
- **Hallucination and instability.** Barebone saw fabricated data, slow streaming and unstable results with Perplexity and Exa ([Barebone](https://www.linkup.so/case-studies/user-story-barebone-linkup)).
- **Data residency.** Legora needed jurisdiction-level residency ([Legora](https://www.linkup.so/case-studies/delivers-up-to-date-web-data-legal-ai)). Aleph Alpha found sovereign alternatives' quality "simply too wide" a gap ([Aleph Alpha](https://www.linkup.so/case-studies/aleph-alpha-sovereign-search)).
- **Premium sources.** AFP dispatches are available through the API (Oct 2026), the first of several planned premium sources ([AFP](https://www.linkup.so/blog/linkup-afp-partnership)).
- **Point-in-time search.** A "time machine" feature searches the web as of a chosen date ([linkup.so](https://www.linkup.so)).

### (d) Benchmarks ([linkup.so/benchmarks](https://www.linkup.so/benchmarks))
- SimpleQA: Fast 94%.
- SealQA-0: Research 61% vs Parallel Ultra8x 56%, Exa Research Pro 45%.
- **GTM vertical.** Job-change freshness 74% vs Exa 14%, Parallel 11%, Perplexity 9%; also enrichment and funding accuracy.
- Legal: RedlineBench.
- FinSearchComp T2: 82.4% vs Parallel Ultra 73.1%.

---

## 6. Others (only where customer use cases are published)

- **Valyu.** Customers:
  - o11, financial AI: 3-statement models from a 10-K, IC memos citing the latest filings, buyer lists. Its pitch is that you avoid licensing feeds and ingesting filings yourself ([case](https://www.valyu.ai/blogs/case-study-how-o11-uses-valyu-as-the-data-layer-for-financial-ai-agents)).
  - Holistic AI and the UK Nuclear Decommissioning Authority (horizon scanning) ([search summary](https://www.valyu.ai/blogs/case-study-nuclear-decommissioning-authority-real-time-horizon-scanning-valyu)).
  - Benchmarks, vendor-run Oct 2025: FreshQA 79% vs Parallel 52%, Google 39%, Exa 24%; finance 73%; MedAgent 48% ([blog](https://www.valyu.ai/blogs/benchmarking-search-apis-for-ai-agents)).
  - Its docs note that "proprietary" is a route name, and premium sources need a subscription (per the same search summary).
- **You.com API.**
  - DuckDuckGo and Databricks are named API customers. Third parties also mention Harvey and Windsurf ([You.com](https://you.com/resources/you-com-the-api-layer-for-ai), [Sacra](https://sacra.com/c/you)).
  - Benchmarks: SimpleQA 77.8%, and FreshQA F1 0.44, where competitors answered "can't answer" on more than 50% ([You.com](https://you.com/resources/search-api-for-the-agentic-era)).
- **Perplexity Sonar / Agent API.**
  - Model ML (IB/PE workspace): company profiles, market maps, earnings summaries, domain-restricted to sources such as Bloomberg, and scheduled decks ([case](https://www.perplexity.ai/api-platform/case-studies/model-ml)).
  - Combinely (accounting), Lee Enterprises (local media, 7,000 articles a month), Maeil Business Newspaper, SAP Joule, Zoom AI Companion ([Combinely](https://sonar.perplexity.ai/case-studies/combinely), [Lee](https://sonar.perplexity.ai/case-studies/lee-enterprises), [SAP](https://sonar.perplexity.ai/case-studies/sap), [Zoom](https://sonar.perplexity.ai/zoom-story)).
- **Firecrawl** (crawl and extract rather than search). 17 stories ([index](https://firecrawl.dev/blog/category/customer-stories)):
  - 11x prospect research briefs
  - Replit agent docs
  - Zapier, Botpress and Answer HQ website-to-knowledge-base
  - Contentful prospect-site demos
  - Cargo GTM data layer
  - Engage Together, which uses /extract to compile anti-trafficking program data
  - This is mostly site ingestion, not hard research.
- **Bright Data.**
  - Kernel.AI (RevOps entity data): CAPTCHAs and anti-bot defences caused high scraper failure. Credit-bound search APIs ran out of credits ([case](https://brightdata.com/customer-stories/kernel-ai)).
  - The CEO claims "almost all" well-funded AI-agent companies are customers. This is marketing ([VentureBeat](https://venturebeat.com/ai/bright-data-beat-elon-musk-and-meta-in-court-now-its-100m-ai-platform-is-taking-on-big-tech)).

---

## 7. Benchmarks vendors cite, and what the questions look like

| Benchmark | Question type | Cited by |
|---|---|---|
| SimpleQA / SimpleQA Verified | Short, single-answer fact questions; near-saturated (90%+) | Linkup, Tavily, Parallel, Exa, Valyu, You.com |
| BrowseComp ([OpenAI](https://openai.com/index/browsecomp/), [arXiv](https://arxiv.org/abs/2504.12516)) | 1,266 hard-to-find facts with short, verifiable answers built from inverted constraints | Exa, Parallel |
| WideSearch ([arXiv](https://arxiv.org/abs/2508.07999)) | 200 tasks (100 EN, 100 ZH): gather many atomic facts into a table. Most agents score near 0% full success, the best ~5% | Exa, Parallel |
| DeepSearchQA ([arXiv](https://arxiv.org/abs/2601.20975)) | 900 prompts over 17 fields. Causal-chain tasks that usually need a *complete answer set*. Tests collation, dedup and entity resolution, and knowing when to stop | Exa, Parallel |
| SealQA ([arXiv](https://arxiv.org/abs/2506.01062)) | Fact questions where search results conflict, are noisy or are unhelpful (Seal-0, Seal-Hard, LongSeal) | Linkup, Tavily |
| FreshQA ([arXiv](https://arxiv.org/abs/2310.03214)) | Time-sensitive questions, including fast-changing and false-premise ones | Valyu, You.com |
| FinSearchComp ([arXiv](https://arxiv.org/abs/2509.13160)) | 635 analyst-written finance questions (T1 time-sensitive, T2 simple historical, T3 complex) with gold answers checked against SEC filings and exchange data ([Linkup description](https://www.linkup.so/benchmarks)) | Linkup, Parallel, Exa |
| FindAll (Company/People) | Multi-criteria "find all" entity lists; recall-oriented | Parallel, Exa |
| Exa Company / People Search | Long-tail company and role-based people retrieval | Exa |
| GTM freshness (Linkup) | Job-change freshness, enrichment, funding accuracy | Linkup |
| Vertical sets: MedBrowseComp, TrialQA, LitQA3, LegalBench citation, RedlineBench | Domain retrieval (FDA approvals, ClinicalTrials.gov, recent papers, legal citations) | Parallel, Linkup |

FRAMES (multi-hop over Wikipedia, [arXiv](https://arxiv.org/abs/2409.12941)) is recommended in some Exa materials ([search summary](https://exa.ai/docs/reference/evaluating-exa-search.md)), but no vendor headlines it in 2026.

---

## 8. Synthesis: hard research task types, ranked

Ranking combines (1) how many paying customers publicly describe the task and (2) how clearly a plain Google/Bing-style top-10 search agent fails at it.

1. **Exhaustive "find all" list-building with multi-criteria filters**
   - Examples: "Find all S&P 500 companies that cited tariffs as a key risk in their latest 10-K" ([Parallel](https://parallel.ai/blog/introducing-findall-api.md)). "Every seed round announced this quarter in fintech infrastructure, with lead investor, size and founders, citing each cell" ([Autumn](https://autumn.ai/verticals/startup-data)).
   - Segment: sales/GTM (11x, monday, Clay), VCs (BlackFin), market mapping (Obvious), insurance, finance and retail Fortune 500.
   - Why normal search fails: it returns ~10 ranked pages, not a recall-complete set. A full answer needs fan-out, dedup, entity resolution and per-criterion verification. WideSearch full-success rates are ~5% ([arXiv](https://arxiv.org/abs/2508.07999)).
2. **Entity enrichment at scale with per-field citations (structured tables)**
   - Examples: "For these 200 accounts: current RevOps lead, headcount, last funding round, source URL per field" ([Exa GTM](https://exa.ai/customers/monday)). "Is this clinic still open, which health system owns it, what is its official website?" ([AcuityMD](https://parallel.ai/blog/case-study-acuitymd)).
   - Segment: CRMs (HubSpot, monday), AI SDRs (Artisan, 11x), data vendors (AcuityMD), VC CRMs (BlackFin).
   - Why normal search fails: hallucinated or dead URLs (5–10%), cost beyond a few hundred rows, ambiguous names, and no schema output.
3. **Freshness-critical facts (days-old changes)**
   - Examples: "Who is the current VP Sales at [mid-market co]; did they change jobs this month?" ([Nooks](https://parallel.ai/blog/case-study-nooks), [Linkup GTM freshness](https://www.linkup.so/benchmarks)). "Why did [ticker] move 8% today?" ([Revolut](https://exa.ai/customers/revolut)).
   - Segment: sales, fintech and retail investing (Revolut, Barebone), coding agents (JetBrains).
   - Why normal search fails: index and snippet lag, stale LinkedIn and databases, and an LLM prior that overrides the snippet. Linkup claims competitors score 9–14% on job-change freshness.
4. **Pre-index early signals (things that exist in registries before they rank anywhere)**
   - Examples: "Delaware C-corps incorporated in the last 14 days with AI-infra names, resolved to founders" ([Autumn / Brex](https://autumn.ai/customers/brex)). "Early consumer complaints suggesting a latent auto defect" ([WhyHow](https://exa.ai/customers/whyhow)).
   - Segment: fintech GTM (Brex), VCs, plaintiff law.
   - Why normal search fails: the content sits in filings, forums and new domains, which are low-PageRank and not yet linked, and it needs cross-source joining.
5. **Hard-to-reach government, regulatory and court sources (often non-English, JS- or PDF-heavy)**
   - Examples: "Recent São Paulo state-court rulings on [issue]" ([Harvey](https://parallel.ai/blog/case-study-harvey.md)). "IT director and AI-adoption signals for [county], from its staff directory and budget docs" ([Starbridge](https://parallel.ai/blog/case-study-starbridge)).
   - Segment: legal AI (Harvey, Legora, GC AI), GovTech GTM, real estate (Opendoor SoS portals).
   - Why normal search fails: domains are "never indexed by Google," pages are dynamically rendered, and there are deep PDF archives.
6. **Corporate structure, KYB, AML and adverse media**
   - Examples: "Is [leaky-sideproject.io] owned by a larger group; who is the ultimate parent?" ([GitGuardian](https://www.linkup.so/case-studies/gitguardian-corporate-entity-mapping)). "Any convictions, enforcement actions or negative press for counterparty X and its directors?" ([BMO](https://tavily.com/customer-stories/BMO-AML)).
   - Segment: banks, KYB platforms (Taktile), security, compliance investigations (Bretton).
   - Why normal search fails: name collisions, registries in many languages, and results that must be complete and auditable (a missed hit is a compliance failure).
7. **Financial filings and exact figures**
   - Examples: "Segment revenue for X in FY2025 per the 10-K" (FinSearchComp-style, [Linkup](https://www.linkup.so/benchmarks)). "Build a 3-statement model from the latest 10-K" ([Valyu/o11](https://www.valyu.ai/blogs/case-study-how-o11-uses-valyu-as-the-data-layer-for-financial-ai-agents)).
   - Segment: IB/PE/AM (Rogo, Model ML, o11), Big 4, banks.
   - Why normal search fails: numbers sit in PDF and XBRL tables, period and unit precision matters, and some data is paywalled.
8. **Multi-hop / causal-chain synthesis**
   - Examples: "Macro announcement → sector reaction → why company X moved" ([Revolut](https://exa.ai/customers/revolut)). Multi-hop legal precedent chains ([Legora](https://www.linkup.so/case-studies/delivers-up-to-date-web-data-legal-ai)).
   - Segment: finance, legal, consulting.
   - Why normal search fails: one query can't retrieve all the hops, and errors compound. BrowseComp and DeepSearchQA test this.
9. **People research and identity resolution**
   - Examples: "Staff-level Bay Area infra engineers who contributed to a distributed database" ([Autumn](https://autumn.ai/resources/articles/research-prompts)). "Mid-level onboarding specialists in San Diego" ([Exa](https://exa.ai/blog/people-search-benchmark)).
   - Segment: recruiting (Mercor), sales, investors.
   - Why normal search fails: LinkedIn is gated, names are ambiguous, and profiles are fragmented across GitHub, X and personal sites.
10. **Continuous monitoring and change detection**
    - Examples: "Alert when any of my 500 accounts announces funding or a new CRO" ([HubSpot](https://exa.ai/customers/hubspot), [Rox](https://tavily.com/customer-stories/rox)). "New SEC filings mentioning [company]" ([Parallel Monitor](https://parallel.ai/products/monitor)).
    - Segment: CRMs, consumer assistants (Poke), in-house legal (GC AI), reputation (Omniscient).
    - Why normal search fails: a one-shot query can't detect "new since last run" and doesn't deduplicate.
11. **Long-tail / niche entities that LLMs and big databases miss**
    - Examples: "Residential roofing companies in Charlotte, NC with 10–50 employees" ([Parallel](https://parallel.ai/blog/introducing-findall-api.md)). "Correct API for [library] released last month" ([JetBrains](https://tavily.com/customer-stories/jetbrains)).
    - Segment: SMB sales, coding agents, data vendors (Obvious).
    - Why normal search fails: SEO-dominated results and thin coverage, so the LLM fills gaps with generic or hallucinated content ([Artisan](https://www.linkup.so/case-studies/sales-enablement-enriched-pipeline-real-time-intent)).
12. **Claim verification under conflicting or noisy evidence**
    - Examples: "Is the reported controversy about Brand X corroborated by any authoritative outlet?" ([Omniscient](https://www.linkup.so/case-studies/omniscient-reputation-monitoring)). SealQA-style questions where top results disagree ([arXiv](https://arxiv.org/abs/2506.01062)).
    - Segment: reputation and PR, legal, finance.
    - Why normal search fails: top-ranked pages are wrong or contradictory, and agents trust the first snippet.
13. **Paywalled, licensed or premium content**
    - Examples: "What did AFP report on [event] on [date]?" ([Linkup AFP](https://www.linkup.so/blog/linkup-afp-partnership)). "Latest round and investors per PitchBook-grade data" ([Parallel Index](https://fortune.com/2026/05/19/parag-agrawal-parallel-startup-pay-publishers-when-ai-agents-use-their-work/)).
    - Segment: finance, enterprises that want controlled sources.
    - Why normal search fails: crawlers are blocked, and only syndicated copies rank ([BlackFin](https://www.linkup.so/case-studies/blackfin-case-study)).
14. **Rule-constrained live product and price matching**
    - Examples: "Like-kind replacement for '55-inch Samsung QLED (2021)' within ±15% of $X at a preferred, in-stock retailer" ([Genpact](https://parallel.ai/blog/case-study-genpact)). "Current HOA, management company and any county litigation for [address]" ([Opendoor](https://parallel.ai/blog/case-study-opendoor)).
    - Segment: insurance claims, real estate.
    - Why normal search fails: it needs live prices and stock plus business rules applied across hundreds of thousands of sites.
15. **Point-in-time (as-of-date) research**
    - Examples: "What did [company]'s site list as headcount on 2025-06-30?" ([Linkup time machine](https://www.linkup.so)). Exa's company benchmark anchors dynamic facts in time ([Exa](https://exa.ai/blog/company-search-benchmarks)).
    - Segment: quant/finance backtests, RL training labs.
    - Why normal search fails: a live index only shows "now."

**Cross-cutting non-functional requirements** that decide deals but aren't task types:
- Data residency and sovereignty ([Legora](https://www.linkup.so/case-studies/delivers-up-to-date-web-data-legal-ai), [Aleph Alpha](https://www.linkup.so/case-studies/aleph-alpha-sovereign-search), [Rogo EU endpoint](https://parallel.ai/blog/case-study-rogo))
- Zero data retention ([Eve](https://parallel.ai/blog/case-study-eve))
- Domain allow-lists ([Eve](https://parallel.ai/blog/case-study-eve), [Middle East bank](https://www.linkup.so/case-studies/how-a-leading-middle-east-bank-powers-ai-agents-with-linkup))
- Cost at millions of calls a day ([Rox](https://tavily.com/customer-stories/rox), [Nooks](https://parallel.ai/blog/case-study-nooks))

## 9. What each vendor emphasises most

- **Exa.** List-building, enrichment, and people and company search for GTM (#1, #2, #9); monitoring (#10). Headlines WideSearch, BrowseComp, DeepSearchQA and FindAll ([exa.ai](https://exa.ai), [GTM](https://exa.ai/use-cases/gtm)).
- **Parallel.** Deep research on hard and unindexed sites, especially legal, government, finance and health (#5, #7, #8); FindAll (#1); Monitor (#10); licensed premium data through Index (#13). Its benchmark wall is the broadest, including vertical sets ([benchmarks](https://parallel.ai/benchmarks)).
- **Tavily.** Freshness, speed and cost at high volume for grounding (#3), plus AML and SOC research (#6). Benchmarks: SealQA and SimpleQA ([tavily.com](https://www.tavily.com)).
- **Autumn.** Pre-index early signals (#4) and people and identity research (#9) ([autumn.ai](https://autumn.ai)).
- **Linkup.** Factual accuracy, freshness for GTM (#3), multi-hop legal (#8), sovereignty, premium sources (#13), point-in-time (#15). Benchmarks: SimpleQA, SealQA, GTM freshness, FinSearchComp ([benchmarks](https://www.linkup.so/benchmarks)).
- **Valyu.** Proprietary financial and scientific data (#7, #13) and freshness (FreshQA).

**Consensus emphasis across vendors:**
- **Wide or exhaustive entity tasks:** #1, #2 and WideSearch/FindAll are the hottest 2026 battleground; Exa, Parallel and Autumn all compete on them.
- **Freshness:** #3, emphasised by Linkup, Tavily, Valyu and You.com.
- **Finance vertical:** FinSearchComp is cited by Exa, Parallel and Linkup.

**Implication for a Linkup benchmark:** #4, #5, #6 and #12 are underserved by vendor benchmarks yet frequently cited by paying customers.
