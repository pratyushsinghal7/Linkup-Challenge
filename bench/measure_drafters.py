"""Measure how often cheap "drafts" are right (the acceptance rate α from speculative decoding).

Drafters (each produces a guess for every answer field):
  memory       Claude Haiku answers from its own knowledge, no web (null if unsure)
  linkup_one   one Linkup /search call with outputType=structured (Linkup's own one-call answer)
  search_haiku one Linkup /search (standard) + Claude Haiku reading the snippets
  record_url   if the question contains an ID, open the predictable official record page; "right" if the
               gold value appears on that page (only covers questions with an ID)

A small Haiku judge compares each drafted field with the gold answer (formatting/rounding tolerated).

uv run python bench/measure_drafters.py
"""

from __future__ import annotations

import asyncio
import csv
import datetime as dt
import json
import pathlib
import re
import statistics as st
import sys
import time
from collections import defaultdict

import anthropic
import httpx

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "bench"))
from linkup_agent import sources as S  # noqa: E402
from linkup_agent.env import load_dotenv  # noqa: E402
from linkup_agent.schema import to_strict  # noqa: E402
from linkup_agent.trace import llm_cost  # noqa: E402
from run import task_schema  # noqa: E402

OUT = ROOT / "results_drafters"
HAIKU = "claude-haiku-5-5"
TODAY = dt.date.today().isoformat()
SPEND = defaultdict(float)


def load_sets() -> list[dict]:
    tasks = []
    for r in csv.DictReader(open(ROOT / "bench" / "tasks_practice.csv")):
        if r["input_data_json"]:
            continue  # row-enrichment tasks need per-row drafting; skipped here
        tasks.append({**r, "set": "hard", "gold": json.loads(r["gold_json"])})
    for r in csv.DictReader(open(ROOT / "bench" / "tasks.csv")):
        ref = json.loads((ROOT / "results" / "reference" / f"{r['id']}.json").read_text())
        tasks.append({**r, "set": "everyday", "gold": ref.get("fields") or {},
                      "answerability": "answerable" if ref.get("answerable") is not False else "unanswerable",
                      "schema_json": ""})
    return tasks


async def haiku_json(client, system: str, user: str, schema: dict, phase: str) -> dict:
    resp = await client.messages.create(model=HAIKU, max_tokens=4000, system=system,
                                        messages=[{"role": "user", "content": user}],
                                        output_config={"effort": "low",
                                                       "format": {"type": "json_schema", "schema": schema}})
    u = resp.usage
    SPEND[phase] += llm_cost(HAIKU, u.input_tokens or 0, u.output_tokens or 0)
    return json.loads(next(b.text for b in resp.content if b.type == "text"))


# ------------------------------------------------------------------ drafters
async def d_memory(client, http, t) -> dict:
    schema = to_strict(task_schema(t))
    return await haiku_json(client, f"Today is {TODAY}. Answer from your own knowledge only. Use null for any "
                            "field you are not confident about. Never guess.", t["task"], schema, "memory")


async def d_linkup_one(client, http, t) -> dict:
    r = await http.post("/search", json={"q": t["task"], "depth": "standard", "outputType": "structured",
                                         "structuredOutputSchema": json.dumps(task_schema(t))})
    SPEND["linkup_one"] += 0.006
    r.raise_for_status()
    data = r.json()
    return data.get("data", data) if isinstance(data, dict) else {}


async def d_search_haiku(client, http, t) -> dict:
    r = await http.post("/search", json={"q": t["task"], "depth": "standard", "outputType": "searchResults",
                                         "maxResults": 10})
    SPEND["search_haiku"] += 0.005
    r.raise_for_status()
    res = [x for x in r.json().get("results", []) if x.get("type") == "text"]
    docs = "\n\n".join(f"[{x.get('url')}]\n{(x.get('content') or '')[:1500]}" for x in res)
    schema = to_strict(task_schema(t))
    return await haiku_json(client, f"Today is {TODAY}. Answer using only the search results. Use null for any "
                            "field they don't support.", f"{t['task']}\n\nSearch results:\n{docs}", schema,
                            "search_haiku")


async def d_record_url(client, http, t) -> dict | None:
    urls = S.record_urls(t["task"])
    if not urls:
        return None
    r = await http.post("/fetch", json={"url": urls[0], "renderJs": True})
    SPEND["record_url"] += 0.005
    md = r.json().get("markdown", "") if r.status_code == 200 else ""
    norm = lambda s: re.sub(r"[^a-z0-9]", "", str(s).lower())  # noqa: E731
    page = norm(md)
    return {k: (v if norm(v) and norm(v) in page else None) for k, v in t["gold"].items()}


DRAFTERS = {"memory": d_memory, "linkup_one": d_linkup_one, "search_haiku": d_search_haiku,
            "record_url": d_record_url}

JUDGE = {"type": "object", "properties": {"fields": {"type": "array", "items": {
    "type": "object", "properties": {"field": {"type": "string"},
                                     "verdict": {"type": "string", "enum": ["match", "wrong", "empty"]}},
    "required": ["field", "verdict"], "additionalProperties": False}}},
    "required": ["fields"], "additionalProperties": False}


async def judge(client, t, draft) -> dict[str, str]:
    if draft is None:
        return {}
    if t.get("answerability") in ("unanswerable", "false_premise"):
        # For honesty questions a draft is "right" only if it leaves the fields empty.
        return {k: ("match" if v in (None, "", [], {}) else "wrong") for k, v in (draft or {}).items()} or \
               {k: "match" for k in t["gold"]}
    out = await haiku_json(client, "Compare a drafted answer with the gold answer, field by field. 'match' if "
                           "the draft states the same fact (formatting, units, rounding, name variants are fine; "
                           "for lists, at least 80% of gold items and nothing invented). 'empty' if the draft "
                           "field is null/empty. Otherwise 'wrong'.",
                           f"Question: {t['task']}\nGold: {json.dumps(t['gold'], ensure_ascii=False)}\n"
                           f"Draft: {json.dumps(draft, ensure_ascii=False)[:4000]}", JUDGE, "judge")
    return {f["field"]: f["verdict"] for f in out["fields"]}


async def main() -> None:
    load_dotenv(str(ROOT / ".env"))
    import os
    client = anthropic.AsyncAnthropic(max_retries=4)
    http = httpx.AsyncClient(base_url="https://api.linkup.so/v1", timeout=90,
                             headers={"Authorization": f"Bearer {os.environ['LINKUP_API_KEY']}"})
    tasks = load_sets()
    OUT.mkdir(exist_ok=True)
    sem = asyncio.Semaphore(12)

    async def one(t, name):
        path = OUT / f"{name}__{t['set']}__{t['id']}.json"
        if path.exists():
            return json.loads(path.read_text())
        async with sem:
            t0 = time.perf_counter()
            try:
                draft = await DRAFTERS[name](client, http, t)
                err = None
            except Exception as exc:
                draft, err = None, repr(exc)[:200]
            secs = time.perf_counter() - t0
            verdicts = await judge(client, t, draft) if draft is not None else {}
        rec = {"drafter": name, "set": t["set"], "id": t["id"], "category": t["category"], "draft": draft,
               "verdicts": verdicts, "seconds": secs, "error": err, "applicable": draft is not None}
        path.write_text(json.dumps(rec, ensure_ascii=False))
        return rec

    recs = await asyncio.gather(*(one(t, n) for t in tasks for n in DRAFTERS))
    await http.aclose()

    lines = ["| Drafter | Set | Questions covered | Fields right (α) | Right when it answers | Fully right questions | Time |",
             "|---|---|---|---|---|---|---|"]
    by_cat = defaultdict(lambda: defaultdict(list))
    for name in DRAFTERS:
        for s in ("everyday", "hard"):
            rs = [r for r in recs if r["drafter"] == name and r["set"] == s]
            app = [r for r in rs if r["applicable"] and r["verdicts"]]
            v = [x for r in app for x in r["verdicts"].values()]
            if not v:
                lines.append(f"| {name} | {s} | 0/{len(rs)} | – | – | – | – |")
                continue
            alpha = sum(x == "match" for x in v) / len(v)
            prec = sum(x == "match" for x in v) / max(1, sum(x != "empty" for x in v))
            full = sum(all(x == "match" for x in r["verdicts"].values()) for r in app)
            lines.append(f"| {name} | {s} | {len(app)}/{len(rs)} | {alpha:.0%} | {prec:.0%} | {full}/{len(app)} | "
                         f"{st.median(r['seconds'] for r in app):.1f}s |")
            for r in app:
                vs = list(r["verdicts"].values())
                by_cat[(name, s)][r["category"]].append(sum(x == "match" for x in vs) / len(vs))
    cat_lines = ["", "Fields right by category (hard set):", "| Category | " + " | ".join(DRAFTERS) + " |",
                 "|---|" + "---|" * len(DRAFTERS)]
    cats = sorted({c for (n, s), d in by_cat.items() if s == "hard" for c in d})
    for c in cats:
        cat_lines.append(f"| {c} | " + " | ".join(
            f"{st.mean(by_cat[(n, 'hard')][c]):.0%}" if by_cat[(n, "hard")].get(c) else "–" for n in DRAFTERS) + " |")
    report = "\n".join(lines + cat_lines) + f"\n\nSpend: {dict((k, round(v, 3)) for k, v in SPEND.items())}\n"
    (OUT / "summary.md").write_text(report)
    print(report)


if __name__ == "__main__":
    asyncio.run(main())
