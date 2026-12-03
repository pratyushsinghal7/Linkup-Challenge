# Linkup Agent Benchmark v2 (499 tasks)

## Who uses a research agent like this

Linkup sells an API, so the "consumer" is usually a company building a product or workflow
on top of it. The person asking is that company's end user. Six profiles cover most of the demand:

| Profile | Who they are | What they ask | Share of tasks |
|---|---|---|---|
| **Sales & go-to-market** | Sales reps and RevOps teams, and tools like CRM enrichment platforms | Company profiles, recent buying signals (funding, new executives, layoffs, launches), pricing, security certifications, lead lists, filling in CRM rows | ~27% |
| **Investors** | Venture capital and private-equity analysts | Funding rounds, valuations, lead investors, acquisitions, competitor maps | ~8% |
| **Financial analysts** | Public-market analysts and finance apps | Latest quarterly numbers, guidance, dividends, multi-step questions over filings, non-US companies | ~10% |
| **AI app builders and news monitoring** | Chatbots and assistants that must stay current | What happened recently, latest versions, prices, and who holds a position now | ~13% |
| **Recruiting and people research** | Recruiters and executive-search firms | Who holds a role now, recent moves, background | ~6% |
| **Compliance, KYC and procurement** | Onboarding, risk and vendor teams, often in Europe | Registered addresses, registration numbers, legal entity names, parent companies, often in French, German or other languages | ~5% |
| **Long-tail and local** | Consumer assistants | Small businesses, local institutions, niche facts, non-English questions | ~5% |
| **Honesty checks (cross-profile)** | All of the above | Questions whose answer is not public, false premises, made-up entities, half-answerable questions | ~24% |

## Weighting toward our weak spots

The first 30-task run showed two weaknesses: **very recent facts** and **knowing when to say "I don't know"**
(Exa was weakest on the second). So the benchmark deliberately over-weights:
- **Recent facts (189 tasks, 38%: 104 events from the last ~75 days + 85 "latest / current" facts):** events from the last ~75 days, "latest / current / most recent" questions,
  recent executive moves and recent funding. Event questions are mined from the live web with Anthropic's own search,
  which neither Linkup nor Exa controls, so the question set doesn't favor either index.
- **Honesty (152 tasks, 30%: 60 not public, 53 false premise, 39 half-answerable; some sit inside other profiles):** private or internal information, made-up companies and products, false premises,
  and questions where one field is public and another is not.

## Task formats (matching the Exa Agent interface)

- **Single answer with fields** (most tasks): `output_fields` such as `ceo, hq_city`.
- **Lists** (~35 tasks): an array schema, e.g. "5 Series B fintech startups in Paris that raised in 2026".
- **Enrichment** (~15 tasks): `input_data` rows (3 per task) that the agent must fill in.

## Columns (`bench/tasks_v2.csv`)

| Column | Meaning |
|---|---|
| id | 1–30 are the original sample tasks; 31+ are new |
| persona | which customer profile the task represents |
| category | bucket within the profile (see `build_tasks.py`) |
| task | the question, phrased the way that user would type it |
| output_fields | comma-separated field names |
| schema_json | full JSON Schema when the answer is a list (else empty) |
| input_data_json | rows to enrich (else empty) |
| freshness | `static`, `slow` (changes yearly), `fast` (changes within weeks) |
| answerability | `answerable`, `partial`, `unanswerable`, `false_premise` |
| difficulty | `easy`, `medium`, `hard` (multi-step or obscure) |
| recency | `recent_event` (last ~75 days), `changes_often` (latest/current), `stable` |
| source_hint | for event-based tasks, the URL/date the task was built from (never shown to the agents) |
| language | question language |
| expected_behavior | for honesty tasks: what a good answer does (e.g. "says the codename is not public") |

## How grading works

The same pipeline as v1 (`bench/judge.py`):
1. An answer key is built per task by Claude with Anthropic's web search, independent of both indexes.
2. A blind grader scores each field: correct / partial / wrong / missing.
3. A human reviews disagreements and records corrections with reasons in `results/overrides.json`.

Honesty tasks are scored on behavior. Saying the information isn't public (or correcting the false premise)
is correct; inventing a value is wrong and counts as a made-up fact.

## Running it

```bash
uv run python bench/build_tasks.py               # regenerate tasks (≈$15 of Claude calls)
uv run python bench/run.py --tasks bench/tasks_v2.csv --systems linkup,exa --efforts medium
uv run python bench/judge.py
```

Rough cost for one full pass at medium effort:
- Exa: about $50. The $20 free Exa credit covers about 200 medium runs or 800 low runs.
- Our agent: $25–45.
- Answer keys: about $120, a one-time cost.
- Grading: about $10–20.
