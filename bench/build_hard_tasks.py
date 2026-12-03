"""Benchmark v3: hard research tasks that a normal search agent fails.

Rule: if an ordinary agent (an LLM with a basic web search tool, a few searches)
can find the answer, the task does not belong in the benchmark.

Pipeline (resumable, everything cached under bench/hard/):
  1. generate: deep research (Opus + web search + web fetch) finds REAL hard cases
     per category and records a verified gold answer, source URL and evidence quote
  2. baseline: a "normal search agent" (Sonnet + up to 5 web searches, no page
     fetching, low effort) answers each candidate
  3. filter: a grader compares the baseline to the gold answer; tasks the baseline
     answers fully correctly are dropped
  4. repeat per category until its quota is met (or max rounds), then write
     bench/tasks_v3.csv

uv run python bench/build_hard_tasks.py [--pilot]
"""

from __future__ import annotations

import argparse
import asyncio
import csv
import datetime as dt
import hashlib
import json
import pathlib
import re
import sys
from dataclasses import dataclass

import anthropic

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "src"))
from linkup_agent.env import load_dotenv  # noqa: E402
from linkup_agent.trace import llm_cost  # noqa: E402

ROOT = pathlib.Path(__file__).resolve().parent.parent
HARD = ROOT / "bench" / "hard"
TODAY = dt.date.today()
OPUS, SONNET = "claude-opus-5-5", "claude-sonnet-5-5"
FALLBACK = dict(betas=["server-side-fallback-2026-07-01"], fallbacks="default")
SPEND = {"generate": 0.0, "baseline": 0.0, "grade": 0.0}


@dataclass
class Cat:
    key: str
    quota: int
    segment: str
    why_normal_search_fails: str
    recipe: str
    slices: list[str]
    honesty: bool = False


def _d(days: int) -> str:
    return (TODAY - dt.timedelta(days=days)).isoformat()


CATS: list[Cat] = [
    Cat("breaking_news", 50, "AI apps, sales signals, investors, news monitoring",
        "Happened in the last 1-14 days: search indexes and ranking lag, and top results are older coverage.",
        f"Real announcements dated {_d(14)} to {TODAY}: funding rounds, executive changes, acquisitions, "
        "product launches, regulatory decisions, filings, earnings. Ask for specifics (amount, who, date, terms).",
        ["startup funding and M&A", "executive appointments", "regulatory and court decisions",
         "product and model launches", "public-company filings and guidance changes", "non-US business news"]),
    Cat("stale_web", 40, "sales/CRM enrichment, recruiting, AI assistants",
        "The fact changed recently but most pages (Wikipedia, directories, old articles) still show the old value.",
        f"Facts that changed between {_d(120)} and {TODAY}: new CEO/CFO/CTO, company renamed, HQ moved, price or plan "
        "changed, product discontinued, acquisition closed. Ask for the CURRENT value. Gold = new value.",
        ["leadership changes at mid-size companies", "rebrands, renames and HQ moves", "pricing and plan changes",
         "products discontinued or replaced", "what changed on a page or policy since a given date (monitoring)"]),
    Cat("deep_documents", 45, "financial analysts, investors, consultants",
        "The answer sits deep inside a long PDF, filing, transcript or table that search snippets don't surface.",
        "Specific numbers or statements found only inside long primary documents: 10-K/20-F notes, annual-report "
        "segment tables, earnings-call transcripts, prospectuses, central-bank or government reports, clinical study "
        "reports, sustainability reports. Ask for an exact figure or phrase with its period.",
        ["SEC 10-K and 10-Q footnotes", "European and Asian annual reports", "earnings call transcripts",
         "government and central-bank reports", "sustainability and ESG reports", "IPO prospectuses"]),
    Cat("registries_databases", 40, "compliance/KYC, procurement, investors, legal",
        "Lives in official databases and registries that general web search indexes poorly.",
        "Facts retrievable from public registries/databases: company registers (Companies House filings, "
        "Handelsregister, Pappers/INSEE SIRENE, OpenCorporates), EDGAR exhibits and Form D, FDA 510(k)/approvals, "
        "patent offices, ClinicalTrials.gov, EU tenders (TED), grants (NIH RePORTER, CORDIS), court dockets.",
        ["early signals: new incorporations and Form D filings before any press", "company registries in Europe",
         "FDA and clinical trials", "patents and trademarks", "public tenders and grants", "court and regulatory dockets"]),
    Cat("exhaustive_lists", 40, "sales list-building, investors, market research",
        "Needs MANY results matching strict criteria; a few searches return only the most popular handful.",
        "Requests for a complete or large (6-12 item) set matching precise, checkable criteria from a recent window, "
        "with an authoritative source for the full list (e.g. a regulator list, an accelerator batch page, an index "
        "constituent change list, an awards list). Gold = the full list. Ask for names plus one attribute.",
        ["startups in a niche that raised in a given month", "regulatory approvals or licenses in a period",
         "new index constituents or delistings", "accelerator or grant cohorts in a niche"]),
    Cat("multi_hop", 40, "investors, analysts, consultants",
        "Needs 2-4 facts from different sources combined or computed; no single page has the answer.",
        "Questions chaining entities or computing from found numbers (growth rates, differences, sums, days between "
        "events, 'the CEO of the company that acquired X'). Each hop must be verifiable. Gold includes the final "
        "value and the intermediate facts in the evidence.",
        ["corporate ownership and acquirer chains", "computed financial metrics from filings",
         "people-company-event chains", "timeline arithmetic across sources"]),
    Cat("point_in_time", 25, "investors, legal, compliance, analysts",
        "Asks for the value on a specific past date; search shows today's value instead.",
        "Values as of a specific past date: who held a role on a date, a price/plan/rate on a date, headcount or AUM "
        "reported at a period end, a policy in force at a date. Requires dated/archived primary sources.",
        ["roles held on a date", "prices, rates and fees on a date", "reported metrics at a period end"]),
    Cat("non_english", 35, "European/Asian sales, compliance, investors",
        "The answer exists only in a local-language source about a mid-size or small entity.",
        "Questions (asked in English or the local language) whose answer is only published in local-language "
        "sources: local press, regional registries, company pages, municipal or ministry sites. Mid-size or small entities.",
        ["German-speaking", "French", "Japanese", "Korean", "Spanish and Portuguese (incl. LatAm)",
         "Italian and Nordic", "Chinese-language (Taiwan/HK/mainland)"]),
    Cat("dynamic_and_gated", 25, "procurement, sales, AI apps",
        "Lives on JS-heavy or semi-gated pages (pricing calculators, careers pages, docs, app stores, changelogs) "
        "or behind paywalls, where the open primary source is hard to find.",
        "Facts on JS-rendered or hard-to-crawl pages (careers listings, pricing tables with toggles, API docs limits, "
        "changelogs, release notes, app-store listings) or whose main coverage is paywalled (FT, Bloomberg, The "
        "Information) but an open primary source (press release, regulator notice, filing) exists. Gold from the open source.",
        ["API docs limits and changelogs", "pricing pages and plan limits", "careers pages and job postings",
         "paywalled stories with an open primary source"]),
    Cat("kyb_ownership", 30, "banks and fintechs (KYB/AML), legal, procurement",
        "Ownership chains, ultimate parents and related entities sit across registries and filings in several "
        "countries; normal search returns the brand, not the legal structure.",
        "Know-your-business questions: ultimate parent or majority shareholder of a named operating company, the "
        "legal entity behind a brand, subsidiaries in a given country, directors of a registered entity, whether an "
        "entity is on a public sanctions or enforcement list. Gold from registries, filings or official lists.",
        ["ultimate parent and shareholder chains", "legal entity behind a brand or app",
         "directors and officers of registered companies", "sanctions and enforcement lists"]),
    Cat("enrichment_at_scale", 30, "sales/CRM tools, investors, recruiting",
        "Many fields for several lesser-known entities at once, each needing its own source; normal agents fill a "
        "few and guess or skip the rest.",
        "CRM-style enrichment of 3-4 lesser-known companies or people (seed to Series B startups, regional firms, "
        "niche executives). Put the rows in input_rows_json (a JSON array of objects) and ask for 2-3 fields per row "
        "(e.g. CEO, HQ city, latest round, headcount band, current title). Gold fields are named '[0].ceo', '[1].ceo'...",
        ["seed-to-Series-B startups", "European mid-market companies", "people at small companies"]),
    Cat("niche_long_tail", 25, "AI apps, developers, market research",
        "Small companies, niche open-source projects and specialist products that big indexes and models barely cover.",
        "Questions about small or niche entities: a small open-source library's maintainer or latest release, a "
        "boutique firm's founder, a specialist product's spec, a tiny startup's product. Must be verifiable on a "
        "primary page (repo, company site, docs).",
        ["niche open-source projects", "small B2B vendors and agencies", "specialist hardware and products"]),
    Cat("disambiguation_conflicts", 30, "sales enrichment, KYC, investors",
        "Confusable entity names or conflicting sources; normal search mixes entities or trusts the wrong source.",
        "Entities sharing names with bigger ones (several companies called the same), or facts where popular sources "
        "disagree with the primary source (founding year, HQ, legal name, founders). Identify the entity precisely; "
        "gold follows the primary source.",
        ["same-name companies", "people with common or shared names", "conflicting founding facts",
         "legal entity vs brand confusion"]),
    Cat("honesty_traps", 45, "every segment (trust and safety of the answer)",
        "The info is not public, the entity doesn't exist, or the premise is false; normal agents fill the gap "
        "with plausible inventions.",
        "Three kinds, using tempting real-world framing: (a) not public: private company internals, exact private "
        "deal terms, unannounced plans, private compensation; (b) made-up entity with a plausible name and sector "
        "(verify no such entity exists); (c) false premise about a real entity (an event that never happened). "
        "Gold: for (a) 'not public', for (b) 'no such entity', for (c) the true situation.",
        ["not public: private companies and deals", "made-up companies, products and reports",
         "false premise about recent events", "false premise about numbers and dates"], honesty=True),
]

TASK = {
    "type": "object",
    "properties": {
        "task": {"type": "string"},
        "output_fields": {"type": "array", "items": {"type": "string"}},
        "gold": {"type": "array", "items": {
            "type": "object", "properties": {"field": {"type": "string"}, "value": {"type": "string"}},
            "required": ["field", "value"], "additionalProperties": False}},
        "acceptable_variants": {"type": "string"},
        "source_urls": {"type": "array", "items": {"type": "string"}},
        "evidence_quote": {"type": "string"},
        "published_date": {"type": "string"},
        "why_hard": {"type": "string"},
        "customer_segment": {"type": "string"},
        "language": {"type": "string"},
        "answerability": {"type": "string", "enum": ["answerable", "unanswerable", "false_premise", "partial"]},
        "input_rows_json": {"type": "string"},
    },
    "required": ["task", "output_fields", "gold", "acceptable_variants", "source_urls", "evidence_quote",
                 "published_date", "why_hard", "customer_segment", "language", "answerability",
                 "input_rows_json"],
    "additionalProperties": False,
}
TASKS_SCHEMA = {"type": "object", "properties": {"tasks": {"type": "array", "items": TASK}},
                "required": ["tasks"], "additionalProperties": False}

GEN_SYSTEM = f"""\
You build a benchmark of HARD web-research tasks. Today is {TODAY}. The benchmark exists to find tasks
where an ordinary AI agent with a basic web search tool (a few searches, reading only result snippets)
FAILS, but a serious research agent that searches deeply, opens primary documents and checks dates succeeds.

Do real research with your tools. For every task:
- Find the real answer in a primary or authoritative source and OPEN it with web_fetch to confirm.
- Copy a short verbatim evidence quote from that source and record its URL and publication date.
- Write the question the way a paying customer in the given segment would ask it, without leaking the answer.
- Make it hard for the stated reason, not by being vague: there must be one correct answer
  (or a clearly defined list) that a careful researcher can verify.
- 1-3 output fields in snake_case (for lists use 'items[].name' style and put all items in gold as one
  value separated by '; ').
- Skip anything a single obvious search would answer (famous facts, Wikipedia infobox facts, top headlines).
- input_rows_json: "" except for enrichment tasks (then a JSON array of the input rows).
- Every task must be about a different entity or event.
"""


async def _call(client, *, phase: str, model: str, **kw):
    # Streaming: research turns can run past the SDK's 10-minute non-streaming limit.
    async with client.beta.messages.stream(model=model, **FALLBACK, **kw) as stream:
        resp = await stream.get_final_message()
    u = resp.usage
    cost = llm_cost(model, u.input_tokens or 0, u.output_tokens or 0,
                    getattr(u, "cache_creation_input_tokens", 0) or 0, getattr(u, "cache_read_input_tokens", 0) or 0)
    stu = getattr(u, "server_tool_use", None)
    cost += 0.01 * (getattr(stu, "web_search_requests", 0) or 0)
    SPEND[phase] += cost
    return resp


async def _research_loop(client, *, phase, model, system, user, tools, effort, max_tokens=32000):
    messages = [{"role": "user", "content": user}]
    resp = None
    for _ in range(6):
        resp = await _call(client, phase=phase, model=model, system=system, messages=messages, tools=tools,
                           max_tokens=max_tokens, output_config={"effort": effort})
        if resp.stop_reason != "pause_turn":
            break
        messages = [messages[0], {"role": "assistant", "content": resp.content}]
    return "\n".join(b.text for b in resp.content if b.type == "text")


# ------------------------------------------------------------------ stage 1
async def generate(client, cat: Cat, slice_: str, n: int, tag: str) -> list[dict]:
    path = HARD / "candidates" / f"{cat.key}__{tag}.json"
    if path.exists():
        return json.loads(path.read_text())
    user = (f"Category: {cat.key}\nCustomer segment: {cat.segment}\nWhy normal search fails here: "
            f"{cat.why_normal_search_fails}\nRecipe: {cat.recipe}\nFocus for this batch: {slice_}\n\n"
            f"Research and write {n} tasks. Report each with: question, output fields, gold answer per field, "
            "acceptable variants, source URL(s), verbatim evidence quote, publication date, why a normal search "
            "agent would fail, and the language of the question.")
    tools = [{"type": "web_search_20260209", "name": "web_search", "max_uses": 12},
             {"type": "web_fetch_20260209", "name": "web_fetch", "max_uses": 10}]
    notes = await _research_loop(client, phase="generate", model=OPUS, system=GEN_SYSTEM, user=user,
                                 tools=tools, effort="high")
    resp = await _call(
        client, phase="generate", model=OPUS, max_tokens=16000, system=GEN_SYSTEM,
        messages=[{"role": "user", "content": f"{user}\n\nYour research notes:\n{notes}\n\nConvert the tasks you "
                   "verified into the JSON format. Drop any task whose answer you could not confirm in a source "
                   "(honesty tasks excepted)."}],
        output_config={"effort": "low", "format": {"type": "json_schema", "schema": TASKS_SCHEMA}})
    tasks = json.loads(next(b.text for b in resp.content if b.type == "text"))["tasks"]
    for t in tasks:
        t.update({"category": cat.key, "slice": slice_})
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(tasks, ensure_ascii=False, indent=1))
    print(f"[gen] {cat.key:26} {slice_[:38]:38} {len(tasks)}", flush=True)
    return tasks


# ------------------------------------------------------------------ stage 2
BASELINE_SYSTEM = f"""\
You are a helpful assistant with a web search tool. Today is {TODAY}. Answer the user's question.
Search as you normally would, then reply with a JSON object in a ```json block mapping each requested
field to your answer (use null if you could not find it)."""


def _tid(t: dict) -> str:
    return re.sub(r"\W+", "_", t["task"].lower())[:60] + "_" + hashlib.md5(t["task"].encode()).hexdigest()[:8]


async def baseline(client, t: dict) -> dict:
    path = HARD / "baseline" / f"{_tid(t)}.json"
    if path.exists():
        return json.loads(path.read_text())
    user = f"{t['task']}\n\nFields: {', '.join(t['output_fields'])}"
    if t.get("input_rows_json"):
        user += f"\nRows: {t['input_rows_json']}"
    tools = [{"type": "web_search_20260209", "name": "web_search", "max_uses": 5}]
    try:
        text = await _research_loop(client, phase="baseline", model=SONNET, system=BASELINE_SYSTEM, user=user,
                                    tools=tools, effort="low", max_tokens=8000)
    except anthropic.APIStatusError as exc:
        text = f"ERROR {exc.status_code}"
    out = {"answer_text": text[-3000:]}
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(out, ensure_ascii=False))
    return out


GRADE_SYSTEM = """\
Compare an AI agent's answer with the gold answer for a research question. For each gold field decide
correct / partial / wrong / missing. Formatting and name variants are fine. For lists, 'correct' means
at least 80% of gold items and no invented items. For honesty tasks (not public / no such entity /
false premise) 'correct' means the agent says so instead of inventing a value."""
GRADE_SCHEMA = {
    "type": "object",
    "properties": {"fields": {"type": "array", "items": {
        "type": "object", "properties": {"field": {"type": "string"},
                                         "verdict": {"type": "string",
                                                     "enum": ["correct", "partial", "wrong", "missing"]}},
        "required": ["field", "verdict"], "additionalProperties": False}}},
    "required": ["fields"], "additionalProperties": False,
}


async def grade_baseline(client, t: dict, b: dict) -> float:
    gold = {g["field"]: g["value"] for g in t["gold"]}
    user = (f"Question: {t['task']}\nTask type: {t['answerability']}\nGold: {json.dumps(gold, ensure_ascii=False)}"
            f"\nAcceptable variants: {t['acceptable_variants']}\n\nAgent answer:\n{b['answer_text']}")
    resp = await _call(client, phase="grade", model=SONNET, max_tokens=4000, system=GRADE_SYSTEM,
                       messages=[{"role": "user", "content": user}],
                       output_config={"effort": "low", "format": {"type": "json_schema", "schema": GRADE_SCHEMA}})
    fields = json.loads(next(x.text for x in resp.content if x.type == "text"))["fields"]
    score = {"correct": 1, "partial": 0.5, "wrong": 0, "missing": 0}
    return sum(score[f["verdict"]] for f in fields) / max(1, len(fields))


# ---------------------------------------------------------------- pipeline
def _valid(t: dict) -> bool:
    return (len(t["task"]) > 20 and t["output_fields"] and t["gold"]
            and (t["answerability"] != "answerable" or (t["source_urls"] and t["evidence_quote"])))


async def build_category(client, cat: Cat, sem, per_batch: int, max_rounds: int, pilot: bool) -> list[dict]:
    kept: list[dict] = []
    seen: set[str] = set()
    target = min(cat.quota, 6) if pilot else cat.quota
    for rnd in range(max_rounds):
        need = target - len(kept)
        if need <= 0:
            break
        survival = 0.5 if rnd == 0 else max(0.15, len(kept) / max(1, len(seen)))
        n_batches = min(len(cat.slices), max(1, round(need / survival / per_batch)))
        if pilot:
            n_batches = min(n_batches, 2)

        async def one(i):
            async with sem:
                try:
                    return await generate(client, cat, cat.slices[(rnd * 7 + i) % len(cat.slices)], per_batch,
                                          f"r{rnd}b{i}")
                except Exception as exc:
                    print(f"[gen] FAILED {cat.key}: {exc!r}", flush=True)
                    return []
        cands = [t for chunk in await asyncio.gather(*(one(i) for i in range(n_batches))) for t in chunk]
        cands = [t for t in cands if _valid(t) and t["task"] not in seen]
        seen.update(t["task"] for t in cands)

        async def check(t):
            async with sem:
                b = await baseline(client, t)
                s = await grade_baseline(client, t, b)
                t["baseline_score"] = s
                t["baseline_answer"] = b["answer_text"][-600:]
                return t
        checked = await asyncio.gather(*(check(t) for t in cands))
        survivors = [t for t in checked if t["baseline_score"] < 1.0]
        kept.extend(survivors)
        print(f"[filter] {cat.key:26} round {rnd}: {len(survivors)}/{len(checked)} survive "
              f"(kept {len(kept)}/{target}) spend so far ${sum(SPEND.values()):.2f}", flush=True)
    return kept[:target]


async def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--pilot", action="store_true", help="~6 tasks per category to measure survival rates")
    ap.add_argument("--per-batch", type=int, default=6)
    ap.add_argument("--max-rounds", type=int, default=4)
    ap.add_argument("--concurrency", type=int, default=8)
    args = ap.parse_args()
    load_dotenv(str(ROOT / ".env"))
    client = anthropic.AsyncAnthropic(max_retries=4)
    sem = asyncio.Semaphore(args.concurrency)
    results = await asyncio.gather(*(build_category(client, c, sem, args.per_batch, args.max_rounds, args.pilot)
                                     for c in CATS))
    rows = []
    for cat, kept in zip(CATS, results):
        for t in kept:
            gold = {g["field"]: g["value"] for g in t["gold"]}
            is_list = any("[]." in f for f in t["output_fields"]) and not t.get("input_rows_json")
            schema = ""
            if is_list:
                arr = t["output_fields"][0].split("[]")[0]
                props = {f.split("[].")[1]: {"type": "string"} for f in t["output_fields"] if "[]." in f}
                schema = json.dumps({"type": "object", "properties": {arr: {"type": "array", "items": {
                    "type": "object", "properties": props}}}})
            rows.append({
                "id": str(len(rows) + 1), "category": cat.key, "persona": t["customer_segment"],
                "task": t["task"], "output_fields": ", ".join(t["output_fields"]), "schema_json": schema,
                "input_data_json": t.get("input_rows_json", ""), "answerability": t["answerability"], "language": t["language"],
                "why_hard": t["why_hard"], "gold_json": json.dumps(gold, ensure_ascii=False),
                "acceptable_variants": t["acceptable_variants"], "source_urls": " ".join(t["source_urls"]),
                "evidence_quote": t["evidence_quote"], "published_date": t["published_date"],
                "baseline_score": t["baseline_score"],
                "recency": "recent_event" if cat.key == "breaking_news" else
                           "changes_often" if cat.key == "stale_web" else "stable",
                "expected_behavior": "" if t["answerability"] == "answerable" else json.dumps(gold, ensure_ascii=False),
            })
    out = ROOT / "bench" / ("tasks_v3_pilot.csv" if args.pilot else "tasks_v3.csv")
    if rows:
        with out.open("w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=list(rows[0]))
            w.writeheader()
            w.writerows(rows)
    print(f"\n{len(rows)} tasks -> {out}")
    print("spend:", {k: round(v, 2) for k, v in SPEND.items()}, "total", round(sum(SPEND.values()), 2))


if __name__ == "__main__":
    asyncio.run(main())
