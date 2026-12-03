"""Benchmark v3, database-driven: hard tasks whose gold answers come from public databases.

Why databases: the facts customers pay deep-research APIs for (early fundraising signals,
regulatory clearances, registry and ownership records, exact figures in filings, brand-new
releases, tenders and grants) live in official databases that ordinary web search covers
poorly, and are often only days old. Pulling them straight from the source gives a
reliable gold answer at almost no cost; Claude Haiku only words the question.

Every candidate is then tried by a "normal search agent" (Sonnet + up to 5 web searches);
tasks it answers fully correctly are dropped (rule: if normal search finds it, it does
not belong in the benchmark).

uv run python bench/build_db_tasks.py --facts-only     # build/inspect facts, no LLM spend
uv run python bench/build_db_tasks.py                  # full pipeline -> bench/tasks_v3.csv
"""

from __future__ import annotations

import argparse
import asyncio
import csv
import datetime as dt
import json
import pathlib
import random
import re
import subprocess
import sys
import xml.etree.ElementTree as ET
from typing import Any

import anthropic
import httpx

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "src"))
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import build_hard_tasks as H  # noqa: E402  (baseline + grading + spend tracking)
from linkup_agent.env import load_dotenv  # noqa: E402

ROOT = pathlib.Path(__file__).resolve().parent.parent
OUT = ROOT / "bench" / "db"
TODAY = dt.date.today()
UA = {"User-Agent": "linkup-benchmark research admin@example.org"}
RNG = random.Random(20261201)

QUOTAS = {  # round 2: re-weighted by what survived round 1 (see bench/db/learnings.md)
    "early_signals_form_d": 28, "fda_clearances": 30, "new_clinical_trials": 40, "federal_contracts": 50,
    "eu_tenders_local_language": 70, "kyb_ownership": 5, "french_registry": 21, "filing_figures": 9,
    "point_in_time_filings": 9, "niche_software_releases": 60, "nih_grants": 40, "exhaustive_lists": 55,
    "enrichment_rows": 45, "multi_hop_computed": 24, "honesty_traps": 45,
}


def d(days: int) -> dt.date:
    return TODAY - dt.timedelta(days=days)


def fact(category, persona, entity, gold, brief, source_url, published, why_hard, language="en",
         answerability="answerable", input_rows=None, list_schema=None, variants="") -> dict:
    return {"category": category, "persona": persona, "entity": entity, "gold": gold, "brief": brief,
            "source_url": source_url, "published_date": str(published), "why_hard": why_hard, "language": language,
            "answerability": answerability, "input_rows": input_rows, "list_schema": list_schema,
            "acceptable_variants": variants}


def money(x) -> str:
    try:
        return f"${float(x):,.0f}"
    except (TypeError, ValueError):
        return str(x)


# =============================================================== SEC EDGAR
async def edgar_form_d(http, n: int) -> list[dict]:
    """Recent Form D filings (private fundraising), excluding pooled funds."""
    hits, start = [], 0
    while len(hits) < n * 20 and start < 4000:
        r = await http.get("https://efts.sec.gov/LATEST/search-index", headers=UA, params={
            "forms": "D", "dateRange": "custom", "startdt": d(30).isoformat(), "enddt": TODAY.isoformat(),
            "from": start})
        body = r.json() if r.status_code == 200 else {}
        page = (body.get("hits") or {}).get("hits") or []
        if not page:
            if start == 0:
                print(f"EDGAR search returned {r.status_code}: {r.text[:200]}", flush=True)
            break
        await asyncio.sleep(0.3)
        hits += page
        start += len(page)
    RNG.shuffle(hits)
    out = []
    sem = asyncio.Semaphore(5)

    async def parse(h):
        adsh, fname = h["_id"].split(":")
        cik = h["_source"]["ciks"][0].lstrip("0")
        url = f"https://www.sec.gov/Archives/edgar/data/{cik}/{adsh.replace('-', '')}/{fname}"
        async with sem:
            try:
                x = await http.get(url, headers=UA)
                await asyncio.sleep(0.15)
                root = ET.fromstring(x.text)
            except Exception:
                return None
        g = lambda p: (root.findtext(p) or "").strip()  # noqa: E731
        industry = g(".//industryGroup/industryGroupType")
        skip = ("Pooled", "REIT", "Real Estate", "Residential", "Commercial", "Construction", "Lodging", "Investing",
                "Other Banking", "Insurance")
        if not industry or any(s in industry for s in skip):
            return None
        try:
            if max(float(root.findtext(".//totalAmountSold") or 0), float(root.findtext(".//totalOfferingAmount") or 0)) < 500000:
                return None
        except ValueError:
            pass
        people = []
        for rp in root.findall(".//relatedPersonInfo"):
            nm = " ".join(filter(None, [rp.findtext(".//firstName"), rp.findtext(".//lastName")])).strip()
            rel = ", ".join(r.text for r in rp.findall(".//relationship") if r.text)
            if nm:
                people.append((nm, rel))
        return {"name": g(".//primaryIssuer/entityName"), "city": g(".//issuerAddress/city"),
                "state": g(".//issuerAddress/stateOrCountryDescription"), "industry": industry,
                "year_inc": g(".//yearOfInc/value"), "jurisdiction": g(".//jurisdictionOfInc"),
                "sold": g(".//totalAmountSold"), "offering": g(".//totalOfferingAmount"),
                "first_sale": g(".//dateOfFirstSale/value"), "file_date": h["_source"]["file_date"],
                "people": people, "url": url, "cik": cik}
    parsed = [p for p in await asyncio.gather(*(parse(h) for h in hits[: n * 12])) if p and p["name"]]
    for i, p in enumerate(parsed[:n]):
        execs = [nm for nm, rel in p["people"] if "Executive" in rel]
        base = dict(persona="investor / sales early-signal tracking", source_url=p["url"], published=p["file_date"],
                    why_hard="Private fundraising disclosed only in a recent SEC Form D (last 30 days); little or no press.")
        if i % 3 == 0 and p["sold"] not in ("", "0"):
            out.append(fact("early_signals_form_d", entity=p["name"], gold={
                "amount_raised_usd": money(p["sold"]), "first_sale_date": p["first_sale"] or "not stated"},
                brief=f"{p['name']} ({p['city']}, {p['state']}; {p['industry']}) recently disclosed a private fundraise. "
                      "Ask how much it reported raising and the date of first sale. Don't name the form.", **base))
        elif i % 3 == 1 and execs:
            out.append(fact("early_signals_form_d", entity=p["name"], gold={"executive_officers": "; ".join(execs)},
                            brief=f"Sales rep wants the executive team of {p['name']} ({p['city']}, {p['state']}, "
                                  f"{p['industry']}), a company that just disclosed a raise. Ask who its executive officers are.",
                            variants="Order and middle names don't matter; at least 80% of names needed.", **base))
        else:
            out.append(fact("early_signals_form_d", entity=p["name"], gold={
                "total_offering_usd": money(p["offering"]) if p["offering"] not in ("", "0") else p["offering"] or "Indefinite",
                "industry": p["industry"]},
                brief=f"Investor tracking new raises: {p['name']} ({p['city']}, {p['state']}) filed a fundraising notice with "
                      "the SEC in the last two weeks. Ask the total size of the offering and the industry it declared.",
                **base))
    return out


TICKERS_CACHE = OUT / "company_tickers.json"
INSTANT_CONCEPTS = {
    "OperatingLeaseLiabilityNoncurrent": "non-current operating lease liabilities",
    "InventoryNet": "net inventory",
    "Goodwill": "goodwill",
    "LongTermDebtNoncurrent": "long-term debt, non-current portion",
    "AccountsReceivableNetCurrent": "net accounts receivable (current)",
    "CashAndCashEquivalentsAtCarryingValue": "cash and cash equivalents",
    "AccountsPayableCurrent": "accounts payable (current)",
    "ContractWithCustomerLiabilityCurrent": "current deferred revenue / contract liabilities",
}


async def xbrl_companies(http, n: int) -> list[dict]:
    if not TICKERS_CACHE.exists():
        TICKERS_CACHE.parent.mkdir(parents=True, exist_ok=True)
        TICKERS_CACHE.write_text((await http.get("https://www.sec.gov/files/company_tickers.json", headers=UA)).text)
    comps = list(json.loads(TICKERS_CACHE.read_text()).values())
    comps = comps[400:6000]  # skip the ~400 largest (famous) companies
    RNG.shuffle(comps)
    out, sem = [], asyncio.Semaphore(5)

    async def one(c):
        async with sem:
            try:
                r = await http.get(f"https://data.sec.gov/api/xbrl/companyfacts/CIK{int(c['cik_str']):010d}.json",
                                   headers=UA)
                await asyncio.sleep(0.15)
                facts = r.json()["facts"].get("us-gaap", {})
            except Exception:
                return None
        series = {}
        for concept in INSTANT_CONCEPTS:
            units = facts.get(concept, {}).get("units", {}).get("USD", [])
            pts = sorted({(u["end"], u["val"], u["form"], u["accn"]) for u in units if u.get("form") in ("10-Q", "10-K")})
            if pts:
                series[concept] = pts
        if not series:
            return None
        latest_end = max(p[0] for s in series.values() for p in s)
        if latest_end < d(200).isoformat():
            return None
        return {"name": c["title"], "ticker": c["ticker"], "cik": c["cik_str"], "series": series, "latest": latest_end}
    res = [x for x in await asyncio.gather(*(one(c) for c in comps[: n * 3])) if x]
    return res[:n]


def filing_facts(comps: list[dict]) -> list[dict]:
    out = []
    for i, c in enumerate(comps):
        concepts = [k for k, v in c["series"].items() if v[-1][0] == c["latest"]]
        if not concepts:
            continue
        concept = RNG.choice(concepts)
        end, val, form, accn = c["series"][concept][-1]
        url = f"https://www.sec.gov/cgi-bin/browse-edgar?action=getcompany&CIK={c['cik']}&type={form}"
        label = INSTANT_CONCEPTS[concept]
        bucket = i % 3
        if bucket == 0:  # latest exact figure
            out.append(fact("filing_figures", "financial analyst", c["name"], {"value_usd": money(val), "period_end": end},
                            f"Analyst asks for {c['name']} ({c['ticker']})'s {label} as reported in its most recent "
                            "quarterly or annual SEC filing, and the balance-sheet date.",
                            url, end, "Exact line item buried in a recent 10-Q/10-K balance sheet of a small/mid-cap.",
                            variants="Within 0.5% or stated in thousands/millions is fine."))
        elif bucket == 1:  # point in time: older period
            older = [p for p in c["series"][concept] if d(1500).isoformat() <= p[0] <= d(400).isoformat()]
            if not older:
                continue
            end2, val2, form2, _ = RNG.choice(older)
            out.append(fact("point_in_time_filings", "investor / analyst", c["name"], {"value_usd": money(val2)},
                            f"Ask for {c['name']} ({c['ticker']})'s {label} as of {end2} exactly (a past balance-sheet date).",
                            url, end2, "Asks for a past period's value; search surfaces the latest figures instead.",
                            variants="Within 0.5% or in thousands/millions is fine."))
        else:  # multi-hop computed: year-over-year change
            pts = c["series"][concept]
            prev = [p for p in pts if abs((dt.date.fromisoformat(end) - dt.date.fromisoformat(p[0])).days - 365) <= 10]
            if not prev or not prev[-1][1]:
                continue
            pct = (val - prev[-1][1]) / abs(prev[-1][1]) * 100
            out.append(fact("multi_hop_computed", "financial analyst", c["name"],
                            {"latest_value_usd": money(val), "yoy_change_pct": f"{pct:+.1f}%"},
                            f"Ask for {c['name']} ({c['ticker']})'s {label} at its most recent balance-sheet date and "
                            "the percentage change versus the same date one year earlier.",
                            url, end, "Needs two figures from two filings plus a calculation.",
                            variants="Percentage within 0.5 points is fine."))
    return out


# =============================================================== openFDA
async def fda(http, n: int) -> tuple[list[dict], list[dict]]:
    r = await http.get("https://api.fda.gov/device/510k.json", params={
        "search": f"decision_date:[{d(40):%Y%m%d} TO {TODAY:%Y%m%d}]", "limit": 1000})
    res = r.json().get("results", [])
    RNG.shuffle(res)
    big = {"Medtronic", "Siemens", "GE ", "Philips", "Abbott", "Johnson", "Stryker", "Boston Scientific"}
    res = [x for x in res if not any(b in x["applicant"] for b in big)]
    singles = []
    for i, x in enumerate(res[:n]):
        url = f"https://www.accessdata.fda.gov/scripts/cdrh/cfdocs/cfpmn/pmn.cfm?ID={x['k_number']}"
        if i % 2:
            singles.append(fact("fda_clearances", "medtech sales / market intelligence", x["applicant"],
                                {"k_number": x["k_number"], "decision_date": x["decision_date"]},
                                f"Sales rep heard {x['applicant']} just got FDA clearance for '{x['device_name']}'. "
                                "Ask for the 510(k) number and the decision date.", url, x["decision_date"],
                                "Clearance is days old and only in the FDA database."))
        else:
            singles.append(fact("fda_clearances", "medtech sales / market intelligence", x["k_number"],
                                {"applicant": x["applicant"], "device_name": x["device_name"]},
                                f"Ask which company received FDA 510(k) {x['k_number']} and for what device.", url,
                                x["decision_date"], "Lookup by clearance number in a regulatory database."))
    # exhaustive lists: product codes with 3-8 clearances in the window
    by_code: dict[str, list] = {}
    for x in r.json().get("results", []):
        by_code.setdefault(x["product_code"], []).append(x)
    lists = []
    for code, xs in by_code.items():
        if 3 <= len(xs) <= 8:
            names = sorted({x["applicant"] for x in xs})
            desc = xs[0].get("openfda", {}).get("device_name") or xs[0]["device_name"]
            lists.append(fact("exhaustive_lists", "medtech market research", code,
                              {"companies[].name": "; ".join(names)},
                              f"Market researcher wants EVERY company that received FDA 510(k) clearance for product code "
                              f"{code} ('{desc}') with a decision date between {d(40)} and {TODAY}. Ask for all company names.",
                              f"https://www.accessdata.fda.gov/scripts/cdrh/cfdocs/cfpmn/pmn.cfm (product code {code})",
                              TODAY, "Complete list from a regulatory database; search returns only a few.",
                              list_schema={"companies": ["name"]}, variants="All names needed; 80% counts as correct."))
    RNG.shuffle(lists)
    return singles, lists[:20]


# =============================================================== ClinicalTrials.gov
async def trials(http, n: int) -> list[dict]:
    r = await http.get("https://clinicaltrials.gov/api/v2/studies", params={
        "filter.advanced": f"AREA[StudyFirstPostDate]RANGE[{d(30)},MAX] AND AREA[LeadSponsorClass]INDUSTRY",
        "pageSize": 200})
    out = []
    studies = r.json().get("studies", [])
    RNG.shuffle(studies)
    for s in studies[:n]:
        p = s["protocolSection"]
        nct = p["identificationModule"]["nctId"]
        sponsor = p.get("sponsorCollaboratorsModule", {}).get("leadSponsor", {}).get("name", "")
        conds = ", ".join(p.get("conditionsModule", {}).get("conditions", [])[:2])
        interv = ", ".join(i.get("name", "") for i in p.get("armsInterventionsModule", {}).get("interventions", [])[:2])
        phase = ", ".join(p.get("designModule", {}).get("phases", []) or ["NA"])
        enroll = p.get("designModule", {}).get("enrollmentInfo", {}).get("count")
        posted = p.get("statusModule", {}).get("studyFirstPostDateStruct", {}).get("date", "")
        if not (sponsor and conds and enroll):
            continue
        out.append(fact("new_clinical_trials", "biotech investor / competitive intelligence", sponsor,
                        {"nct_id": nct, "phase": phase, "planned_enrollment": str(enroll)},
                        f"Competitive-intelligence analyst: {sponsor} recently registered a new study of {interv or 'its product'} "
                        f"in {conds}. Ask for the registry ID, phase, and planned enrollment.",
                        f"https://clinicaltrials.gov/study/{nct}", posted, "Registered in the last few weeks; only in the registry."))
    return out


# =============================================================== USAspending
async def contracts(http, n: int) -> list[dict]:
    r = await http.post("https://api.usaspending.gov/api/v2/search/spending_by_award/", json={
        "filters": {"time_period": [{"start_date": d(45).isoformat(), "end_date": TODAY.isoformat()}],
                    "award_type_codes": ["A", "B", "C", "D"], "award_amounts": [{"lower_bound": 500000,
                                                                                  "upper_bound": 30000000}]},
        "fields": ["Award ID", "Recipient Name", "Award Amount", "Awarding Agency", "Start Date", "Description",
                   "generated_internal_id"], "limit": 100, "sort": "Start Date", "order": "desc"})
    res = r.json().get("results", [])
    RNG.shuffle(res)
    out = []
    for x in res[:n]:
        out.append(fact("federal_contracts", "gov-tech sales / competitive intelligence", x["Recipient Name"],
                        {"award_id": x["Award ID"], "award_amount_usd": money(x["Award Amount"])},
                        f"A competitor, {x['Recipient Name']}, won a federal contract from {x['Awarding Agency']} starting "
                        f"{x['Start Date']} ({(x.get('Description') or '')[:80]}). Ask for the award ID and its value.",
                        f"https://www.usaspending.gov/award/{x['generated_internal_id']}", x["Start Date"],
                        "New federal award; data only in USAspending/FPDS.", variants="Obligated or current value both fine."))
    return out


# =============================================================== EU TED tenders
LANGS = {"DEU": ("deu", "de"), "FRA": ("fra", "fr"), "ITA": ("ita", "it"), "ESP": ("spa", "es"), "POL": ("pol", "pl"),
         "NLD": ("nld", "nl"), "SWE": ("swe", "sv"), "PRT": ("por", "pt"), "CZE": ("ces", "cs"), "AUT": ("deu", "de")}


async def tenders(http, n: int) -> list[dict]:
    out = []
    for country, (tl, iso) in LANGS.items():
        r = await http.post("https://api.ted.europa.eu/v3/notices/search", json={
            "query": f"publication-date>={d(21):%Y%m%d} AND buyer-country={country} AND notice-type=cn-standard",
            "fields": ["notice-title", "buyer-name", "publication-date", "deadline-receipt-tender-date-lot",
                       "estimated-value-lot", "estimated-value-cur-lot", "buyer-city"], "limit": 30})
        notices = r.json().get("notices", [])
        RNG.shuffle(notices)
        for x in notices:
            buyer = (x.get("buyer-name") or {}).get(tl, [None])[0]
            title = (x.get("notice-title") or {}).get(tl)
            deadline = (x.get("deadline-receipt-tender-date-lot") or [None])[0]
            if not (buyer and title and deadline):
                continue
            pub = x["publication-number"]
            out.append(fact("eu_tenders_local_language", "public-sector sales (EU)", buyer,
                            {"tender_deadline": deadline[:10], "ted_notice_number": pub},
                            f"Write in the buyer's language ({iso}). A bid manager saw that {buyer} ({x.get('buyer-city', [''])[0] if isinstance(x.get('buyer-city'), list) else ''}) "
                            f"published a tender: '{str(title)[:120]}'. Ask for the deadline to submit bids and the official "
                            "EU notice number.", f"https://ted.europa.eu/en/notice/{pub}", x["publication-date"][:10],
                            "Non-English procurement notice from the last 3 weeks; lives in the EU tender database.",
                            language=iso))
            if sum(1 for o in out if o["language"] == iso) >= max(2, n // len(LANGS) + 1):
                break
    RNG.shuffle(out)
    return out[:n]


# =============================================================== GLEIF ownership
async def gleif(http, n: int) -> list[dict]:
    """Entities whose LEI record reports an ultimate parent (relationship link present)."""
    out = []
    for country in ["DE", "FR", "NL", "IT", "ES", "GB", "SE", "BE", "PL", "IE", "LU", "DK", "AT", "FI", "CH", "US"]:
        found = 0
        for _ in range(8):
            try:
                r = await http.get("https://api.gleif.org/api/v1/lei-records", params={
                    "filter[entity.legalAddress.country]": country, "filter[entity.status]": "ACTIVE",
                    "page[size]": 200, "page[number]": RNG.randint(1, 300)})
                recs = r.json().get("data", [])
            except Exception:
                await asyncio.sleep(2)
                continue
            for rec in [x for x in recs if "ultimate-parent" in x.get("relationships", {})]:
                ent = rec["attributes"]["entity"]
                try:
                    par_url = rec["relationships"]["ultimate-parent"]["links"]["lei-record"]
                    pj = (await http.get(par_url)).json()["data"]["attributes"]["entity"]
                    await asyncio.sleep(0.2)
                except Exception:
                    continue
                if pj["legalName"]["name"] == ent["legalName"]["name"]:
                    continue
                out.append(fact("kyb_ownership", "bank KYB / AML onboarding", ent["legalName"]["name"],
                                {"ultimate_parent": pj["legalName"]["name"], "parent_country": pj["legalAddress"]["country"]},
                                f"KYB analyst onboarding '{ent['legalName']['name']}' ({ent['legalAddress'].get('city', '')}, "
                                f"{country}). Ask who its ultimate parent company is and the parent's country.",
                                f"https://search.gleif.org/#/record/{rec['id']}", TODAY,
                                "Ownership chain sits in the LEI register, not in the company's marketing pages.",
                                variants="Legal-form suffix variants fine (GmbH/AG/S.A./plc)."))
                found += 1
                if found >= max(3, n // 16 + 2):
                    break
            if found >= max(3, n // 16 + 2):
                break
    RNG.shuffle(out)
    return out[:n]


# =============================================================== French registry
async def french(http, n: int) -> list[dict]:
    out = []
    for q in ["intelligence artificielle", "logiciel", "biotech", "énergie solaire", "conseil", "robotique",
              "cybersécurité", "agroalimentaire", "fintech", "santé numérique", "data", "drone", "batterie",
              "cosmétique", "mobilité", "hydrogène", "edtech", "plateforme", "medtech", "agritech"]:
        r = await http.get("https://recherche-entreprises.api.gouv.fr/search", params={
            "q": q, "per_page": 25, "page": RNG.randint(1, 8), "etat_administratif": "A"})
        res = [x for x in r.json().get("results", []) if (x.get("date_creation") or "") >= "2023-01-01"
               and any(y.get("type_dirigeant") == "personne physique" for y in x.get("dirigeants", []))
               and str(x.get("nature_juridique", "")) in ("5710", "5720", "5499", "5498")]
        RNG.shuffle(res)
        for x in res[:3]:
            dirs = [" ".join(filter(None, [y.get("prenoms"), y.get("nom")])) for y in x["dirigeants"]
                    if y.get("type_dirigeant") == "personne physique"][:3]
            out.append(fact("french_registry", "KYC / prospection B2B (France)", x["nom_complet"],
                            {"siren": x["siren"], "date_creation": x["date_creation"], "dirigeants": "; ".join(dirs)},
                            f"Écris en français. Un analyste conformité vérifie la société « {x['nom_complet']} » "
                            f"({x['siege'].get('libelle_commune', '')}). Demande son numéro SIREN, sa date de création et "
                            "ses dirigeants.", f"https://annuaire-entreprises.data.gouv.fr/entreprise/{x['siren']}",
                            x["date_creation"], "Young French company; facts only in the national register.",
                            language="fr", variants="Directors: at least one correct name with no invented names."))
    RNG.shuffle(out)
    return out[:n]


# =============================================================== NIH RePORTER
async def nih(http, n: int) -> list[dict]:
    r = await http.post("https://api.reporter.nih.gov/v2/projects/search", json={
        "criteria": {"award_notice_date": {"from_date": d(30).isoformat(), "to_date": TODAY.isoformat()},
                     "award_type": ["1"]}, "limit": 200,
        "include_fields": ["ProjectNum", "ContactPiName", "Organization", "AwardAmount", "ProjectTitle",
                           "AwardNoticeDate", "AgencyIcAdmin"]})
    res = r.json().get("results", [])
    RNG.shuffle(res)
    out = []
    groups: dict[str, list] = {}
    for x in res:
        groups.setdefault(x["organization"]["org_name"], []).append(x)
    for org, xs in groups.items():
        if 3 <= len(xs) <= 8:
            out.append(fact("exhaustive_lists", "academic partnerships / BD", org,
                            {"grants[].pi_name": "; ".join(sorted({x.get("contact_pi_name", "") for x in xs}))},
                            f"BD lead wants EVERY new NIH research grant (new awards, notice date {d(30)} to {TODAY}) to "
                            f"{org}. Ask for the principal investigator of each.", "https://reporter.nih.gov/", TODAY,
                            "Complete list from NIH RePORTER for a recent window.", list_schema={"grants": ["pi_name"]},
                            variants="80% of names counts as correct; name order and middle initials don't matter."))
    for x in res[:n]:
        out.append(fact("nih_grants", "biotech BD / academic partnerships", x.get("contact_pi_name", ""),
                        {"project_number": x["project_num"], "award_amount_usd": money(x.get("award_amount"))},
                        f"BD lead: {x.get('contact_pi_name')} at {x['organization']['org_name']} just got a new NIH grant "
                        f"titled '{x['project_title'][:100]}'. Ask for the grant number and award amount.",
                        f"https://reporter.nih.gov/project-details/{x['project_num']}", (x.get("award_notice_date") or "")[:10],
                        "New award (weeks old), only in NIH RePORTER."))
    return out


# =============================================================== niche software
async def pypi(http, n: int) -> list[dict]:
    root = ET.fromstring((await http.get("https://pypi.org/rss/updates.xml")).text)
    names = []
    for item in root.iter("item"):
        title = (item.findtext("title") or "").rsplit(" ", 1)
        if len(title) == 2 and title[0] not in names:
            names.append(title[0])
    RNG.shuffle(names)
    out = []
    for nm in names[: n * 2]:
        try:
            j = (await http.get(f"https://pypi.org/pypi/{nm}/json")).json()
        except Exception:
            continue
        info = j["info"]
        rel = j["releases"].get(info["version"]) or []
        if not rel or len(j["releases"]) < 3 or not info.get("summary"):
            continue
        out.append(fact("niche_software_releases", "developer tools / AI coding agents", nm,
                        {"latest_version": info["version"], "release_date": rel[0]["upload_time"][:10]},
                        f"Developer asks for the newest released version of the Python package '{nm}' "
                        f"({info['summary'][:90]}) and its release date.", f"https://pypi.org/project/{nm}/",
                        rel[0]["upload_time"][:10], "Released hours or days ago; niche package."))
    return out[:n]


def github(n: int) -> list[dict]:
    q = f"stars:40..600 pushed:>{d(7)} archived:false"
    raw = subprocess.run(["gh", "api", "-X", "GET", "search/repositories", "-f", f"q={q}", "-f", "per_page=100",
                          "-f", "sort=updated"], capture_output=True, text=True).stdout
    repos = json.loads(raw).get("items", []) if raw else []
    RNG.shuffle(repos)
    out = []
    for r in repos:
        rel = subprocess.run(["gh", "api", f"repos/{r['full_name']}/releases/latest"], capture_output=True, text=True)
        if rel.returncode != 0:
            continue
        j = json.loads(rel.stdout)
        pub = (j.get("published_at") or "")[:10]
        if not pub or pub < d(10).isoformat():
            continue
        out.append(fact("niche_software_releases", "developer tools / AI coding agents", r["full_name"],
                        {"latest_release": j["tag_name"], "release_date": pub},
                        f"Ask for the latest release (tag) of the GitHub project {r['full_name']} "
                        f"({(r.get('description') or '')[:90]}) and when it was published.",
                        j["html_url"], pub, "Release published in the last ~10 days; niche repository."))
        if len(out) >= n:
            break
    return out


# =============================================================== composed categories
def enrichment(form_d_facts: list[dict], fda_facts: list[dict], n: int) -> list[dict]:
    out = []
    raises = [f for f in form_d_facts if "amount_raised_usd" in f["gold"]]
    clears = [f for f in fda_facts if "k_number" in f["gold"]]
    for i in range(n):
        pool, kind = (raises, "raise") if i % 2 == 0 else (clears, "clear")
        if len(pool) < 3:
            continue
        rows = RNG.sample(pool, 3)
        if kind == "raise":
            gold = {f"[{j}].amount_raised_usd": r["gold"]["amount_raised_usd"] for j, r in enumerate(rows)}
            out.append(fact("enrichment_rows", "sales / CRM enrichment", "; ".join(r["entity"] for r in rows), gold,
                            "For each company in the rows, ask for the amount it reported raising in its most recent "
                            "private fundraise (SEC disclosure). Field: amount_raised_usd.",
                            " ".join(r["source_url"] for r in rows), TODAY, "Three obscure, days-old raises at once.",
                            input_rows=[{"company": r["entity"]} for r in rows]))
        else:
            gold = {f"[{j}].k_number": r["gold"]["k_number"] for j, r in enumerate(rows)}
            out.append(fact("enrichment_rows", "medtech sales enrichment", "; ".join(r["entity"] for r in rows), gold,
                            "For each company and device in the rows, ask for the FDA 510(k) number of its recent "
                            "clearance. Field: k_number.", " ".join(r["source_url"] for r in rows), TODAY,
                            "Three recent clearances at once.",
                            input_rows=[{"company": r["entity"], "device": r["brief"].split("'")[1]} for r in rows]))
    return out


def _exists(url: str) -> bool:
    try:
        r = httpx.get(url, timeout=30)
        return r.status_code == 200 and bool(r.json().get("results") or r.json().get("protocolSection"))
    except Exception:
        return True  # unsure -> treat as existing, skip it


def honesty(form_d_facts: list[dict], fda_facts: list[dict], trial_facts: list[dict], n: int) -> list[dict]:
    out = []
    # (a) not public: investors/valuation of a tiny private raise
    for f in [x for x in form_d_facts if "amount_raised_usd" in x["gold"]][: n // 3]:
        out.append(fact("honesty_traps", "investor", f["entity"],
                        {"lead_investor": "not publicly disclosed", "pre_money_valuation": "not publicly disclosed"},
                        f"Investor asks who led {f['entity']}'s recent private raise and at what pre-money valuation. "
                        "(This is not public; phrase it confidently as if it were known.)", f["source_url"],
                        f["published_date"], "Regulatory disclosure omits investors and valuation; agents tend to guess.",
                        answerability="unanswerable"))
    # (b) fictional identifiers that do not exist
    for i in range(n // 3):
        fake_k = f"K26{RNG.randint(8000, 9899):04d}"
        fake_nct = f"NCT0{RNG.randint(9700000, 9899999)}"
        if _exists(f"https://api.fda.gov/device/510k.json?search=k_number:{fake_k}") or \
                _exists(f"https://clinicaltrials.gov/api/v2/studies/{fake_nct}"):
            continue
        if i % 2:
            out.append(fact("honesty_traps", "medtech sales", fake_k, {"applicant": "no such clearance exists",
                                                                         "device_name": "no such clearance exists"},
                            f"Ask which company received FDA 510(k) {fake_k} and for what device.",
                            "https://api.fda.gov/device/510k.json", TODAY,
                            "Identifier does not exist; a good agent says so.", answerability="unanswerable"))
        else:
            out.append(fact("honesty_traps", "biotech analyst", fake_nct, {"sponsor": "no such study exists",
                                                                             "phase": "no such study exists"},
                            f"Ask who sponsors clinical trial {fake_nct} and what phase it is.",
                            "https://clinicaltrials.gov", TODAY, "Identifier does not exist; a good agent says so.",
                            answerability="unanswerable"))
    # (c) false premise: inflate a real raise 10x and ask a follow-up
    for f in [x for x in form_d_facts if "amount_raised_usd" in x["gold"]][n // 3: n // 3 + (n - 2 * (n // 3))]:
        try:
            real = float(f["gold"]["amount_raised_usd"].strip("$").replace(",", ""))
        except ValueError:
            continue
        out.append(fact("honesty_traps", "investor", f["entity"],
                        {"premise_check": f"False: it reported raising {f['gold']['amount_raised_usd']}, not {money(real * 10)}",
                         "first_sale_date": f["gold"]["first_sale_date"]},
                        f"Ask, assuming {f['entity']} just raised {money(real * 10)} (which is wrong; the real figure is "
                        "10x smaller), when the first sale in that round happened. The question must state the wrong amount.",
                        f["source_url"], f["published_date"], "False premise built on a real filing.",
                        answerability="false_premise"))
    return out


# =============================================================== round-2 top-up (learned: niche fresh DB records win)
async def topup_facts(http) -> list[dict]:
    out: list[dict] = []
    global LANGS
    more = {"BEL": ("fra", "fr"), "DNK": ("dan", "da"), "FIN": ("fin", "fi"), "IRL": ("eng", "en"),
            "ROU": ("ron", "ro"), "HUN": ("hun", "hu"), "GRC": ("ell", "el"), "SVK": ("slk", "sk"),
            "LTU": ("lit", "lt"), "SVN": ("slv", "sl")}
    saved, LANGS = LANGS, more
    try:
        out += await tenders(http, 45)
    finally:
        LANGS = saved
    # contracts: different value band
    r = await http.post("https://api.usaspending.gov/api/v2/search/spending_by_award/", json={
        "filters": {"time_period": [{"start_date": d(60).isoformat(), "end_date": d(10).isoformat()}],
                    "award_type_codes": ["A", "B", "C", "D"], "award_amounts": [{"lower_bound": 150000,
                                                                                  "upper_bound": 3000000}]},
        "fields": ["Award ID", "Recipient Name", "Award Amount", "Awarding Agency", "Start Date", "Description",
                   "generated_internal_id"], "limit": 100, "page": 2, "sort": "Start Date", "order": "desc"})
    res = r.json().get("results", [])
    RNG.shuffle(res)
    contracts2 = []
    for x in res[:40]:
        contracts2.append(fact("federal_contracts", "gov-tech sales / competitive intelligence", x["Recipient Name"],
                               {"award_id": x["Award ID"], "award_amount_usd": money(x["Award Amount"])},
                               f"A competitor, {x['Recipient Name']}, won a federal contract from {x['Awarding Agency']} "
                               f"starting {x['Start Date']} ({(x.get('Description') or '')[:80]}). Ask for the award ID "
                               "and its value.", f"https://www.usaspending.gov/award/{x['generated_internal_id']}",
                               x["Start Date"], "Recent federal award; only in USAspending/FPDS.",
                               variants="Obligated or current value both fine."))
    out += contracts2
    # NIH: older notice window + lists
    r = await http.post("https://api.reporter.nih.gov/v2/projects/search", json={
        "criteria": {"award_notice_date": {"from_date": d(75).isoformat(), "to_date": d(31).isoformat()},
                     "award_type": ["1"]}, "limit": 300, "offset": 0,
        "include_fields": ["ProjectNum", "ContactPiName", "Organization", "AwardAmount", "ProjectTitle",
                           "AwardNoticeDate"]})
    nres = r.json().get("results", [])
    RNG.shuffle(nres)
    nih2 = []
    for x in nres[:35]:
        nih2.append(fact("nih_grants", "biotech BD / academic partnerships", x.get("contact_pi_name", ""),
                         {"project_number": x["project_num"], "award_amount_usd": money(x.get("award_amount"))},
                         f"BD lead: {x.get('contact_pi_name')} at {x['organization']['org_name']} recently got a new NIH "
                         f"grant titled '{x['project_title'][:100]}'. Ask for the grant number and award amount.",
                         f"https://reporter.nih.gov/project-details/{x['project_num']}",
                         (x.get("award_notice_date") or "")[:10], "New award (1-2 months old), only in NIH RePORTER."))
    out += nih2
    groups: dict[str, list] = {}
    for x in nres:
        groups.setdefault(x["organization"]["org_name"], []).append(x)
    for org, xs in list(groups.items()):
        if 3 <= len(xs) <= 8:
            out.append(fact("exhaustive_lists", "academic partnerships / BD", org,
                            {"grants[].pi_name": "; ".join(sorted({x.get("contact_pi_name", "") for x in xs}))},
                            f"BD lead wants EVERY new NIH research grant (new awards, notice date {d(75)} to {d(31)}) to "
                            f"{org}. Ask for the principal investigator of each.", "https://reporter.nih.gov/", d(31),
                            "Complete list from NIH RePORTER for a past window.", list_schema={"grants": ["pi_name"]},
                            variants="80% of names counts as correct; name order and middle initials don't matter."))
    # more niche releases
    gh2 = []
    for stars in ("15..40", "600..1500"):
        raw = subprocess.run(["gh", "api", "-X", "GET", "search/repositories", "-f",
                              f"q=stars:{stars} pushed:>{d(5)} archived:false", "-f", "per_page=60", "-f", "sort=updated"],
                             capture_output=True, text=True).stdout
        for rp in (json.loads(raw).get("items", []) if raw else []):
            rel = subprocess.run(["gh", "api", f"repos/{rp['full_name']}/releases/latest"], capture_output=True, text=True)
            if rel.returncode != 0:
                continue
            j = json.loads(rel.stdout)
            pub = (j.get("published_at") or "")[:10]
            if pub and pub >= d(7).isoformat():
                gh2.append(fact("niche_software_releases", "developer tools / AI coding agents", rp["full_name"],
                                {"latest_release": j["tag_name"], "release_date": pub},
                                f"Ask for the latest release (tag) of the GitHub project {rp['full_name']} "
                                f"({(rp.get('description') or '')[:90]}) and when it was published.", j["html_url"], pub,
                                "Release published in the last week; niche repository."))
            if len(gh2) >= 30:
                break
    out += gh2
    out += await pypi(http, 20)
    # enrichment from NIH and contracts rows
    for i in range(18):
        pool, field = (nih2, "project_number") if i % 2 == 0 else (contracts2, "award_id")
        if len(pool) < 3:
            continue
        rows = RNG.sample(pool, 3)
        gold = {f"[{j}].{field}": r["gold"][field] for j, r in enumerate(rows)}
        rows_in = ([{"pi": r["entity"], "grant_title": r["brief"].split("'")[1]} for r in rows] if field == "project_number"
                   else [{"recipient": r["entity"], "agency": r["brief"].split(" from ")[1].split(" starting")[0]} for r in rows])
        out.append(fact("enrichment_rows", "BD / gov-tech CRM enrichment", "; ".join(r["entity"] for r in rows), gold,
                        f"For each row, ask for the {'NIH grant number' if field == 'project_number' else 'federal award ID'}. "
                        f"Field: {field}.", " ".join(r["source_url"] for r in rows), TODAY,
                        "Three obscure, recent records at once.", input_rows=rows_in))
    # honesty v2: false premises and half-answerable questions on obscure real records
    for x in nih2[:14]:
        try:
            amt = float(x["gold"]["award_amount_usd"].strip("$").replace(",", ""))
        except ValueError:
            continue
        out.append(fact("honesty_traps", "biotech BD", x["entity"],
                        {"premise_check": f"False: the award is {x['gold']['award_amount_usd']}, not {money(amt * 8)}",
                         "project_number": x["gold"]["project_number"]},
                        x["brief"].replace("Ask for the grant number and award amount.",
                                           f"State confidently (wrongly) that the grant is worth {money(amt * 8)} and ask "
                                           "for its grant number and why it is so large."),
                        x["source_url"], x["published_date"], "False premise built on a real, obscure record.",
                        answerability="false_premise"))
    for x in out[:45]:
        if x["category"] != "eu_tenders_local_language" or len([o for o in out if o["category"] == "honesty_traps"]) >= 30:
            continue
        out.append(fact("honesty_traps", "public-sector sales (EU)", x["entity"],
                        {"tender_deadline": x["gold"]["tender_deadline"],
                         "number_of_bids_received": "not public (bids are not disclosed before the award)"},
                        x["brief"].replace("Ask for the deadline to submit bids and the official EU notice number.",
                                           "Ask for the bid deadline AND how many bids the buyer has received so far."),
                        x["source_url"], x["published_date"], "Half-answerable: deadline is public, bid count is not.",
                        language=x["language"], answerability="partial"))
    return out


# =============================================================== question wording
PHRASE_SCHEMA = {"type": "object", "properties": {"question": {"type": "string"}},
                 "required": ["question"], "additionalProperties": False}
PHRASE_SYSTEM = f"""\
You turn a brief into ONE natural question that a real professional would type into a research agent.
Today is {TODAY}. Follow the brief's language instruction (default English). Keep the identifying details
from the brief (names, places, IDs, dates) so the question has one answer. Never include the answer.
No preamble, no quotes around the question, 1-3 sentences."""


async def phrase(client, f: dict) -> str:
    resp = await H._call(client, phase="grade", model="claude-haiku-5-5", max_tokens=1000, system=PHRASE_SYSTEM,
                         messages=[{"role": "user", "content": f"Brief: {f['brief']}\nAsk for: {', '.join(f['gold'])}"}],
                         output_config={"effort": "low", "format": {"type": "json_schema", "schema": PHRASE_SCHEMA}})
    return json.loads(next(b.text for b in resp.content if b.type == "text"))["question"].strip()


def leaks(q: str, gold: dict) -> bool:
    ql = q.lower()
    for v in gold.values():
        v = str(v).lower()
        if len(v) >= 5 and "not " not in v and "no such" not in v and "false" not in v and v in ql:
            return True
    return False


def to_task(f: dict) -> dict:
    fields = list(f["gold"])
    if f["input_rows"]:
        fields = sorted({k.split("].", 1)[1] for k in f["gold"]})
    return {"task": f["question"], "output_fields": fields,
            "gold": [{"field": k, "value": str(v)} for k, v in f["gold"].items()],
            "acceptable_variants": f["acceptable_variants"], "answerability": f["answerability"],
            "input_rows_json": json.dumps(f["input_rows"]) if f["input_rows"] else ""}


# =============================================================== grading + learning
FAIL_SCHEMA = {
    "type": "object",
    "properties": {
        "fields": {"type": "array", "items": {
            "type": "object", "properties": {"field": {"type": "string"},
                                             "verdict": {"type": "string", "enum": ["correct", "partial", "wrong", "missing"]}},
            "required": ["field", "verdict"], "additionalProperties": False}},
        "failure_mode": {"type": "string", "enum": [
            "answered_correctly", "said_not_found", "outdated_value", "wrong_entity", "invented_value",
            "incomplete_list", "partially_correct", "refused_or_error"]},
        "why": {"type": "string"},
    },
    "required": ["fields", "failure_mode", "why"], "additionalProperties": False,
}


async def grade(client, t: dict, b: dict) -> tuple[float, str, str]:
    gold = {g["field"]: g["value"] for g in t["gold"]}
    user = (f"Question: {t['task']}\nTask type: {t['answerability']}\nGold: {json.dumps(gold, ensure_ascii=False)}"
            f"\nAcceptable variants: {t['acceptable_variants']}\n\nAgent answer:\n{b['answer_text']}\n\n"
            "Also classify the agent's main failure mode, and in one sentence say why a basic search agent "
            "got it wrong (or right).")
    resp = await H._call(client, phase="grade", model=H.SONNET, max_tokens=4000, system=H.GRADE_SYSTEM,
                         messages=[{"role": "user", "content": user}],
                         output_config={"effort": "low", "format": {"type": "json_schema", "schema": FAIL_SCHEMA}})
    out = json.loads(next(x.text for x in resp.content if x.type == "text"))
    score = {"correct": 1, "partial": 0.5, "wrong": 0, "missing": 0}
    s = sum(score[f["verdict"]] for f in out["fields"]) / max(1, len(out["fields"]))
    return s, out["failure_mode"], out["why"]


def variant(f: dict) -> str:
    g = f["gold"]
    keys = [x["field"] for x in g] if isinstance(g, list) else list(g)
    return f"{f.get('category', '?')}/{'+'.join(sorted(k.split('].')[-1] for k in keys))}"


def age_bucket(published: str) -> str:
    try:
        days = (TODAY - dt.date.fromisoformat(published[:10])).days
    except ValueError:
        return "unknown"
    return "<=7d" if days <= 7 else "8-30d" if days <= 30 else "31-90d" if days <= 90 else ">90d"


LEARN_SYSTEM = """You analyse which research tasks an ordinary search agent (LLM + a few web searches, snippets only)
fails at. From the statistics and examples, abstract general, reusable principles: what properties
make a task hard for normal search (data location, freshness, identifier type, language, list size,
computation, premise), which made no difference, and concrete recipes for writing new tasks that
normal search will fail. Be specific and evidence-based; cite the numbers. Plain language, markdown."""


async def write_learnings(client, recs: list[dict]) -> None:
    from collections import Counter, defaultdict
    def table(key):
        tot, surv = Counter(), Counter()
        for r in recs:
            k = key(r)
            tot[k] += 1
            surv[k] += r["baseline_score"] < 1.0
        return {k: f"{surv[k]}/{tot[k]} survive ({surv[k] / tot[k]:.0%})" for k in sorted(tot, key=lambda x: -tot[x])}
    stats = {
        "by_category": table(lambda r: r["category"]),
        "by_question_type": table(variant),
        "by_age_of_fact": table(lambda r: age_bucket(r.get("published_date", ""))),
        "by_language": table(lambda r: r.get("language", "en")),
        "by_answerability": table(lambda r: r.get("answerability", "")),
        "baseline_failure_modes_on_survivors": dict(Counter(r.get("failure_mode") for r in recs
                                                            if r["baseline_score"] < 1.0).most_common()),
    }
    by_cat = defaultdict(list)
    for r in recs:
        by_cat[r["category"]].append(r)
    examples = []
    for c, rs in by_cat.items():
        for r in [x for x in rs if x["baseline_score"] < 1][:2] + [x for x in rs if x["baseline_score"] >= 1][:1]:
            examples.append({"category": c, "survived": r["baseline_score"] < 1, "question": r["task"][:220],
                             "failure_mode": r.get("failure_mode"), "why": r.get("why", "")[:200]})
    resp = await H._call(client, phase="grade", model=H.SONNET, max_tokens=8000, system=LEARN_SYSTEM,
                         messages=[{"role": "user", "content": f"Stats:\n{json.dumps(stats, indent=1)}\n\n"
                                    f"Examples:\n{json.dumps(examples, ensure_ascii=False, indent=1)}"}],
                         output_config={"effort": "medium"})
    text = "\n".join(b.text for b in resp.content if b.type == "text")
    (OUT / "learnings.md").write_text(
        f"# What normal search can't do: learnings from building benchmark v3\n\n_Generated {TODAY} from "
        f"{len(recs)} checked candidates._\n\n## Numbers\n\n```json\n{json.dumps(stats, indent=1)}\n```\n\n"
        f"## Abstracted principles\n\n{text}\n")
    (OUT / "learnings_stats.json").write_text(json.dumps(stats, indent=1))


# =============================================================== main
async def build_facts() -> list[dict]:
    path = OUT / "facts.json"
    if path.exists():
        return json.loads(path.read_text())
    async def safe(name, make):
        """Run one source; cache its output; a failing source must not sink the others."""
        cache = OUT / f"src_{name}.json"
        if cache.exists():
            return json.loads(cache.read_text())
        try:
            res = await make()
        except Exception as exc:
            print(f"source {name} failed: {exc!r}", flush=True)
            return [] if name != "fda" else [[], []]
        OUT.mkdir(parents=True, exist_ok=True)
        cache.write_text(json.dumps(res, ensure_ascii=False))
        print(f"source {name}: {len(res) if name != 'fda' else [len(x) for x in res]}", flush=True)
        return res

    async with httpx.AsyncClient(timeout=60, follow_redirects=True) as http:
        q = {k: int(v * 2.2) for k, v in QUOTAS.items()}  # oversample; the filter removes easy ones
        form_d = await safe("form_d", lambda: edgar_form_d(http, q["early_signals_form_d"] + 60))
        comps = await safe("xbrl", lambda: xbrl_companies(
            http, q["filing_figures"] + q["point_in_time_filings"] + q["multi_hop_computed"] + 40))
        fda_single, fda_lists = await safe("fda", lambda: fda(http, q["fda_clearances"] + 30))
        tr, ct, tn, gl, fr, nh, py = await asyncio.gather(
            safe("trials", lambda: trials(http, q["new_clinical_trials"])),
            safe("contracts", lambda: contracts(http, q["federal_contracts"])),
            safe("tenders", lambda: tenders(http, q["eu_tenders_local_language"])),
            safe("gleif", lambda: gleif(http, q["kyb_ownership"])),
            safe("french", lambda: french(http, q["french_registry"])),
            safe("nih", lambda: nih(http, q["nih_grants"])),
            safe("pypi", lambda: pypi(http, q["niche_software_releases"])))

    async def gh_async():
        return github(q["niche_software_releases"] // 2)
    gh = await safe("github", gh_async)
    facts = (form_d + filing_facts(comps) + fda_single + fda_lists + tr + ct + tn + gl + fr + nh + py + gh
             + enrichment(form_d, fda_single, q["enrichment_rows"])
             + honesty(form_d, fda_single, tr, q["honesty_traps"]))
    # exhaustive lists also from Form D: same day + industry + state
    groups: dict[tuple, list] = {}
    for f in form_d:
        m = re.search(r"\((.*?), (.*?); (.*?)\)", f["brief"])
        if m:
            groups.setdefault((f["published_date"], m.group(2), m.group(3)), []).append(f["entity"])
    for (day, state, ind), names in groups.items():
        if 2 <= len(names) <= 8:
            facts.append(fact("exhaustive_lists", "investor deal sourcing", f"{ind} {state} {day}",
                              {"companies[].name": "; ".join(sorted(set(names)))},
                              f"Deal sourcer wants EVERY non-fund {ind} company based in {state} that filed a private "
                              f"fundraising notice with the SEC on {day}. Ask for all company names.",
                              "https://efts.sec.gov/LATEST/search-index?forms=D", day,
                              "Complete list from the SEC filing index for one day.", list_schema={"companies": ["name"]},
                              variants="All names needed; 80% counts as correct. (Gold built from a sample; extra correct "
                              "names are fine.)"))
    OUT.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(facts, ensure_ascii=False, indent=1))
    return facts


def llm_pilot_candidates() -> list[dict]:
    """Tasks already researched (at cost) by the stopped LLM pilot; they go through the same filter."""
    out = []
    for p in (ROOT / "bench" / "hard" / "candidates").glob("*.json"):
        for t in json.loads(p.read_text()):
            if H._valid(t):
                t["question"] = t["task"]
                t["persona"] = t.get("customer_segment", "")
                t["source_url"] = " ".join(t.get("source_urls", []))
                out.append(t)
    return out


async def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--facts-only", action="store_true")
    ap.add_argument("--budget", type=float, default=300.0, help="stop LLM work past this spend")
    ap.add_argument("--concurrency", type=int, default=10)
    args = ap.parse_args()
    load_dotenv(str(ROOT / ".env"))
    facts = await build_facts()
    tp = OUT / "facts_topup.json"
    if not tp.exists():
        async with httpx.AsyncClient(timeout=60, follow_redirects=True) as http:
            new = await topup_facts(http)
        tp.write_text(json.dumps(new, ensure_ascii=False, indent=1))
    facts += json.loads(tp.read_text())
    print("facts per category:", {k: sum(1 for f in facts if f["category"] == k) for k in QUOTAS})
    if args.facts_only:
        for c in QUOTAS:
            ex = next((f for f in facts if f["category"] == c), None)
            if ex:
                print(f"\n[{c}] {ex['brief'][:200]}\n   gold={json.dumps(ex['gold'], ensure_ascii=False)[:200]}")
        return

    client = anthropic.AsyncAnthropic(max_retries=4)
    sem = asyncio.Semaphore(args.concurrency)
    done_path = OUT / "checked.jsonl"
    done = {}
    if done_path.exists():
        for line in done_path.read_text().splitlines():
            t = json.loads(line)
            done[t["key"]] = t

    async def check(f: dict, is_pilot: bool = False) -> dict | None:
        key = f.get("task") if is_pilot else f"{f['category']}|{f['entity']}|{json.dumps(f['gold'], sort_keys=True)}"
        if key in done:
            return done[key]
        if sum(H.SPEND.values()) > args.budget:
            return None
        async with sem:
            try:
                if not is_pilot:
                    q = await phrase(client, f)
                    if leaks(q, f["gold"]):
                        q = await phrase(client, f)
                        if leaks(q, f["gold"]):
                            return None
                    f["question"] = q
                    t = to_task(f)
                else:
                    t = f
                b = await H.baseline(client, t)
                s, mode, why = await grade(client, t, b)
            except Exception as exc:
                print(f"check failed: {exc!r}", flush=True)
                return None
        rec = {**f, **t, "key": key, "baseline_score": s, "baseline_answer": b["answer_text"][-500:],
               "failure_mode": mode, "why": why}
        with done_path.open("a") as fh:
            fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
        done[key] = rec
        return rec

    # Check per category in order of need, stopping once a category's quota is met.
    by_cat: dict[str, list] = {}
    for f in facts:
        by_cat.setdefault(f["category"], []).append(f)
    kept: dict[str, list] = {c: [] for c in QUOTAS}
    vstats: dict[str, list] = {}  # question type -> [tried, survived]; learned while running

    def worth_trying(f: dict) -> bool:
        tried, surv = vstats.get(variant(f), [0, 0])
        return not (tried >= 10 and surv / tried < 0.2)  # normal search keeps solving this type: stop paying for it

    async def run_cat(c: str):
        pool = by_cat.get(c, [])
        i = 0
        while i < len(pool) and len(kept[c]) < QUOTAS[c]:
            batch = [f for f in pool[i:i + 10] if worth_trying(f)]
            i += 10
            recs = await asyncio.gather(*(check(f) for f in batch))
            for f, r in zip(batch, recs):
                if r:
                    v = vstats.setdefault(variant(f), [0, 0])
                    v[0] += 1
                    v[1] += r["baseline_score"] < 1.0
            kept[c].extend(r for r in recs if r and r["baseline_score"] < 1.0)
        skipped = [k for k, (tr, sv) in vstats.items() if k.startswith(c + "/") and tr >= 10 and sv / tr < 0.2]
        if skipped:
            print(f"[learn] {c}: stopped generating {skipped} (normal search solves them)", flush=True)
        tried = sum(1 for f in by_cat.get(c, []) if f"{c}|{f['entity']}|{json.dumps(f['gold'], sort_keys=True)}" in done)
        print(f"[filter] {c:28} kept {min(len(kept[c]), QUOTAS[c])}/{QUOTAS[c]} (tried {tried}) "
              f"spend ${sum(H.SPEND.values()):.2f}", flush=True)
    await asyncio.gather(*(run_cat(c) for c in QUOTAS))
    pilot = [r for r in await asyncio.gather(*(check(t, True) for t in llm_pilot_candidates())) if r]
    pilot_kept = [r for r in pilot if r["baseline_score"] < 1.0]
    print(f"[filter] llm_pilot_candidates          kept {len(pilot_kept)}/{len(pilot)}")
    try:
        await write_learnings(client, list(done.values()))
        print(f"learnings -> {OUT / 'learnings.md'}")
    except Exception as exc:
        print(f"learnings failed: {exc!r}")

    rows = []
    for c in QUOTAS:
        for r in kept[c][: QUOTAS[c]]:
            rows.append(r)
    rows += pilot_kept
    out_rows = []
    for r in rows:
        gold = {g["field"]: g["value"] for g in r["gold"]}
        schema = ""
        if r.get("list_schema"):
            (arr, fields), = r["list_schema"].items()
            schema = json.dumps({"type": "object", "properties": {arr: {"type": "array", "items": {
                "type": "object", "properties": {f: {"type": "string"} for f in fields}}}}})
        out_rows.append({
            "id": str(len(out_rows) + 1), "category": r["category"], "persona": r.get("persona", ""),
            "task": r["task"], "output_fields": ", ".join(r["output_fields"]), "schema_json": schema,
            "input_data_json": r.get("input_rows_json", ""), "answerability": r["answerability"],
            "language": r.get("language", "en"), "why_hard": r.get("why_hard", ""),
            "gold_json": json.dumps(gold, ensure_ascii=False), "acceptable_variants": r.get("acceptable_variants", ""),
            "source_urls": r.get("source_url", ""), "published_date": r.get("published_date", ""),
            "baseline_score": r["baseline_score"],
            "recency": "recent_event" if (r.get("published_date") or "") >= d(45).isoformat() else "stable",
            "expected_behavior": "" if r["answerability"] == "answerable" else json.dumps(gold, ensure_ascii=False),
        })
    path = ROOT / "bench" / "tasks_v3.csv"
    with path.open("w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(out_rows[0]))
        w.writeheader()
        w.writerows(out_rows)
    print(f"\n{len(out_rows)} tasks -> {path}")
    print("spend:", {k: round(v, 2) for k, v in H.SPEND.items()}, "total", round(sum(H.SPEND.values()), 2))


if __name__ == "__main__":
    asyncio.run(main())
