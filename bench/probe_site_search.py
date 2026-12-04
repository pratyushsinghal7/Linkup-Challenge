"""Can we use each official database's OWN search page through Linkup /fetch?

For hard practice questions whose answer lives on a known official record, build the database's own
search address from the name in the question (never the record ID), open it with Linkup /fetch in three
modes, and check whether the results page shows the record (its ID) and the answer.

The search addresses below are our best guesses at each site's public search URL format.

uv run python bench/probe_site_search.py        (about $2 of Linkup calls; results in results_probe/)
"""

from __future__ import annotations

import asyncio
import csv
import json
import os
import pathlib
import sys
from collections import defaultdict
from urllib.parse import quote, quote_plus

import httpx

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "bench"))
from linkup_agent.env import load_dotenv  # noqa: E402
from probe_linkup import gold_found, n, record_token  # noqa: E402

OUT = ROOT / "results_probe" / "site_search"
PER_CATEGORY = 8
MODES = [("standard", False), ("standard", True), ("pro", True)]

SEARCH_URL = {
    "early_signals_form_d": lambda q: f"https://www.sec.gov/cgi-bin/browse-edgar?company={quote_plus(q)}&type=D&dateb=&owner=include&count=40&action=getcompany",
    "fda_clearances": lambda q: f"https://www.accessdata.fda.gov/scripts/cdrh/cfdocs/cfpmn/pmn.cfm?start_search=1&Applicant={quote_plus(q)}&sortcolumn=dd_desc&PAGENUM=25",
    "new_clinical_trials": lambda q: f"https://clinicaltrials.gov/search?term={quote_plus(q)}",
    "federal_contracts": lambda q: f"https://www.usaspending.gov/keyword_search/{quote(q)}",
    "eu_tenders_local_language": lambda q: f"https://ted.europa.eu/en/search/result?FT={quote_plus(q)}&search-scope=ALL",
    "french_registry": lambda q: f"https://annuaire-entreprises.data.gouv.fr/rechercher?terme={quote_plus(q)}",
    "nih_grants": lambda q: f"https://reporter.nih.gov/search/results?query={quote_plus(q)}",
    "niche_software_releases": lambda q: f"https://pypi.org/search/?q={quote_plus(q)}",
    "kyb_ownership": lambda q: f"https://search.gleif.org/#/search/simpleSearch={quote(q)}&fulltextFilterId=LEIREC_FULLTEXT&currentPage=1&perPage=15&expertMode=false",
}


async def main() -> None:
    load_dotenv(str(ROOT / ".env"))
    entity = {}
    for line in open(ROOT / "bench" / "db" / "checked.jsonl"):
        r = json.loads(line)
        if r.get("entity"):
            entity[r["task"]] = r["entity"]
    by_cat = defaultdict(list)
    for t in csv.DictReader(open(ROOT / "bench" / "tasks_practice.csv")):
        if t["category"] in SEARCH_URL and t["answerability"] == "answerable" and not t["input_data_json"] \
                and t["task"] in entity and "github.com" not in t["source_urls"]:
            by_cat[t["category"]].append(t)
    tasks = [t for c in SEARCH_URL for t in by_cat[c][:PER_CATEGORY]]
    http = httpx.AsyncClient(base_url="https://api.linkup.so/v1", timeout=75,
                             headers={"Authorization": f"Bearer {os.environ['LINKUP_API_KEY']}"})
    OUT.mkdir(parents=True, exist_ok=True)
    sem = asyncio.Semaphore(6)

    async def one(t):
        path = OUT / f"{t['id']}.json"
        if path.exists():
            return json.loads(path.read_text())
        q = entity[t["task"]].split(";")[0].strip()
        url = SEARCH_URL[t["category"]](q)
        tok = n(record_token(t))
        rec = {"id": t["id"], "category": t["category"], "query": q, "url": url, "modes": []}
        async with sem:
            for mode, js in MODES:
                try:
                    r = await http.post("/fetch", json={"url": url, "mode": mode, "renderJs": js})
                    md = (r.json().get("markdown") or "") if r.status_code == 200 else ""
                    err = None if r.status_code == 200 else (r.json().get("error", {}) or {}).get("code")
                except (httpx.HTTPError, ValueError) as exc:
                    md, err = "", type(exc).__name__
                page = n(md)
                res = {"mode": mode, "js": js, "chars": len(md), "error": err, "mentions_name": n(q)[:12] in page,
                       "shows_record": bool(tok) and tok in page, "shows_answer": gold_found(t, md) == 1 if md else False}
                rec["modes"].append(res)
                if res["shows_record"] or res["shows_answer"]:
                    break
        path.write_text(json.dumps(rec, ensure_ascii=False))
        return rec

    recs = await asyncio.gather(*(one(t) for t in tasks))
    await http.aclose()
    rows = defaultdict(list)
    for r in recs:
        rows[r["category"]].append(r)
    lines = ["| Database (its own search page) | Questions | Page opens with content | Results mention the name | "
             "Results show the record | Results show the full answer | Mode that worked |", "|" + "---|" * 7]
    tot = defaultdict(int)
    for c in SEARCH_URL:
        rs = rows.get(c, [])
        if not rs:
            continue
        opened = sum(any(m["chars"] > 1500 for m in r["modes"]) for r in rs)
        named = sum(any(m["mentions_name"] for m in r["modes"]) for r in rs)
        shown = sum(any(m["shows_record"] for m in r["modes"]) for r in rs)
        ans = sum(any(m["shows_answer"] for m in r["modes"]) for r in rs)
        win = defaultdict(int)
        for r in rs:
            for m in r["modes"]:
                if m["shows_record"] or m["shows_answer"]:
                    win[f"{m['mode']}{' + JavaScript' if m['js'] else ''}"] += 1
        host = rs[0]["url"].split("/")[2]
        lines.append(f"| {host} | {len(rs)} | {opened} | {named} | {shown} | {ans} | "
                     f"{', '.join(f'{k} ({v})' for k, v in win.items()) or '–'} |")
        for k, v in (("n", len(rs)), ("opened", opened), ("named", named), ("shown", shown), ("ans", ans)):
            tot[k] += v
    lines.append(f"| **All** | {tot['n']} | {tot['opened']} | {tot['named']} | {tot['shown']} | {tot['ans']} | |")
    report = "\n".join(lines)
    (ROOT / "results_probe" / "site_search_summary.md").write_text(report + "\n")
    print(report)


if __name__ == "__main__":
    asyncio.run(main())
