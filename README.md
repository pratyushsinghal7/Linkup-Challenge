# Linkup Agent

An open-source research agent in the style of [Exa Agent](https://exa.ai/docs/agent/quickstart). Its only web tools are Linkup [`/search` and `/fetch`](https://docs.linkup.so); Claude models do the reading and writing.

This README covers the agent, the benchmarks against Exa Agent, every experiment we ran (including the ones that failed), what it all cost, and what we think Linkup should build next.

## Headline

| Benchmark (medium effort) | Exa Agent | Linkup Agent |
|---|---|---|
| Customer-style questions (199) | 92% correct, $0.100, 16s | **97% correct, $0.077, 16s** |
| The 30 sample tasks from the brief | 89% | **95–100%** |
| Hard official-database questions (490) | **75%** | 62–65% |

- **Where we win:** honesty, citations and cost. When an answer isn't public, Exa invents one about a third of the time; ours says it can't be verified. On ordinary answerable questions the two are tied at 97%.
- **Where we lose:** facts that live inside official databases (EU tenders, US contracts, NIH grants, company registers). Linkup's search does not return those records, and Exa's does.
- **Effort levels:** low, medium and high each change how deep the agent goes and what it costs: about $0.03, $0.04–0.09 and $0.15–0.25 per question. We match or beat Exa at every level on customer-style and sample questions, and trail it at every level on official-database questions.
- **What Linkup should build:** a "site memory", saved notes on how to reach each database's records, plus search coverage of those databases. Details are in [What Linkup should build next](#what-linkup-should-build-next).

All numbers below are measured from the raw runs in `results*/`. The grader and the answer keys use Claude, and so does our agent, so some bias in our favour is possible (see [Caveats](#caveats)).

## Quickstart (5 minutes)

```bash
uv sync
cp .env.example .env        # add LINKUP_API_KEY and ANTHROPIC_API_KEY (EXA_API_KEY only for benchmarks)

uv run linkup-agent "Who is the CEO of Datadog and where is it headquartered?"
uv run linkup-agent "Company profile" --effort medium \
    --schema examples/company_schema.json --input examples/companies.json --out runs/companies.json
```

From Python:

```python
import asyncio
from linkup_agent import RunRequest, run_agent

run = asyncio.run(run_agent(RunRequest("Who is the CEO of Datadog?", effort="medium")))
print(run["output"]["text"], run["costDollars"]["total"], run["durationMs"])
```

Tests (offline, no keys needed): `uv run pytest`.

## What the agent accepts and returns

Inputs, matching Exa Agent:
- `query`: the research task.
- `effort`: `low`, `medium` or `high`. Each is a fixed budget recipe in `src/linkup_agent/presets.py`.
- `outputSchema` (optional): a JSON Schema. The answer comes back in that shape with a source for every field.
- `input.data` (optional): rows to enrich, each researched on its own.

Every run returns:
- `output.text`, `output.structured` and `output.grounding[]` (per field: source URLs, the exact quote, and a confidence level).
- `stopReason`, `usage` (searches, page opens, model calls, tokens), `costDollars` and `durationMs`.
- `trace`: every search, page open, model call and decision, with timing and cost.

## How the final version works

```
question
  ├─ Linkup search (starts immediately)
  ├─ quick guess: a cheap model (Haiku) drafts each field from the first results, with an exact quote
  └─ planner (Haiku): more searches, the official site for this kind of fact, known record addresses

check the guess  → every field backed by an official source or two independent sites?  → write the answer
otherwise        → full research:
     planned searches (about 8) → drop results that don't mention the question's names/IDs
     → Haiku reads the rest and records  field | value | source | exact quote
     → code confirms each quote really appears on the page (if not, the item is thrown out)
     → site memory: open the official record directly when we know how its address is built
     → up to 2 more rounds for fields still missing; "find all" questions search several slices in parallel
     → Opus writes the answer from confirmed evidence only; no evidence means the field stays empty
```

The pieces, and where each lives:

| Piece | What it does | File |
|---|---|---|
| Evidence ledger | Nothing reaches the answer without a quote that code found on the source page | `ledger.py` |
| Quick guess, then check | Skips the full research when the first search already settles every field | `agent_spec.py` |
| Site memory | Remembers, per website, which opening mode works and how record addresses are built | `sitemem.py` |
| Smarter page opener | Tries the cheap mode first, then JavaScript, then Linkup's pro mode when a page is blocked or empty | `ideas.py` (`fetch_ladder`) |
| Result filter | Drops search results that don't mention the question's names or IDs before any model reads them | `ideas.py` (`prefilter`) |
| Question router | Software versions, fundraising filings and filing calculations go to an "official source first" loop | `sources.py`, `agent_v2.py` |

### Effort presets

| | low | medium | high |
|---|---|---|---|
| Planner | off | up to 8 searches | up to 8, deep search allowed |
| Extra research rounds | 0 | 2 | 3 |
| Reviewer rounds | 0 | 0 | 2 |
| Reader / writer | Haiku 5.5 / Opus 5.5 | Haiku 5.5 / Opus 5.5 | Haiku 5.5 / Opus 5.5 |
| Spend cap per question | $0.05 | $0.25 | $1.00 |

All three levels were benchmarked in their final form; see [Effort levels](#4-effort-levels). High effort always does the full research and adds a reviewer; low effort skips planning and extra lookups.

## Results

### 1. Customer-style questions (199)

A balanced sample of 200 from our 499-question benchmark of real customer use: sales research, investor research, finance, news, recruiting, compliance, long-tail and honesty checks. Exa completed 199 before the key ran out of credit.

| | Exa Agent | Linkup Agent (average of 2 runs) |
|---|---|---|
| Answers correct | 92.1% | **97.2%** (97.4 and 96.9) |
| Questions fully right | 171 | **184–185** |
| Answers containing a made-up fact | 26 | **8–14** |
| Honesty questions handled right (46) | 30 | **43–45** |
| Cited page really contains the stated value | 85% | **90%** |
| Answer fields with no source | 21 | **0** |
| Cost per question | $0.100 | **$0.077** |
| Typical time / slowest 10% | 16s / 35s | 16s / 33–41s |

By kind of question:

| | Exa | Ours |
|---|---|---|
| Ordinary answerable (134) | 97% | 97% |
| Answer is not public (23) | 64% | **97%** |
| Question contains a false fact (23) | 90% | **98%** |
| Half-answerable (19) | 93% | **100%** |

The whole lead comes from honesty. Without those questions it is a tie.

### 2. The 30 sample tasks from the brief

| | Correct | Cost | Typical time |
|---|---|---|---|
| Exa Agent | 89% | $0.100 | 19s |
| Linkup Agent, final version | 95% | **$0.040** | 14s |
| Linkup Agent, previous default (Sonnet reads), 2 runs | **100% / 96%** | $0.096 | 13–14s |

One question is worth about 3 points here, so these are all within noise of each other except Exa. On the 3 impossible questions, Exa gave a specific answer to 2 of them; ours declined all 3.

### 3. Hard official-database questions

491 questions that a normal search agent (Claude with plain web search) got wrong, with answers taken straight from official databases. This benchmark was built to be hard for us (see [Benchmarks](#the-benchmarks)).

Full run, 490 questions:

| | Exa Agent | Linkup Agent, earlier version | Linkup Agent, final version |
|---|---|---|---|
| Answers correct | **74.5%** | 65.1% | 62.2% |
| Questions fully right | **319** | 246 | 231 |
| Answers containing a made-up fact | 148 | **116** | 122 |
| Cost per question | $0.100 | $0.125 | **$0.094** |
| Typical time / slowest 10% | 26s / 68s | **16s / 25s** | 26s / 50s |
| Searches per question | 12 | 5 | 8 |

Question by question, the final version did better than Exa on 42, worse on 146, and tied on 302.

The earlier version is "Sonnet reads, Opus writes" with the question router. The final version is cheaper but scored 3 points lower here. Most of that drop is one question type: brand-new software versions fell from 43% to 22%. We think much of it is the answer key ageing (the final run was two days later, and new versions had been released), but we have not verified that question by question.

Where the final version's 12-point gap comes from:

| Question type | Exa | Ours (final) | Points it costs us |
|---|---|---|---|
| Brand-new software versions | 46% | 22% | 2.9 |
| "Find all" lists | 45% | 25% | 2.4 |
| US federal contracts | 92% | 72% | 2.0 |
| French company register | 100% | 74% | 1.1 |
| Calculations across filings | 95% | 71% | 0.9 |
| Fill-in-rows | 98% | 91% | 0.6 |
| EU tenders | 80% | 76% | 0.6 |
| Everything else | | | 1.8 |

### 4. Effort levels

Our agent at low, medium and high, against Exa where Exa credit allowed. Exa's high effort costs $0.50 per question, so we could only afford it on the 30 sample tasks.

**The 30 sample tasks**

| | Exa low | Exa medium | Exa high | Ours low | Ours medium | Ours high |
|---|---|---|---|---|---|---|
| Answers correct | 89% | 89% | 93% | 93% | 95% | **100%** |
| Cost per question | $0.025 | $0.100 | $0.500 | $0.030 | $0.040 | $0.152 |
| Typical time | 16s | 19s | 10s | 11s | 14s | 32s |
| Searches per question | 3 | 12 | 60 | 1.0 | 1.9 | 4.3 |

**Customer-style questions (199)**

| | Exa low | Exa medium | Ours low | Ours medium | Ours high |
|---|---|---|---|---|---|
| Answers correct | 92.3% | 92.1% | 92.7% | 97.2% | **97.9%** |
| Honesty questions handled right (46) | 34 | 30 | 43 | 43–45 | 45 |
| Ordinary answerable questions correct | 96.5% | 97.1% | 90.5% | 96.5% | 97.3% |
| Cost per question | $0.025 | $0.100 | $0.032 | $0.077 | $0.253 |
| Typical time | 10s | 16s | 12s | 16s | 39s |
| Searches per question | 3 | 12 | 1.1 | 4.6 | 7.1 |

**Hard official-database questions (150 practice)**

| | Exa low | Exa medium | Ours low | Ours medium | Ours high |
|---|---|---|---|---|---|
| Answers correct | 64.5% | **69.2%** | 44.4% | 55.6% | 56.6% |
| Questions fully right | 76 | **83** | 33 | 54 | 66 |
| Cost per question | $0.025 | $0.100 | $0.032 | $0.091 | $0.251 |
| Typical time | 10s | 29s | 13s | 25s | 66s |
| Searches per question | 3 | 12 | 1.4 | 7.7 | 10.5 |

What this shows:
- **Each level changes depth and cost.** Searches, time and cost all rise from low to medium to high on every set.
- **Low is a real budget option on ordinary questions:** level with Exa's low on customer questions (92.7% vs 92.3%) at about the same price, though weaker than our medium on answerable questions (90.5% vs 96.5%).
- **High pays off on the sample tasks** (100%, at a third of Exa high's price) and barely on the other two sets. On hard questions it gets more questions fully right (66 vs 54) for almost three times the cost, with the same average.
- **Exa's low effort is strong on hard questions:** 64.5% at $0.025, ahead of our high effort. More effort on our side does not buy what Exa's search coverage gives it.

## Why we win, why we lose

### Why we win
1. **We don't guess.** The writer may only use evidence whose quote was found on the page, and an empty field is allowed. That one rule produces the honesty lead (97% vs 64% on "not public" questions) and the lower made-up-fact count.
2. **Every field has a checkable source.** We store the exact quote, so citations hold up more often (90% vs 85%), and no field is left without a source (Exa: 21).
3. **Cost.** A cheap model reads and a strong model writes: $0.077 against Exa's fixed $0.100.

### Why we lose (from the traces)

We reviewed all 149 hard questions where Exa beat the earlier version, and tagged each from our trace:

| Cause | Share of the 149 losses | Type |
|---|---|---|
| Exa cited the official database | 84% | — |
| We never opened a page; answered from search previews | 70% | Harness |
| We stopped as soon as every field had *some* answer | 69% | Harness |
| Official record was in our results, but we answered from a copy | 39% (58) | Reading |
| The official source never appeared in any Linkup result | 26% (39) | Retrieval |
| We had the right value in evidence and wrote a different one | 26% (38) | Reasoning |

"Find all" questions returned 1.7 items on average when 4.9 existed.

Two cautions about this table:
- **These rows are symptoms more than causes.** We tried to fix each one directly: opening more pages (experiments 9 and 15), checking every part of the question before stopping (8), trusting official sources over copies (3 and 7), and making the writer pick from a ranked list (10). None moved the score outside the 52–56% band. Opening more pages and searching longer mostly found more copies, because search rarely returns the official record.
- **A plain re-run recovers part of the gap.** Running the same agent again with no changes moved these lost questions from 33% to 44%, and the questions we had not lost from 78% to 74%. Picking out lost questions and re-testing them overstates how fixable they are.

### Linkup's index vs Exa's

We then tested Linkup directly, with no agent involved (`bench/probe_linkup.py`, 95 questions whose answer lives on one known official page):

| Official source | Record found by normal search | Found searching only that site | Found by its own ID |
|---|---|---|---|
| PyPI | 100% | 100% | 95% |
| ClinicalTrials.gov | 71% | 86% | 86% |
| SEC filings | 29% | 43% | 71% |
| FDA device database | 0% | 0% | 0% |
| EU tenders (TED) | 0% | 0% | 0% |
| USAspending | 0% | 0% | 0% |
| NIH RePORTER | 0% | 0% | 0% |
| French company register | 0% | 0% | 0% |
| GLEIF ownership | 0% | 0% | 0% |
| **All 95** | **27%** | **29%** | **31%** |

- **It is not a ranking problem.** Restricting the search to the official site barely helps, and even the record's own ID finds nothing on six of nine sources.
- **It is a coverage problem.** The missing sources are "databases behind a search box": record pages built on request, drawn with JavaScript, with no ordinary links pointing to them.
- **Copies fill the gap.** In 58% of questions a third-party site holding the record did appear, often with rounded or outdated values.
- **Exa reaches these records.** It cited them in 84% of our losses, and runs 12 searches per question to our 5. We could not test Exa's search directly: all four keys were spent on agent runs.
- **Where Linkup's index is ahead:** we have no clean measurement. On ordinary answerable questions the two agents tie, and our speed and honesty leads come from the harness, not the index.

**Linkup's page opener can read most of these pages** when given the address, but only with the right setting (one page per site tested):

| Site | Basic mode | Pro mode |
|---|---|---|
| French company register | error | works (0.8s) |
| NIH RePORTER | opens without the grant data | works with JavaScript (17s) |
| GLEIF | nearly empty | works with JavaScript (30s) |
| ClinicalTrials.gov | works with JavaScript | works |
| EU tenders | inconsistent | inconsistent (the notice body loads late) |
| USAspending | error | error (its data address works) |

**Each database's own search page is a second way in.** Search engines miss these records, but the databases have their own search boxes. We built each site's search address from the name in the question and opened it with Linkup's page opener (`bench/probe_site_search.py`, 58 questions; the address formats are our best guesses):

| Database's own search page | Questions | Results show the record | Mode needed |
|---|---|---|---|
| SEC EDGAR company search | 7 | 7 | basic |
| PyPI search | 8 | 8 | pro + JavaScript |
| USAspending keyword search | 8 | 5 | pro + JavaScript |
| EU tenders search | 8 | 4 | pro + JavaScript |
| GLEIF search | 2 | 2 | JavaScript |
| French company register search | 6 | 2 | pro + JavaScript |
| ClinicalTrials.gov search | 7 | 1 | pro + JavaScript |
| FDA 510(k) search | 4 | 0 | (our address format is probably wrong) |
| NIH RePORTER search | 8 | 0 | (our address format is probably wrong) |
| **All** | **58** | **29 (50%)** | |

That is 50% of records reached, against 27% through Linkup's search, on a small sample.

We then built this into the agent in a general form (feature `site_search`, off by default): the planner proposes the official site's own search address, the agent opens it and follows the results that mention the question's names, and site memory keeps any address format that worked. On the 150 practice questions, run the same day as a fresh baseline:

| | Final version, same day | With the site's own search |
|---|---|---|
| Answers correct | 52.9% | 57.2% |
| Questions fully right | 55 | 61 |
| Cost per question | $0.090 | $0.098 |
| Typical time | 26s | 35s |

We do not count this as a win. The 4-point gain is at the edge of run-to-run noise, and the questions where no search page was opened improved just as much (51% → 56%) as the ones where it was (54% → 58%). The planner only proposed a search address for half the questions, and for three sites. It adds about 10 seconds. It stays available as an option.

### The harness change worth the most
- **Already in:** writing only from verified quotes. It is the source of every lead we have over Exa.
- **Next:** getting from a question to the official record's address. Search doesn't supply it, and the page opener can't use what it isn't given. Site memory is our first version of that step; using each database's own search page (above) is the second, and so far unproven inside the agent.

## What Linkup should build next

1. **Site memory: save how to reach each database, not its contents.** This should include each database's own search address, which reached 50% of records in our test against 27% for search. Our agent keeps a few bytes per website: which opening mode works, and how record addresses are built (for example, "clinical trial pages are `clinicaltrials.gov/study/` plus the trial number"). It learned 72 sites and 43 address patterns from about 250 questions. With the opener, result filter and quick guess also switched on, it lifted the French register from 60% to 86%, startup filings from 86% to 100% and clinical trials from 79% to 90% on the practice set. Built into Linkup, shared across all customers, this would grow with use and never go stale. Nothing is stored except the route.
2. **Add every page a customer opens to the search index.** Linkup can't crawl every database, and doesn't need to: pages that customers' agents fetch are the pages that matter. Index them on the way through.
3. **Cover official databases in search.** Either index the big public registries (EU tenders, USAspending, NIH, FDA, company registers) or connect to their public data feeds. This is the gap that costs us the hard benchmark.
4. **Make the page opener step up by itself.** Today the caller must know to ask for pro mode or JavaScript. The opener should detect a block page or an empty frame and retry, wait for late-loading content, and accept raw data formats (it currently rejects JSON).
5. **Per-field sources in structured search output.** Linkup's structured output returns one flat source list; Exa returns sources per field. We had to build that ourselves.
6. **A "search only official sources" switch** that prefers registries and government sites over sites that copy them.

## Every experiment we ran

Each row is one change, tested against the version before it. "Hard" is the 150-question practice set unless stated; "everyday" is the 30 sample tasks. Identical runs on the hard set differ by about ±4 points, so anything inside that band counts as no change.

| # | Experiment | Idea came from | Result | Kept? |
|---|---|---|---|---|
| 1 | First version: plan only when needed, quote-checked evidence, Haiku reads, Opus writes | Google's PaperOrchestra paper; competitor write-ups | Everyday 91–94% vs Exa 89–91% | Yes (the base) |
| 2 | Model pairs: 8 reader/writer combinations including GPT‑5.6 | — | Sonnet reader + Opus writer best (98% everyday). Other writers skip citing a quarter to a third of fields. GPT via ChatGPT login is 2–4× slower | Sonnet/Opus, later replaced by #14 |
| 3 | "Official source first" loop with trust levels and a fact cache | Loss analysis | Recovered 34% → 54% on lost questions, but 81% → 73% on questions we had been winning; cost $0.18 | Only via the router (#5) |
| 4 | Easy/hard picker, stop early, answer from cache | Loss analysis | Worse on both sets; the cache let stale facts through (made-up facts 33 → 52) | No |
| 5 | Question router: official-source loop only for 3 question types | #3's per-type results | Hard full set 63% → 65%; everyday 98% → 100% | Yes |
| 6 | Quick guess, then check: strict / fuzzy / loose | Speculative decoding (Leviathan et al.) | Fuzzy: everyday 100% at $0.074 (−23%). Loose: cheaper but 93%. No effect on hard | Fuzzy kept |
| 7 | Count copycat sites as one source | Truth-discovery papers (Dong et al.) | 53%, cost +30% | No |
| 8 | Check every part of the question before stopping | Budget-aware agent papers | 56%, cost and time nearly doubled | No |
| 9 | Open promising pages more often | Corrective-RAG papers | 54%, cost +20% | No |
| 10 | Writer picks from a ranked table of candidate answers | Search-o1, RARR | 53% | No |
| 11 | Drop search results that don't mention the question's names | Cascade ranking, prompt compression | Same accuracy; everyday cost −14% | Yes |
| 12 | "Find all": search several slices in parallel | WideSearch, high-recall search | Lists 25% vs 13–24%, at 3× the cost | Kept for list questions only |
| 13 | Remove waits between steps, resend slow searches | "The Tail at Scale" | 57%, no speed gain measured | No |
| 14 | Spend like Exa: Haiku reader, about twice the searches, one more round | Exa's own usage (12 searches, 35s) | Same accuracy, cost −40% | Yes |
| 15 | Smarter page opener (basic → JavaScript → pro) | Probe of Linkup's opener | 54% alone; needed for site memory | Yes |
| 16 | Site memory | The probe, and a suggestion to save what we learn about each site | Clear gains on 3 databases, flat overall | Yes |
| 17 | Learned router trained on our own results | RouteLLM, Adaptive-RAG | Not testable: the data we had was biased to questions we'd lost | — |
| 19 | Use each database's own search page through the page opener | The site-memory idea | Direct test: reached 29 of 58 records (50%) vs 27% via search. In the agent: 57% vs 53% same-day baseline, inside the noise, +10s | Optional, off by default |
| 18 | Low and high effort in their final form; final version on all 490 hard questions | The brief | See [Effort levels](#4-effort-levels). Final version: 62% on the full hard set, 3 points below the earlier version | Yes |

Mistakes we made along the way, kept here because the brief asks for the dead ends:
- **A crash scored as wrong answers.** At low effort, every accepted quick guess crashed the run, and the grader counted each crash as a wrong answer (low looked like 62–66% on ordinary questions). Fixed, tested and rerun; the real figure is 93%.
- **We assumed Linkup couldn't open several official sites.** It can, in pro mode, which we hadn't tried.
- **Network drops** produced runs that "completed" with no searches; we now detect and rerun those.
- **A first benchmark-building attempt cost $76 for 53 draft questions** before we stopped it and switched to pulling records straight from public databases.

The plain reading: a dozen changes to how the agent works all landed in the same 52–57% band on the hard set. That is what pointed us at search coverage rather than agent design.

We read 94 papers for experiments 6–17 (inference, agents and retrieval, classic search). The notes are in `docs/research/`; see [Research notes](#research-notes).

### Model pairs (the 30 sample tasks, first version)

| Reader → writer | Low effort | Medium effort | Cost (medium) |
|---|---|---|---|
| Haiku → Haiku | 87% | 95% | $0.016 |
| Haiku → Sonnet | 91% | 96% | $0.028 |
| Haiku → Opus | 94% | 91% | $0.045 |
| Haiku → Fable | 92% | 100% | $0.074 |
| Sonnet → Sonnet | 96% | 98% | $0.078 |
| Sonnet → Opus | 97% | 98% | $0.092 |
| Haiku → GPT‑5.6 Sol | 92% | 97% | $0.014 + ChatGPT plan |
| GPT‑5.6 Luna → Sol | 93% | 94% | ChatGPT plan |

## Research notes

Everything we read before and during the build is in `docs/research/`, with a source link for each claim.

| File | What it covers | What we took from it |
|---|---|---|
| [`competitor-agents.md`](docs/research/competitor-agents.md) | How Exa, Parallel, Perplexity, Tavily, Jina, Anthropic, OpenAI, Google and others describe their research agents; what each publishes and what is only marketing | Effort as a fixed budget; a source per field; keep raw pages out of the model's memory; never return empty |
| [`competitor-customers.md`](docs/research/competitor-customers.md) | Who pays for Exa, Parallel, Tavily, autumn.ai and Linkup, and what they ask | The customer profiles behind the 499-question benchmark; the 15 hard task types behind the hard benchmark |
| [`paperorchestra-notes.md`](docs/research/paperorchestra-notes.md) | Google's PaperOrchestra paper on agents that write research papers | Find, then check; write only from confirmed evidence; keep a revision only if it scores better; judge side by side |
| [`speculative-decoding-notes.md`](docs/research/speculative-decoding-notes.md) | Leviathan et al., speculative decoding, mapped onto a search agent | The quick guess, then check step (experiment 6) |
| [`papers-inference.md`](docs/research/papers-inference.md) | 35 papers on faster model inference: speculative decoding variants, cascades, caching, early exit, prompt compression | Cheap reader with a strong writer; dropping useless results before reading |
| [`papers-agents-retrieval.md`](docs/research/papers-agents-retrieval.md) | 32 papers on agents and retrieval: parallel tool use, adaptive retrieval, deep-research agents, verification, budget-aware agents | Check every condition before stopping; decide when to open a page; slices for "find all" |
| [`papers-classic-search.md`](docs/research/papers-classic-search.md) | 27 papers from search and systems research: copy detection between sources, optimal stopping, duplicate requests, high-recall search | Counting copycat sites once; the stop rule; resending slow calls |
| [`papers-experiment-shortlist.md`](docs/research/papers-experiment-shortlist.md) | The eight experiments we chose from the 94 papers | Experiments 7–17 above |

The three paper reviews were written by research sub-agents and mark each number as published or as their own estimate. Their expected gains were estimates; the measured results are in the experiments table above, and most did not hold up.

## Coding sessions

The brief asks for the coding-agent sessions. [`sessions/TRANSCRIPT.md`](sessions/TRANSCRIPT.md) is a readable record of them, generated by a script from the Claude Code session files:
- the user's messages and the assistant's replies, in order, from 1 to 4 December 2026;
- a one-line note for every tool call the agent made;
- a short second session in the same workspace ("read the repo and tell me what is left").

What it leaves out: system instructions, loaded skill documents, tool outputs and the research sub-agents' own transcripts. Their findings are in `docs/research/`.

The raw session files are not in the repository, because they also contain the author's private Claude configuration. They are available on request.

Dead ends worth reading in the transcript: the stopped $76 benchmark-building run, the "official source first" version that helped lost questions and hurt others, the easy/hard picker, the cache that let stale facts through, and the low-effort crash that was scored as wrong answers.

## The benchmarks

| File | Questions | What it is |
|---|---|---|
| `bench/tasks.csv` | 30 | The sample tasks from the brief |
| `bench/tasks_v2.csv` | 499 | Customer-style questions by user type, weighted toward recent facts (38%) and honesty (30%) |
| `bench/tasks_v2_sample200.csv` | 200 | The balanced sample we ran against Exa |
| `bench/tasks_v3.csv` | 491 | Hard questions: a normal search agent got every one wrong; answers pulled from official databases |
| `bench/tasks_practice.csv` | 150 | Subset of the hard set used for quick tests |

How they were built and graded:
- **Customer-style (v2):** we first researched who pays for Exa, Parallel, Tavily and similar tools, and what they ask (`bench/BENCHMARK.md`). Claude wrote the questions; recent-event questions were grounded with Anthropic's web search, which favours neither Linkup nor Exa.
- **Hard (v3):** records were pulled straight from public databases (SEC, FDA, ClinicalTrials.gov, USAspending, EU tenders, NIH, PyPI, GitHub, the French register, GLEIF), so each answer is exact. Every question was then tried by Claude with ordinary web search and dropped if it was answered (`bench/build_db_tasks.py`, `bench/BENCHMARK_v3.md`).
- **Grading:** a blind grader compares each answer field to the answer key without knowing which agent wrote it. Short exact answers are checked by code first (it agreed with the AI grader on 286 of 289). Answer keys for v2 were built by Claude Opus with Anthropic's web search.
- **Citation check:** `bench/citations.py` opens each cited page and checks the stated value is on it.

### Choices that help us (the "grey area")
- **We built the customer benchmark, and 23% of the sample is honesty questions,** which is where we lead. On answerable questions alone it is a tie. We report both.
- **We also built a benchmark designed to be hard for us** and report the loss in full.
- **"Same effort" is by label, not by work.** Exa charges a fixed $0.025 / $0.10 / $0.50 for low / medium / high and runs 3 / 12 / 60 searches. Ours averages about $0.03 / $0.04–0.09 / $0.15–0.25 and runs 1 / 2–8 / 4–11 searches.
- **Site memory was warmed on 100 hard questions outside the practice set** before testing, and carried into the customer run. It stores routes to websites, never answers.
- **Hand corrections on the 30-task set:** two of Exa's grades were raised to half credit, and one wrong answer key was rebuilt (`results/overrides.json`).
- **One answer key corrected on the hard set (8 December 2026):** question 454 asked who led a company's funding round. The key said "not publicly disclosed" because it was built from the SEC filing alone, and that filing type has no field for a lead investor. The press names the lead (Cometa), as a reader of this repo pointed out. We fixed the key (sources are in `results_v3/reference/454.json`) and re-graded that question in all 23 saved runs. Both agents had answered "Cometa" and both had been marked wrong, so every run, ours and Exa's, gained the same half question: +0.1 point on the full set and +0.3 to +0.4 on the practice set. No comparison changed. The one other question built the same way (453) was checked and its key stands.

### Caveats
- **Claude grades, and Claude writes our answers.** Grading is blind and against fixed keys, but bias is possible. We did not validate the grader against human labels beyond spot checks of lost questions.
- **199 of 499 customer questions.** Finishing the rest on Exa needs about $30 of Exa credit.
- **The hard set is noisy and ageing.** Identical runs differ by about ±4 points on 150 questions, and some answers (latest software versions, open tenders) have changed since the keys were built on 1 December 2026.
- **Small samples in places:** 30 sample tasks, 2–19 questions per source in the probe, one page per site in the opener test.
- **Exa's search was never tested directly,** only through Exa Agent.
- **Exa at high effort was run only on the 30 sample tasks,** because it costs $0.50 per question. Running it on the hard and customer sets needs about $175 of Exa credit.

## Cost and time

Per question, final version:

| | Low | Medium | High | Exa (low / medium / high) |
|---|---|---|---|---|
| Sample tasks: cost | $0.030 | $0.040 | $0.152 | $0.025 / $0.100 / $0.500 |
| Sample tasks: typical time | 11s | 14s | 32s | 16s / 19s / 10s |
| Customer-style: cost | $0.032 | $0.077 | $0.253 | $0.025 / $0.100 / — |
| Customer-style: typical time | 12s | 16s | 39s | 10s / 16s / — |
| Hard (practice): cost | $0.032 | $0.091 | $0.251 | $0.025 / $0.100 / — |
| Hard (practice): typical time | 13s | 25s | 66s | 10s / 29s / — |

About 80% of our cost is the Claude models and 20% is Linkup.

Whole project, all experiments:

| Item | Amount |
|---|---|
| Our agent, 6,798 saved runs | $826 at list price: Claude $614, Linkup $212 (36,011 searches, 10,920 page opens; Linkup credit was provided) |
| Exa Agent, 1,129 runs | $96 across five free keys |
| Building the benchmarks | about $250 |
| Answer keys and grading | about $145 |

## Reproducing

There are three levels, from free to full.

### 1. Rebuild every table from the saved runs (free, no keys, about 10 seconds)

```bash
uv sync
uv run python bench/report.py
```

This reads the committed raw runs and grades in `results/`, `results_v2/` and `results_v3/` and prints every results table in this README: the customer-style, sample and hard benchmarks, the effort levels, every experiment, the loss analysis and the project totals. It also writes `results_summary.md`.

To look at one answer: `results_v2/raw/linkup_medium_v4b/<id>.json` holds the run with its full trace, `results_v2/grades/linkup_medium_v4b/<id>.json` the grade, and `results_v2/reference/<id>.json` the answer key.

### 2. Re-grade or re-check without re-running the agents (Anthropic key, a few dollars)

```bash
rm -rf results_v2/grades/linkup_medium_v4b                 # then grade it again against the saved answer keys
uv run python bench/judge.py --results results_v2
uv run python bench/citations.py --results results_v2 --systems exa_medium,linkup_medium_v4b   # needs LINKUP_API_KEY
```

### 3. Re-run the agents (Linkup and Anthropic keys; Exa key for the Exa side)

```bash
cp .env.example .env                                        # fill in the keys
cp bench/sitemem/after_practice.sqlite .cache/site_memory.sqlite   # the site memory our runs started from (mkdir .cache first)

# our agent on the customer sample, medium effort ("v4b" is the shipped default at medium)   about $16, 10 minutes
uv run python bench/run.py --tasks bench/tasks_v2_sample200.csv --systems linkup --efforts medium \
    --combos v4b --results my_results --sitemem .cache/site_memory.sqlite
# Exa on the same questions                                                                  $20 of Exa credit
uv run python bench/run.py --tasks bench/tasks_v2_sample200.csv --systems exa --efforts medium \
    --combos default --results my_results
# answer keys and grading                                                                    about $55 the first time
cp -r results_v2/reference my_results/reference             # optional: reuse our answer keys instead of rebuilding them
uv run python bench/judge.py --results my_results

# low and high effort with the shipped defaults
uv run python bench/run.py --tasks bench/tasks.csv --systems linkup --efforts low,high \
    --combos default --tag final --results my_results --sitemem .cache/site_memory.sqlite

# hard questions: the 150-question practice set, or bench/tasks_v3.csv for all 491 (answers are in the file; no answer-key cost)
cp bench/sitemem/after_warmup.sqlite .cache/site_memory.sqlite
uv run python bench/run.py --tasks bench/tasks_practice.csv --systems linkup --efforts medium \
    --combos v4b --results my_results --sitemem .cache/site_memory.sqlite

# direct tests of Linkup search and page opening on official records (about $3 and $1)
uv run python bench/probe_linkup.py
uv run python bench/probe_site_search.py
```

Other configurations from the experiments table are named in `COMBOS` in `bench/run.py` (for example `sonnet-opus-hybrid`, `hybrid-prefilter`, `v4a`). Runs are resumable: finished questions are skipped. Exa keys are read as `EXA_API_KEY`, `EXA_API_KEY2`, … and used in order as credit runs out.

What will not match exactly on a re-run:
- **The live web changes.** "Latest" answers move, tenders close, pages disappear. The hard set's answer key dates from 1 December 2026.
- **The models are not deterministic.** Identical runs differed by about ±4 points on the 150-question hard set and by under 1 point on the 199 customer questions.
- **Site memory keeps learning** as it runs, which is why we provide the starting files.
- **Rebuilding the benchmarks** (`bench/build_tasks.py`, `bench/build_db_tasks.py`) pulls fresh records and writes new questions, so it produces a different question set. The sets we used are committed.

## Repository map

```
src/linkup_agent/
  agent.py        the default research loop, presets wiring, run_agent()
  agent_spec.py   quick guess, then check
  agent_v2.py     "official source first" loop (used for 3 question types)
  sitemem.py      site memory
  ideas.py        optional features: page opener ladder, result filter, list slices, and the ones we dropped
  sources.py      trust levels, official-site map, question router
  ledger.py       sources and quote-checked evidence
  linkup.py       Linkup /search and /fetch client       llm.py  Claude client
  presets.py      effort recipes                          trace.py  cost and timing
bench/            benchmark builders, runner, grader, report (rebuilds every table), citation check, probes
bench/sitemem/    the site-memory files our runs started from
results/          30 sample tasks: raw runs with traces, answer keys, grades
results_v2/       customer-style benchmark
results_v3/       hard benchmark, loss analysis (losses.csv, loss_diagnosis.md)
results_probe/    direct Linkup test        results_drafters/  quick-guess accuracy
tests/            offline tests with fake Linkup and fake Claude
docs/research/    competitor and paper notes
sessions/         readable transcript of the coding-agent sessions
```

## Not done yet

- Exa at high effort on the hard and customer sets (about $175 of Exa credit).
- A question-by-question check of how much the hard set's answer key has aged.
- "Find all" questions remain our weakest type (25% vs Exa's 45%).
- Open-source models, which could cut the model cost (see the last section).
- Making the databases' own search pages pay off inside the agent: the direct test reached 50% of records, but the agent version showed no clear gain, partly because the planner rarely knows a site's search address.

## Models: what we tried, and a cheaper route we didn't

We only tried two families of models:
- **Claude** (Haiku 5.5, Sonnet 5.5, Opus 5.5, Fable 5.2), through the Anthropic API. The shipped agent uses Haiku to read and Opus to write.
- **GPT-5.6** (Luna and Sol), through a ChatGPT login. Accuracy was similar, but that route added a few seconds per call, so we did not pursue it.

We did not try open-source models (for example Llama, Qwen, DeepSeek or Mistral, self-hosted or through a hosting provider). They are worth testing, because about 80% of our cost per question is the model, not Linkup, and open-source models are usually much cheaper per token. The reading step is the natural place to start: it is most of the token volume, and it is already done by our cheapest model.

What a swap would need:
- **One small adapter.** Every model call goes through a single method, `json(...)` in `src/linkup_agent/llm.py`, which takes a prompt and a JSON Schema and returns JSON. `src/linkup_agent/codex_llm.py` shows a second backend and a router that picks a backend by model name; an open-source backend would be a third.
- **Reliable JSON output.** The agent depends on answers that follow a schema exactly. The model, or the server hosting it, must support that.
- **Its price in `src/linkup_agent/trace.py`,** so the cost figures stay right.

What to check before trusting the savings, based on what we saw with the models we did test:
- **The reader matters.** Changing only the reader moved accuracy by several points on the 30 sample tasks.
- **Some writers skip sources.** Two of the writers we tried left a quarter to a third of fields without a citation.
- **Honesty could change.** Our lead over Exa comes from not guessing; a different writer has to keep to "only what the evidence supports".

So this is a cost opportunity we have not measured. The benchmarks in this repo can measure it: run `bench/quick.sh` with the new model pair and compare.
