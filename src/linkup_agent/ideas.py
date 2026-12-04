"""Experimental features from the paper review (.context/papers/synthesis.md), switchable one at a time.

Each feature is a name in RunRequest.features and applies to the default research loop (agent.Researcher):

  indep         count copying sources once (truth discovery / copy detection, Dong et al. 2009): a field is
                settled only by an official source or by 2+ independent source groups; the writer sees how many
                independent sources back each value
  verify_stop   check every condition of the question before stopping (BATS): a checker marks each field
                done / not done against the question's conditions; not-done fields get another round
  open_pages    open the most promising full pages (CRAG / Pandora's box): official or evidence-bearing
                snippets are fetched and read, instead of answering from previews
  ranked_table  the writer chooses from a ranked table of candidate values per field (Search-o1, RARR);
                code overrides a choice that is clearly worse-supported than the top candidate
  prefilter     drop results that don't mention the question's names/IDs and trim snippets to the relevant
                lines before the model reads them (cascade ranking / LLMLingua / Selective Context)
  list_slices   find-all questions: search several slices in parallel, stop when a round adds nothing new
                (WideSearch / ParallelSearch / high-recall stopping rules)
  parallel      remove waits between steps (read the first results while later searches run) and hedge slow
                search calls with a duplicate (LLMCompiler / The Tail at Scale)
"""

from __future__ import annotations

import asyncio
import re
from collections import defaultdict
from difflib import SequenceMatcher
from typing import Any

from . import sources as S

FEATURES = {"indep", "verify_stop", "open_pages", "ranked_table", "prefilter", "list_slices", "parallel",
            "fetch_ladder", "site_memory", "site_search"}

_STOP = set("""the a an of in on at to for and or with by from is was are were what which who whom whose when
where how why does did do this that these those its it as be been their his her our your ask find give tell
latest recent recently current new most please could would can name list each every all about into than then
le la les de des du et en un une der die das und ein eine el los las del y il di per que""".split())


def _n(s: Any) -> str:
    return re.sub(r"[^a-z0-9]", "", str(s).lower())


# ------------------------------------------------------------------ shared helpers
def task_keys(task: str) -> set[str]:
    toks = re.findall(r"[A-Za-zÀ-ÿ0-9][\w\-.']{2,}", task)
    return {_n(x) for x in toks if x.lower() not in _STOP and (x[0].isupper() or any(c.isdigit() for c in x)
                                                                or len(x) >= 8)} - {""}


def relevance(src, keys: set[str]) -> int:
    text = _n(src.title + " " + src.url + " " + src.content[:6000])
    return sum(1 for k in keys if k and k in text)


def tier(r, src) -> int:
    if getattr(src, "kind", "") == "cache":
        return src.tier
    return S.trust_tier(src.url, S.entity_domains(r.task))


def same_value(a: str, b: str) -> bool:
    from .agent_spec import same_value as sv
    return sv(a, b)


def copy_groups(r, evs) -> dict[str, int]:
    """Union-find over sources: same site, or near-identical quote text => same group (one copying another)."""
    ids = list({e.source_id for e in evs})
    parent = {i: i for i in ids}

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    quotes = {e.source_id: _n(e.quote) for e in evs}
    for a_i, a in enumerate(ids):
        for b in ids[a_i + 1:]:
            sa, sb = r.ledger.sources[a], r.ledger.sources[b]
            same = sa.domain == sb.domain
            if not same and quotes[a] and quotes[b]:
                same = SequenceMatcher(None, quotes[a], quotes[b]).ratio() >= 0.85
            if same:
                parent[find(a)] = find(b)
    roots = {}
    return {i: roots.setdefault(find(i), len(roots)) for i in ids}


def candidates(r, slot: str) -> list[dict]:
    """Candidate values for a field, clustered loosely, with independent support and best trust tier."""
    evs = [e for e in r.ledger.evidence if e.slot == slot]
    groups = copy_groups(r, evs)
    cands: list[dict] = []
    for e in evs:
        src = r.ledger.sources[e.source_id]
        t = tier(r, src)
        for c in cands:
            if (e.entity or "") == c["entity"] and same_value(e.value, c["value"]):
                break
        else:
            c = {"entity": e.entity or "", "value": e.value, "groups": set(), "tiers": [], "ids": [], "dates": []}
            cands.append(c)
        if t >= 1:  # copycat sites never add independent support
            c["groups"].add(groups[e.source_id])
        c["tiers"].append(t)
        c["ids"].append(e.id)
        if src.published_at:
            c["dates"].append(src.published_at)
    for c in cands:
        c["support"] = len(c["groups"])
        c["best_tier"] = max(c["tiers"])
        c["newest"] = max(c["dates"]) if c["dates"] else ""
    cands.sort(key=lambda c: (c["best_tier"] >= 3, c["support"], c["best_tier"], c["newest"]), reverse=True)
    return cands


def settled_slots(r) -> set[str]:
    out = set()
    for slot in r.slots:
        cs = candidates(r, slot)
        if not cs:
            continue
        top = cs[0]
        rival = max((c["support"] for c in cs[1:] if c["entity"] == top["entity"]), default=0)
        if top["best_tier"] >= 3 or (top["support"] >= 2 and rival <= 1):
            out.add(slot)
    return out


# ------------------------------------------------------------------ 2: verify_stop
CHECK_SCHEMA = {
    "type": "object",
    "properties": {"fields": {"type": "array", "items": {
        "type": "object",
        "properties": {"field": {"type": "string"}, "done": {"type": "boolean"}, "problem": {"type": "string"},
                       "next_step": {"type": "string"}},
        "required": ["field", "done", "problem", "next_step"], "additionalProperties": False}}},
    "required": ["fields"], "additionalProperties": False,
}
CHECK_SYSTEM = """\
You check whether a research agent may stop. Today is {date}. List every condition the question puts on
the answer (which entity exactly, place, date window, "latest/current", record type, ID format, units).
For each field, mark done=true only if the evidence satisfies ALL conditions: it is about the right entity,
it is the latest/current value when asked, it comes from the official record or from sources that are not
copies of each other, and nothing credible contradicts it. Otherwise done=false, say the problem in a few
words, and give one concrete next step (e.g. 'search ted.europa.eu for the notice number', 'open the
reporter.nih.gov project page')."""


async def unsatisfied(r) -> list[str]:
    import json
    ev = [{"field": e.slot, "entity": e.entity, "value": e.value,
           "source": r.ledger.sources[e.source_id].domain,
           "trust": S.TIER_NAME[tier(r, r.ledger.sources[e.source_id])],
           "published": r.ledger.sources[e.source_id].published_at, "quote": e.quote[:200]}
          for e in r.ledger.evidence]
    user = (f"Question:\n{r.task}\n\nFields: {r.slots}\n\nEvidence:\n{json.dumps(ev, ensure_ascii=False)[:14000]}")
    try:
        out = await r.llm.json(r.tracer, step="check", model=r.preset.worker_model,
                               system=CHECK_SYSTEM.format(date=r.date), user=user, schema=CHECK_SCHEMA,
                               effort="low", max_tokens=4000)
    except Exception as exc:  # noqa: BLE001
        r.tracer.note("check:failed", error=str(exc))
        return r.ledger.missing_slots(r.slots)
    notdone = [f for f in out["fields"] if not f["done"]]
    r.extra_reflect_notes = "\n".join(f"- {f['field']}: {f['problem']} -> {f['next_step']}" for f in notdone)
    r.tracer.note("check:result", notDone=[f["field"] for f in notdone], notes=r.extra_reflect_notes[:500])
    names = {f["field"] for f in notdone}
    return [s for s in r.slots if s in names or re.sub(r"\[\d+\]", "[]", s) in names] or \
        ([s for s in r.slots][:1] if notdone else [])


# ------------------------------------------------------------------ 3: open_pages
async def open_pages(r, n: int = 2) -> None:
    keys = task_keys(r.task)
    with_ev = {e.source_id for e in r.ledger.evidence}
    cands = []
    for s in r.ledger.sources.values():
        if s.kind != "snippet" or s.url in r.ledger.fetched_urls:
            continue
        rel = relevance(s, keys)
        t = tier(r, s)
        if rel == 0 or t == 0:
            continue
        if t >= 3 or s.id in with_ev:
            cands.append(((t >= 3) * 3 + (s.id in with_ev) * 2 + min(rel, 3), s.url))
    cands.sort(reverse=True)
    urls = [u for _, u in cands[:n]]
    if urls:
        r.tracer.note("open_pages", urls=urls)
        await r._fetch(urls)
        await r._extract()


# ------------------------------------------------------------------ 5: prefilter
_QWORDS = {"what", "which", "who", "when", "where", "how", "ask", "give", "find", "list", "name", "tell", "please",
           "could", "can", "the", "for", "our", "i'm", "we", "a", "an", "in", "is", "are", "was"}


def strong_keys(task: str) -> set[str]:
    """Names, IDs and numbers from the question: tokens with digits, and capitalised words not at a sentence start."""
    out = set()
    for m in re.finditer(r"[A-Za-zÀ-ÿ0-9][\w\-.&']{2,}", task):
        w = m.group(0).strip(".")
        prev = task[max(0, m.start() - 2):m.start()]
        sentence_start = m.start() == 0 or prev.strip() in (".", "?", "!", ":") or prev.endswith("\n")
        if any(c.isdigit() for c in w) and len(_n(w)) >= 3:
            out.add(_n(w))
        elif w[0].isupper() and not sentence_start and w.lower() not in _QWORDS and len(w) >= 3:
            out.add(_n(w))
    return out - {""}


_GENERIC = {"llc", "inc", "ltd", "gmbh", "corp", "corporation", "company", "usd", "eur", "sec", "form", "new",
            "other", "technology", "street", "ceo", "cfo", "cto", "ais", "plc", "group", "holdings", "the", "fda",
            "nih", "ted", "eu", "us", "usa", "pypi", "github", "python", "trust", "fund", "partners", "services"}


def prefilter(r, srcs: list) -> list:
    keys = {k for k in strong_keys(r.task) if k not in _GENERIC and len(k) >= 3}
    if not keys:
        return srcs
    need = 2 if len(keys) >= 3 else 1

    def hits(text: str) -> int:
        tn = _n(text)
        return sum(1 for k in keys if k in tn)
    kept = [s for s in srcs if s.kind != "snippet" or hits(s.title + " " + s.url + " " + s.content[:6000]) >= need]
    if not kept:
        return srcs
    # Near-duplicate copies: keep the most trusted copy of each text, drop the rest.
    kept.sort(key=lambda s: (s.kind != "snippet", tier(r, s)), reverse=True)
    uniq, sigs = [], []
    for s in kept:
        sig = _n(s.content[:1500])
        if s.kind == "snippet" and any(SequenceMatcher(None, sig, o).quick_ratio() > 0.9 and
                                       SequenceMatcher(None, sig, o).ratio() > 0.85 for o in sigs):
            continue
        uniq.append(s)
        sigs.append(sig)
    kept = uniq
    # Copycat sites are read only when there are fewer than 5 better sources.
    better = [s for s in kept if tier(r, s) >= 1]
    if len(better) >= 5:
        kept = better
    dropped = len(srcs) - len(kept)
    trimmed_n = 0
    for s in kept:
        if s.kind == "snippet" and len(s.content) > 1200:
            lines = s.content.split("\n")
            hit = {i for i, line in enumerate(lines) if hits(line) > 0}
            keep = sorted({j for i in hit for j in (i - 2, i - 1, i, i + 1, i + 2) if 0 <= j < len(lines)})
            trimmed = "\n".join(lines[j] for j in keep)
            if 300 < len(trimmed) < 0.8 * len(s.content):
                s.read_text = trimmed  # the reader sees this; quotes are still checked against full content
                trimmed_n += 1
    r.tracer.note("prefilter", dropped=dropped, kept=len(kept), trimmed=trimmed_n, keys=sorted(keys)[:12])
    return kept


# ------------------------------------------------------------------ 6: list_slices
SLICE_SCHEMA = {
    "type": "object",
    "properties": {"slices": {"type": "array", "items": {
        "type": "object", "properties": {"q": {"type": "string"}, "site": {"type": "string"}},
        "required": ["q", "site"], "additionalProperties": False}}},
    "required": ["slices"], "additionalProperties": False,
}
SLICE_SYSTEM = """\
A research agent must find ALL items matching a list question. Today is {date}. Split the search space into
up to 4 non-overlapping slices (e.g. by month/week of the date window, region, sub-type, or the official
registry's own listing pages) and write one search query per slice that would surface items in that slice.
Name the official site that publishes these records in `site` (a bare domain) or "" if none. Do not repeat
items already found; aim the slices at items likely still missing."""


async def list_slices(r, rounds: int = 3) -> None:
    from .agent import _Query

    def items() -> set[str]:
        return {_n(e.entity or e.value)[:40] for e in r.ledger.evidence}

    for rnd in range(rounds):
        before = items()
        found = sorted({e.entity or e.value for e in r.ledger.evidence})[:40]
        try:
            out = await r.llm.json(r.tracer, step="slices", model="claude-haiku-5-5",
                                   system=SLICE_SYSTEM.format(date=r.date),
                                   user=f"Question:\n{r.task}\n\nItems already found: {found}", schema=SLICE_SCHEMA,
                                   effort="low", max_tokens=2000)
        except Exception as exc:  # noqa: BLE001
            r.tracer.note("slices:failed", error=str(exc))
            return
        jobs = []
        for sl in out["slices"][:4]:
            q = sl["q"].strip()
            if not q:
                continue
            jobs.append(r._search_round([_Query(q, "standard", f"search:slice{rnd + 1}")]))
            site = sl["site"].strip().lower().removeprefix("https://").removeprefix("www.").strip("/")
            if site and "." in site:
                jobs.append(_site_search(r, q, site, rnd))
        await asyncio.gather(*jobs)
        await r._extract()
        new = items() - before
        r.tracer.note("slices:round", round=rnd + 1, newItems=len(new), total=len(items()))
        if not new:
            return


async def _site_search(r, q: str, site: str, rnd: int) -> None:
    rows = await r.linkup.search(r.tracer, q, depth="standard", max_results=r.preset.results_per_search,
                                 step=f"search:slice{rnd + 1}:site", include_domains=[site])
    for row in rows:
        src, new = r.ledger.add_source(row.get("url", ""), row.get("name", ""), row.get("content", ""),
                                       row.get("publishedAt"), "snippet", q)
        if new:
            r.dirty.add(src.id)


# ------------------------------------------------------------------ 7: parallel (hedged search)
class HedgedLinkup:
    """Send a duplicate search when the first hasn't answered within `after` seconds; keep the first reply."""

    def __init__(self, inner, after: float = 3.0):
        self.inner, self.after = inner, after

    async def search(self, tracer, q, **kw):
        t1 = asyncio.create_task(self.inner.search(tracer, q, **kw))
        done, _ = await asyncio.wait({t1}, timeout=self.after)
        if done:
            return t1.result()
        tracer.note("hedge", query=q[:80])
        kw2 = {**kw, "step": kw.get("step", "search") + ":hedge"}
        t2 = asyncio.create_task(self.inner.search(tracer, q, **kw2))
        done, pending = await asyncio.wait({t1, t2}, return_when=asyncio.FIRST_COMPLETED)
        for p in pending:
            p.cancel()
        return next(iter(done)).result()

    def __getattr__(self, name):
        return getattr(self.inner, name)


# ------------------------------------------------------------------ 4: ranked_table
RANK_NOTE = """
A ranked table of candidate values per field is provided (rank 1 = best supported: official source first,
then the number of INDEPENDENT sources, then trust, then recency). Use the rank-1 value unless it is clearly
about a different entity/record or is outdated relative to another candidate; never pick a value with less
independent support just because more pages repeat it."""


def ranked_table(r) -> tuple[str, dict[str, list[dict]]]:
    import json
    table, raw = {}, {}
    for slot in r.slots:
        cs = candidates(r, slot)
        if not cs:
            continue
        raw[slot] = cs
        table[slot] = [{"rank": i + 1, "value": c["value"], "entity": c["entity"] or None,
                        "independent_sources": c["support"], "best_trust": S.TIER_NAME[c["best_tier"]],
                        "newest_date": c["newest"] or None, "evidence_ids": c["ids"][:6]}
                       for i, c in enumerate(cs[:5])]
    return "\n\nCandidate values per field:\n" + json.dumps(table, ensure_ascii=False, indent=1), raw


def enforce_ranked(r, draft: dict, raw: dict[str, list[dict]]) -> None:
    data = draft.get("data") if isinstance(draft, dict) else None
    if not isinstance(data, dict):
        return
    for slot, cs in raw.items():
        if "[" in slot or "." in slot or slot not in data or not cs:
            continue
        top, chosen = cs[0], data.get(slot)
        if chosen in (None, "") or same_value(str(chosen), top["value"]):
            continue
        mine = next((c for c in cs if same_value(str(chosen), c["value"])), None)
        better = mine is None or (top["best_tier"] > mine["best_tier"]) or \
            (top["best_tier"] == mine["best_tier"] and top["support"] > mine["support"])
        if better and (top["support"] >= 2 or top["best_tier"] >= 3):
            r.tracer.note("ranked:override", field=slot, chosen=str(chosen)[:80], top=top["value"][:80])
            data[slot] = top["value"]
            for g in draft.get("grounding", []):
                if g["field"] == slot:
                    g["evidence_ids"] = top["ids"][:4]


# ------------------------------------------------------------------ fetch_ladder (general, any website)
# Many sites return an error, a "prove you are human" page, or an empty frame that fills in later with
# JavaScript. Open cheaply first and step up only when the page looks unusable:
#   plain ($0.001) -> JavaScript ($0.005) -> pro ($0.005) -> pro + JavaScript ($0.01)
LADDER = [("standard", False), ("standard", True), ("pro", False), ("pro", True)]
_BLOCK = re.compile(r"(?i)(captcha|verify you are (a )?human|are you a robot|enable javascript|access denied|"
                    r"just a moment|checking your browser|unusual traffic)")


def page_usable(md: str | None, keys: set[str]) -> bool:
    if not md or len(md) < 1500:
        return False
    if len(md) < 6000 and _BLOCK.search(md):
        return False
    if keys:
        body = _n(md[:60000])
        if not any(k in body for k in keys):
            return False  # frame without the record: none of the question's names/IDs appear
    return True


async def fetch_ladder(r, url: str, step: str = "fetch", cache: Any = None) -> str | None:
    from . import sitemem
    keys = {k for k in strong_keys(r.task) if k not in _GENERIC and len(k) >= 3}
    mem = getattr(r, "site_memory", None)
    ladder = list(LADDER)
    known = mem.best_mode(sitemem.domain(url)) if mem is not None else None
    if known and known in ladder:  # remembered: go straight to the mode that worked last time
        ladder.remove(known)
        ladder.insert(0, known)
        mem.stats["mode_hits"] += 1
    best = None
    t0 = r.tracer.now_ms()
    for i, (mode, js) in enumerate(ladder):
        if i and r.tracer.now_ms() - t0 > 20000:  # time-box: never spend more than ~20s stepping up on one page
            break
        kw = {"cache": cache} if cache is not None else {}
        try:
            md = await asyncio.wait_for(
                r.linkup.fetch(r.tracer, url, render_js=js, step=f"{step}:{mode}{':js' if js else ''}",
                               mode=mode, **kw), 30 if mode == "pro" else 15)
        except asyncio.TimeoutError:
            r.tracer.note("fetch:timeout", url=url, mode=mode, js=js)
            md = None
        if md and (best is None or len(md) > len(best)):
            best = md
        if page_usable(md, keys):
            if i or known:
                r.tracer.note("fetch_ladder", url=url, usedMode=mode, js=js, attempts=i + 1, remembered=bool(known))
            sitemem.after_open(r, url, mode, js, True)
            return md
        err = getattr(r.linkup, "fetch_errors", {}).get(url, "")
        if "NOT_FOUND" in err:  # the address does not exist: no point trying other modes
            break
        if r.tracer.over_budget(0.9):
            break
    r.tracer.note("fetch_ladder", url=url, usedMode=None, attempts=len(ladder), bestChars=len(best or ""))
    if mem is not None and best is None:
        mem.record_open(sitemem.domain(url), "standard", False, False)
    return best
