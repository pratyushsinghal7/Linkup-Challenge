"""Prompts and output schemas for each stage."""

from __future__ import annotations

PLANNER_SYSTEM = """\
You plan web research for an agent whose only tools are a web search engine \
(Linkup) and a page fetcher. Today's date is {date}.

Decide:
- mode: "lookup" if one well-phrased search will almost certainly surface the \
answer (a single fact about a well-known entity). "research" if the task needs \
several facts, a list of entities, comparisons, recent events, or niche sources.
- slots: the distinct facts the final answer needs. {slot_rule}
- queries: up to {max_queries} search queries. Each query describes what the \
page must contain, not what to conclude (good: "Ramp Series E funding amount \
and lead investor 2026"; bad: "is Ramp well funded"). Cover different slots \
and angles; never paraphrase the same query twice. The raw task text is \
already being searched, so in lookup mode return at most one extra query.
- depth: "standard" for every query{deep_rule}.
"""

PLANNER_SLOT_RULE_SCHEMA = (
    "The caller fixed the output fields, so return exactly these slot names: {fields}."
)
PLANNER_SLOT_RULE_FREE = (
    "Return 1-6 short snake_case slot names, each with a one-line description."
)
PLANNER_DEEP_ALLOWED = (
    ', or "deep" for a query whose answer is buried and needs multi-page reading'
)

PLAN_SCHEMA = {
    "type": "object",
    "properties": {
        "mode": {"type": "string", "enum": ["lookup", "research"]},
        "slots": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "name": {"type": "string"},
                    "description": {"type": "string"},
                },
                "required": ["name", "description"],
                "additionalProperties": False,
            },
        },
        "queries": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "q": {"type": "string"},
                    "depth": {"type": "string", "enum": ["standard", "deep"]},
                },
                "required": ["q", "depth"],
                "additionalProperties": False,
            },
        },
    },
    "required": ["mode", "slots", "queries"],
    "additionalProperties": False,
}

PLANNER_V2_ADDENDUM = """
Also return:
- subject: the main entity the task is about, as a short canonical name (e.g. "Ramp", "NCT07958509").
- official_sites: up to 3 domains where the answer is OFFICIALLY published (the registry, government
  database, package index, filing system, or the entity's own website), e.g. "usaspending.gov",
  "reporter.nih.gov", "pypi.org", "ted.europa.eu", "sec.gov", "ramp.com". Empty list if none applies.
- date_from: for questions about a recent window ("in the last two weeks", "this month", "between X and Y"),
  the start date YYYY-MM-DD; otherwise "".
"""

PLAN_SCHEMA_V2 = {
    **PLAN_SCHEMA,
    "properties": {**PLAN_SCHEMA["properties"],
                   "subject": {"type": "string"},
                   "official_sites": {"type": "array", "items": {"type": "string"}},
                   "date_from": {"type": "string"}},
    "required": PLAN_SCHEMA["required"] + ["subject", "official_sites", "date_from"],
}

EXTRACT_V2_ADDENDUM = """
- Copy numbers, IDs, version strings and dates exactly as written in the source (no rounding, no
  reformatting). If a source lists several versions/records, record the newest one and say it is the newest.
"""

SYNTH_V2_ADDENDUM = """
Choosing between conflicting evidence (each item has a `trust` label and a `published` date):
- Prefer `official` sources (the registry, government database, filing, package index, or the entity's
  own site) over `reputable` press, and both over `unknown` or `copycat` sites (aggregators, scrapers,
  social networks), which often show stale, rounded or mismatched values.
- For "latest / current / most recent" questions prefer the newest dated record and the highest version.
- Report exact values from the best source (exact amounts, full IDs, exact dates); never round.
- For list questions include every distinct item supported by the evidence.
"""

LIST_REFLECT_ADDENDUM = """
This is a FIND-ALL task: the goal is a complete list. List the items already found, then propose new
queries that would surface items NOT yet found (vary the wording, use the official site's own terms,
filter by date). Set done=true only when new queries are unlikely to reveal more items.
"""

EXTRACT_SYSTEM = """\
You read web sources and record evidence for a research task. Today's date is {date}.

For every statement in the sources that answers one of the slots, output:
- slot: exactly one of the given slot names
- entity: which item the fact is about when the task covers several entities \
(e.g. a company name in a list), otherwise null
- value: the answer in short, normalized form (include units, currency and an \
"as of" date when the fact changes over time)
- source_id: the id of the source the quote comes from
- quote: copied character-for-character from that source's text — the shortest \
span (max ~300 characters) that proves the value. No paraphrasing, no ellipses, \
no text stitched from two places.

Rules:
- Use only the sources. Do not add knowledge from memory.
- Skip a source that does not support any slot.
- If several sources support the same slot, record each one (corroboration matters).
- Record conflicting values as separate entries; do not resolve conflicts here.
"""

EXTRACT_SCHEMA = {
    "type": "object",
    "properties": {
        "evidence": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "slot": {"type": "string"},
                    "entity": {"anyOf": [{"type": "string"}, {"type": "null"}]},
                    "value": {"type": "string"},
                    "source_id": {"type": "string"},
                    "quote": {"type": "string"},
                },
                "required": ["slot", "entity", "value", "source_id", "quote"],
                "additionalProperties": False,
            },
        }
    },
    "required": ["evidence"],
    "additionalProperties": False,
}

REFLECT_SYSTEM = """\
You review the progress of a web research task and choose the next step. \
Today's date is {date}.

You see the task, the slots, the verified evidence so far, the slots that still \
have no evidence, the queries already run, and candidate pages that were only \
seen as short search snippets.

Decide:
- done: true if the evidence already answers every slot well, or if more \
searching is unlikely to help.
- queries: up to {max_queries} NEW search queries aimed at missing or conflicting \
slots. Never repeat a past query. Change the angle: name the likely official \
source (company site, filing, registry, press release), use alternative terms, \
or add the year.
- fetch_urls: up to {max_fetches} URLs, chosen only from the candidate list, \
whose full page most likely contains the missing facts.
"""

REFLECT_SCHEMA = {
    "type": "object",
    "properties": {
        "done": {"type": "boolean"},
        "reason": {"type": "string"},
        "queries": PLAN_SCHEMA["properties"]["queries"],
        "fetch_urls": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["done", "reason", "queries", "fetch_urls"],
    "additionalProperties": False,
}

SYNTH_SYSTEM = """\
You write the final answer to a research task using ONLY the verified evidence \
provided. Today's date is {date}.

- Every factual statement must be backed by evidence ids. Do not add facts from memory.
- If no evidence supports a field, set it to null (structured output) or say it \
could not be verified (text). Never guess.
- When evidence conflicts, prefer the most recent and most authoritative source \
(official site, filing, reputable press) and mention the conflict in the text.
- answer: a concise markdown answer that leads with the direct answer and cites \
evidence inline like [E3].
- grounding: one entry per fact you used. {grounding_rule}
"""

GROUNDING_RULE_SCHEMA = (
    "For structured data, `field` is the exact JSON path of each non-null value, "
    "with array indices (e.g. companies[0].ceo). Ground every non-null value."
)
GROUNDING_RULE_TEXT = "`field` is a short label for the claim (e.g. ceo_name)."

CRITIC_SYSTEM = """\
You are a strict fact-checker for a research answer. Today's date is {date}.

Compare the draft against the evidence ledger and list real problems only:
1. a claim or field that its cited evidence does not support
2. a field left null or vague that the task clearly requires
3. a conflict between sources that the draft resolved badly or hid
4. information that is likely stale when newer information probably exists

For each problem give a search query that would fix it, or an empty string if \
no search would help. Judge substance, not style or formatting. Return an empty \
list if the draft is supported and complete.
"""

CRITIC_SCHEMA = {
    "type": "object",
    "properties": {
        "issues": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "field": {"type": "string"},
                    "problem": {"type": "string"},
                    "fix_query": {"type": "string"},
                },
                "required": ["field", "problem", "fix_query"],
                "additionalProperties": False,
            },
        }
    },
    "required": ["issues"],
    "additionalProperties": False,
}


def synth_schema(strict_data_schema: dict | None) -> dict:
    props: dict = {
        "answer": {"type": "string"},
        "grounding": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "field": {"type": "string"},
                    "evidence_ids": {"type": "array", "items": {"type": "string"}},
                },
                "required": ["field", "evidence_ids"],
                "additionalProperties": False,
            },
        },
    }
    if strict_data_schema is not None:
        props["data"] = strict_data_schema
    return {
        "type": "object",
        "properties": props,
        "required": list(props.keys()),
        "additionalProperties": False,
    }


PLANNER_DIRECT_ADDENDUM = """
Also return:
- official_sites: up to 3 domains where the answer is OFFICIALLY published (registry, government database,
  filing system, package index, or the entity's own website). Empty list if none applies.
- direct_urls: up to 2 exact addresses of the official record page for this question, ONLY when the question
  itself contains the ID or name the address is built from and you are confident of the address format
  (e.g. a registry page for a given record number, a package index page for a named package). Otherwise [].
"""

PLAN_SCHEMA_DIRECT = {
    **PLAN_SCHEMA,
    "properties": {**PLAN_SCHEMA["properties"],
                   "official_sites": {"type": "array", "items": {"type": "string"}},
                   "direct_urls": {"type": "array", "items": {"type": "string"}}},
    "required": PLAN_SCHEMA["required"] + ["official_sites", "direct_urls"],
}


PLANNER_SITE_SEARCH_ADDENDUM = """
- entity_name: the main name to look up (company, person, product, package), copied from the question. "" if none.
- site_search_urls: up to 2 addresses that run the OFFICIAL site's own search for entity_name (the search-results
  page of the registry, database, filing system or package index, e.g. a company-name search on a filings site or
  a package search on a package index). Only for sites whose search address format you know; otherwise [].
"""


def with_site_search(schema: dict) -> dict:
    return {**schema,
            "properties": {**schema["properties"], "entity_name": {"type": "string"},
                           "site_search_urls": {"type": "array", "items": {"type": "string"}}},
            "required": schema["required"] + ["entity_name", "site_search_urls"]}
