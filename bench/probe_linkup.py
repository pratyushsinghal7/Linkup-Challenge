"""Why can't we reach the official record? A direct probe of Linkup /search and /fetch (no agent, no LLM).

For each hard practice question whose answer lives on one known official page, check five things:
  open      normal search with the question            -> is the official site / the exact record in the results?
  site      same search restricted to the official site -> is the exact record returned?
  known     search for the record's own ID on the official site -> is the page in the index at all?
  fetch     open the record page directly (plain)       -> is the answer in the page text?
  fetch_js  open it with JavaScript rendering           -> is the answer in the page text?

uv run python bench/probe_linkup.py        (~$3 of Linkup calls; results in results_probe/)
"""

from __future__ import annotations

import asyncio
import csv
import datetime as dt
import json
import os
import pathlib
import re
import sys
from collections import defaultdict
from urllib.parse import urlparse

import httpx

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
from linkup_agent.env import load_dotenv  # noqa: E402

OUT = ROOT / "results_probe"
CATS = {"early_signals_form_d", "fda_clearances", "new_clinical_trials", "federal_contracts",
        "eu_tenders_local_language", "kyb_ownership", "french_registry", "niche_software_releases", "nih_grants"}
MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
          "November", "December"]


def n(s) -> str:
    return re.sub(r"[^a-z0-9]", "", str(s).lower())


def domain(url: str) -> str:
    return urlparse(url).netloc.lower().removeprefix("www.")


def record_token(task: dict) -> str:
    url, gold, cat = task["source_urls"].split()[0], json.loads(task["gold_json"]), task["category"]
    if cat == "niche_software_releases":
        m = re.search(r"pypi\.org/project/([^/]+)", url) or re.search(r"github\.com/([^/]+/[^/]+)", url)
        return m.group(1)
    if cat == "early_signals_form_d":
        return re.search(r"/data/(\d+)/", url).group(1)  # CIK
    if cat == "kyb_ownership":
        return url.rsplit("/", 1)[-1]  # LEI
    for k in ("k_number", "nct_id", "award_id", "ted_notice_number", "siren", "project_number"):
        if k in gold:
            return gold[k]
    return url.rstrip("/").rsplit("/", 1)[-1]


def value_found(value: str, text_n: str) -> bool:
    v = str(value)
    if len(n(v)) < 3:
        return True
    if n(v) in text_n:
        return True
    m = re.fullmatch(r"(\d{4})-(\d{2})-(\d{2})", v)
    if m:
        y, mo, d = m.groups()
        mon = MONTHS[int(mo) - 1]
        variants = [f"{d}/{mo}/{y}", f"{mo}/{d}/{y}", f"{d}.{mo}.{y}", f"{mon} {int(d)}, {y}", f"{int(d)} {mon} {y}",
                    f"{mon[:3]} {int(d)}, {y}", f"{int(d)} {mon[:3]} {y}", f"{y}{mo}{d}", f"{d}-{mo}-{y}"]
        return any(n(x) in text_n for x in variants)
    digits = re.sub(r"[^\d]", "", v)
    if v.strip().startswith("$") and len(digits) >= 5:
        return digits[:-2] in text_n  # tolerate rounding of the last digits
    words = [w for w in re.findall(r"[a-z0-9]{3,}", v.lower())]
    return bool(words) and all(w in text_n for w in words)


def gold_found(task: dict, text: str) -> float:
    gold = json.loads(task["gold_json"])
    tn = n(text)
    return sum(value_found(v, tn) for v in gold.values()) / max(1, len(gold))


async def main() -> None:
    load_dotenv(str(ROOT / ".env"))
    http = httpx.AsyncClient(base_url="https://api.linkup.so/v1", timeout=90,
                             headers={"Authorization": f"Bearer {os.environ['LINKUP_API_KEY']}"})
    tasks = [r for r in csv.DictReader(open(ROOT / "bench" / "tasks_practice.csv"))
             if r["category"] in CATS and r["answerability"] == "answerable" and not r["input_data_json"]]
    OUT.mkdir(exist_ok=True)
    sem = asyncio.Semaphore(8)

    async def search(q, domains=None):
        body = {"q": q, "depth": "standard", "outputType": "searchResults", "maxResults": 10}
        if domains:
            body["includeDomains"] = domains
        for attempt in range(3):
            try:
                r = await http.post("/search", json=body)
                if r.status_code == 200:
                    return [x for x in r.json().get("results", []) if x.get("type") == "text"]
            except httpx.HTTPError:
                pass
            await asyncio.sleep(1 + attempt)
        return None

    async def fetch(url, js):
        try:
            r = await http.post("/fetch", json={"url": url, "renderJs": js})
            return (r.json().get("markdown") or "") if r.status_code == 200 else None
        except httpx.HTTPError:
            return None

    async def one(t):
        path = OUT / f"{t['id']}.json"
        if path.exists():
            return json.loads(path.read_text())
        url = t["source_urls"].split()[0]
        dom, tok = domain(url), record_token(t)
        tokn = n(tok)

        def summarize(rows):
            if rows is None:
                return {"error": True}
            on_site = [x for x in rows if domain(x.get("url", "")).endswith(dom.split(".", 1)[-1] if dom.count(".") > 1 else dom)
                       or dom in domain(x.get("url", ""))]
            rec = [x for x in on_site if tokn in n(x.get("url", "") + " " + x.get("content", ""))]
            alltext = " ".join((x.get("content") or "") for x in rows)
            return {"results": len(rows), "official_site": len(on_site), "exact_record": len(rec),
                    "answer_in_snippets": gold_found(t, alltext),
                    "answer_in_record_snippet": gold_found(t, " ".join(x.get("content") or "" for x in rec)) if rec else 0.0,
                    "copy_sites_with_record": sum(1 for x in rows if x not in on_site and tokn in n(x.get("url", "") + x.get("content", ""))),
                    "dates": [x.get("publishedAt") for x in on_site][:5]}
        async with sem:
            s_open, s_site, s_known = await asyncio.gather(search(t["task"]), search(t["task"], [dom]),
                                                           search(tok, [dom]))
            f_plain, f_js = await asyncio.gather(fetch(url, False), fetch(url, True))
        rec = {"id": t["id"], "category": t["category"], "domain": dom, "token": tok, "url": url,
               "published": t["published_date"], "open": summarize(s_open), "site": summarize(s_site),
               "known": summarize(s_known),
               "fetch": {"chars": len(f_plain or ""), "answer": gold_found(t, f_plain) if f_plain else 0.0,
                         "ok": f_plain is not None},
               "fetch_js": {"chars": len(f_js or ""), "answer": gold_found(t, f_js) if f_js else 0.0,
                            "ok": f_js is not None}}
        path.write_text(json.dumps(rec, ensure_ascii=False))
        return rec

    recs = await asyncio.gather(*(one(t) for t in tasks))
    await http.aclose()

    def pct(xs):
        xs = list(xs)
        return f"{sum(xs) / len(xs):.0%}" if xs else "–"

    rows = defaultdict(list)
    for r in recs:
        rows[r["category"]].append(r)
        rows["ALL"].append(r)
    head = ("| Where the answer lives | Qs | Official site shows up (normal search) | Exact record (normal search) | "
            "Exact record (search only that site) | Record findable by its own ID | Answer on page (plain open) | "
            "Answer on page (with JavaScript) | Answer somewhere in normal-search previews | Copycat sites holding the record |")
    lines = [head, "|" + "---|" * 10]
    for cat in sorted(rows, key=lambda c: (c == "ALL", c)):
        rs = rows[cat]
        dom = rs[0]["domain"] if cat != "ALL" else ""
        lines.append(
            f"| {cat} ({dom}) | {len(rs)} | {pct(r['open'].get('official_site', 0) > 0 for r in rs)} | "
            f"{pct(r['open'].get('exact_record', 0) > 0 for r in rs)} | {pct(r['site'].get('exact_record', 0) > 0 for r in rs)} | "
            f"{pct(r['known'].get('exact_record', 0) > 0 for r in rs)} | {pct(r['fetch']['answer'] == 1 for r in rs)} | "
            f"{pct(r['fetch_js']['answer'] == 1 for r in rs)} | {pct(r['open'].get('answer_in_snippets', 0) == 1 for r in rs)} | "
            f"{pct(r['open'].get('copy_sites_with_record', 0) > 0 for r in rs)} |")
    # freshness: is the record findable by ID, by age of the record
    today = dt.date.today()
    age = defaultdict(list)
    for r in recs:
        try:
            d = (today - dt.date.fromisoformat(r["published"][:10])).days
        except ValueError:
            continue
        b = "0-7 days" if d <= 7 else "8-30 days" if d <= 30 else "31-90 days" if d <= 90 else "older / future-dated"
        if d < 0:
            b = "older / future-dated"
        age[b].append(r["known"].get("exact_record", 0) > 0 or r["site"].get("exact_record", 0) > 0)
    lines += ["", "Record findable on the official site, by age of the record:"] + \
             [f"- {k}: {pct(v)} of {len(v)}" for k, v in age.items()]
    report = "\n".join(lines)
    (OUT / "summary.md").write_text(report + "\n")
    print(report)


if __name__ == "__main__":
    asyncio.run(main())
