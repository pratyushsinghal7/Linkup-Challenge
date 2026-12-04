"""Site memory: remember HOW to reach each website, not what it says.

For every site the agent manages to read, it stores (a few bytes per site, nothing goes stale):
  - which opening mode worked (plain / JavaScript / pro), so the next visit skips trial and error
  - how record addresses are built ("https://clinicaltrials.gov/study/{id}" for ids shaped NCT + 8 digits),
    learned whenever a page that opened contains an ID from the question or from the evidence

On a new question the agent then goes straight to the official record:
  1. IDs in the question (or found on a copycat page) + a remembered address pattern -> open the record
  2. the planner may propose the official record's address from its own knowledge; it is kept only if the
     page really opens and mentions the question's names/IDs, and then it is learned as a pattern
"""

from __future__ import annotations

import asyncio
import json
import pathlib
import re
import sqlite3
from typing import Any
from urllib.parse import quote, quote_plus, urljoin, urlparse

from . import sources as S

DIRECT_TIMEOUT = 35.0  # seconds allowed for speculative direct opens


def domain(url: str) -> str:
    h = urlparse(url).netloc.lower()
    return h[4:] if h.startswith("www.") else h


_TOKEN = re.compile(r"[A-Za-z0-9][A-Za-z0-9\-_.]{3,}[A-Za-z0-9]")
_DATE = re.compile(r"\d{4}-\d{2}-\d{2}|\d{1,2}[./]\d{1,2}[./]\d{2,4}")


def id_tokens(text: str) -> list[str]:
    """ID-like strings: at least two digits, not a date, amount, year or web address."""
    out = []
    for tok in _TOKEN.findall(text or ""):
        tok = tok.strip(".-_")
        digits = sum(c.isdigit() for c in tok)
        if digits < 2 or len(tok) < 5 or len(tok) > 40:
            continue
        if _DATE.fullmatch(tok) or re.fullmatch(r"(19|20)\d{2}", tok) or re.fullmatch(r"\d{1,3}([.,]\d{3})*([.,]\d+)?", tok):
            continue
        if "." in tok and re.search(r"\.(com|org|gov|io|ai|eu|fr|de|net|co)$", tok):
            continue
        if tok not in out:
            out.append(tok)
    return out[:12]


def shape(tok: str) -> str:
    """Generalise an ID into a pattern: K262286 -> K\\d{5,7}; 779573-2026 -> \\d{5,7}\\-\\d{3,5}."""
    out = ""
    for run in re.finditer(r"[A-Za-z]+|\d+|[^A-Za-z0-9]+", tok):
        s = run.group(0)
        if s.isdigit():
            out += rf"\d{{{len(s)}}}" if len(s) < 4 else rf"\d{{{len(s) - 1},{len(s) + 1}}}"
        elif s.isalpha():
            out += re.escape(s.upper()) if run.start() == 0 and len(s) <= 4 else rf"[A-Za-z]{{{len(s)}}}"
        else:
            out += re.escape(s)
    return out


def is_generic(id_regex: str) -> bool:
    """Digits-only shapes match too many things; they are used only on sites tied to the question."""
    return not re.search(r"[A-Z]", id_regex.replace(r"\d", ""))


class SiteMemory:
    def __init__(self, path: str | pathlib.Path = ".cache/site_memory.sqlite"):
        path = pathlib.Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(str(path), check_same_thread=False, timeout=30)
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.executescript("""
            CREATE TABLE IF NOT EXISTS modes (domain TEXT, mode TEXT, js INT, ok INT DEFAULT 0, fail INT DEFAULT 0,
                                              PRIMARY KEY (domain, mode, js));
            CREATE TABLE IF NOT EXISTS searches (domain TEXT PRIMARY KEY, template TEXT, hits INT DEFAULT 1);
            CREATE TABLE IF NOT EXISTS patterns (domain TEXT, template TEXT, id_regex TEXT, hits INT DEFAULT 1,
                                                 PRIMARY KEY (domain, template, id_regex));
        """)
        self.stats = {"mode_hits": 0, "pattern_urls": 0, "learned_patterns": 0, "search_urls": 0, "learned_searches": 0}

    # ---------------------------------------------------------------- opening modes
    def record_open(self, dom: str, mode: str, js: bool, ok: bool) -> None:
        col = "ok" if ok else "fail"
        self.db.execute(f"INSERT INTO modes (domain, mode, js, {col}) VALUES (?,?,?,1) "
                        f"ON CONFLICT(domain, mode, js) DO UPDATE SET {col}={col}+1", (dom, mode, int(js)))
        self.db.commit()

    def best_mode(self, dom: str) -> tuple[str, bool] | None:
        row = self.db.execute("SELECT mode, js FROM modes WHERE domain=? AND ok>0 ORDER BY ok-fail DESC, "
                              "(mode='pro')+js ASC LIMIT 1", (dom,)).fetchone()
        return (row[0], bool(row[1])) if row else None

    # ---------------------------------------------------------------- address patterns
    def learn(self, url: str, tokens: list[str]) -> None:
        for tok in tokens:
            i = url.lower().find(tok.lower())
            if i < 0 or len(tok) < 5:
                continue
            template = url[:i] + "{id}" + url[i + len(tok):]
            if template.count("{id}") != 1 or "?" in template.split("{id}")[1][:0]:
                continue
            cur = self.db.execute("INSERT INTO patterns VALUES (?,?,?,1) ON CONFLICT(domain, template, id_regex) "
                                  "DO UPDATE SET hits=hits+1", (domain(url), template, shape(tok)))
            self.stats["learned_patterns"] += cur.rowcount > 0
        self.db.commit()

    def urls_for(self, tokens: list[str], allowed: set[str]) -> list[str]:
        rows = self.db.execute("SELECT domain, template, id_regex FROM patterns ORDER BY hits DESC").fetchall()
        out: list[str] = []
        for tok in tokens:
            for dom, template, rx in rows:
                if not re.fullmatch(rx, tok, re.I):
                    continue
                if is_generic(rx) and not any(dom == a or dom.endswith("." + a) or a.endswith("." + dom) for a in allowed):
                    continue
                url = template.replace("{id}", tok)
                if url not in out:
                    out.append(url)
        self.stats["pattern_urls"] += len(out)
        return out[:4]

    # ---------------------------------------------------------------- the site's own search address
    def learn_search(self, url: str, q: str) -> None:
        """Remember how this site's search address is built, e.g. https://pypi.org/search/?q={q+}."""
        for enc, mark in ((quote_plus(q), "{q+}"), (quote(q), "{q%}")):
            i = url.find(enc) if enc else -1
            after = url[i + len(enc): i + len(enc) + 1] if i >= 0 else "x"
            if i >= 0 and after in ("", "&", "#", "/"):  # the name must be the whole search term, nothing appended
                self.db.execute("INSERT INTO searches VALUES (?,?,1) ON CONFLICT(domain) DO UPDATE SET "
                                "template=excluded.template, hits=hits+1", (domain(url), url.replace(enc, mark)))
                self.db.commit()
                self.stats["learned_searches"] += 1
                return

    def search_urls(self, q: str, allowed: set[str]) -> list[str]:
        if not q:
            return []
        out = []
        for dom, template in self.db.execute("SELECT domain, template FROM searches ORDER BY hits DESC"):
            if any(dom == a or dom.endswith("." + a) or a.endswith("." + dom) for a in allowed):
                out.append(template.replace("{q+}", quote_plus(q)).replace("{q%}", quote(q)))
        self.stats["search_urls"] += len(out)
        return out[:2]

    def summary(self) -> dict:
        return {"search_addresses": self.db.execute("SELECT COUNT(*) FROM searches").fetchone()[0],
                "sites": self.db.execute("SELECT COUNT(DISTINCT domain) FROM modes WHERE ok>0").fetchone()[0],
                "patterns": self.db.execute("SELECT COUNT(*) FROM patterns").fetchone()[0], **self.stats}


# -------------------------------------------------------------------- agent hooks
def _allowed_domains(r) -> set[str]:
    doms = set(S.authority_domains(r.task)) | S.entity_domains(r.task)
    if r.plan:
        doms |= {d.lower().removeprefix("www.") for d in r.plan.get("official_sites", []) if "." in d}
    doms |= {s.domain for s in r.ledger.sources.values()}
    return doms


def memory_urls(r, extra_text: str = "") -> list[str]:
    mem = getattr(r, "site_memory", None)
    if mem is None:
        return []
    return [u for u in mem.urls_for(id_tokens(r.task + " " + extra_text), _allowed_domains(r))
            if u not in r.ledger.fetched_urls]


async def _open(r, urls: list[str], why: str) -> None:
    urls = [u for u in dict.fromkeys(urls) if u.startswith("http") and u not in r.ledger.fetched_urls][:3]
    if not urls:
        return
    r.tracer.note("sitemem:open", why=why, urls=urls)
    try:
        await asyncio.wait_for(r._fetch(urls), DIRECT_TIMEOUT)
    except asyncio.TimeoutError:
        r.tracer.note("sitemem:timeout", urls=urls)


async def open_direct(r) -> None:
    """Right after planning: remembered record addresses for IDs in the question + the planner's proposals."""
    urls = memory_urls(r)
    if r.plan:
        urls += [u for u in r.plan.get("direct_urls", []) if isinstance(u, str)]
    await _open(r, urls, "question")


_LINK = re.compile(r"\[([^\]]{1,200})\]\((https?://[^)\s]+|/[^)\s]*)\)")


def _official_only(r) -> set[str]:
    doms = set(S.authority_domains(r.task))
    if r.plan:
        doms |= {d.lower().removeprefix("www.") for d in r.plan.get("official_sites", []) if "." in d}
    return doms


async def site_search(r) -> None:
    """Use the official site's own search box: open its search-results page for the name in the question,
    then follow the result links that mention the question's names or IDs to the record itself."""
    from .ideas import _GENERIC, strong_keys
    mem = getattr(r, "site_memory", None)
    plan = r.plan or {}
    name = (plan.get("entity_name") or plan.get("subject") or "").strip()
    official = _official_only(r)
    urls = mem.search_urls(name, official) if (mem is not None and name) else []
    proposed = [u for u in plan.get("site_search_urls", []) if isinstance(u, str) and u.startswith("http")]
    urls = list(dict.fromkeys(urls + proposed))[:2]
    urls = [u for u in urls if u not in r.ledger.fetched_urls]
    if not urls:
        return
    await _open(r, urls, "site-search")
    keys = {k for k in strong_keys(r.task) if k not in _GENERIC and len(k) >= 3}
    nn = lambda s: re.sub(r"[^a-z0-9]", "", s.lower())  # noqa: E731
    follow: list[tuple[int, str]] = []
    for url in urls:
        sid = r.ledger._by_url.get(url.rstrip("/"))
        src = r.ledger.sources.get(sid) if sid else None
        if src is None or src.kind != "page":
            continue
        if name and nn(name)[:12] in nn(src.content) and mem is not None:
            mem.learn_search(url, name)  # the address format works on this site: remember it
        for text, href in _LINK.findall(src.content):
            link = urljoin(url, href)
            if domain(link) != domain(url) or link in r.ledger.fetched_urls:
                continue
            if urlparse(link).path.rstrip("/") == urlparse(url).path.rstrip("/"):
                continue  # same page with other parameters: paging, sorting, filters
            score = sum(1 for k in keys if k in nn(text + " " + link))
            if score:
                follow.append((score, link))
    follow.sort(reverse=True)
    links = list(dict.fromkeys(l for _, l in follow))[:2]
    r.tracer.note("sitemem:site-search", urls=urls, opened=[u for u in urls if r.ledger._by_url.get(u.rstrip("/"))],
                  followed=links)
    if links:
        await _open(r, links, "site-search-result")


ROUTE_SCHEMA = {"type": "object", "properties": {"urls": {"type": "array", "items": {"type": "string"}}},
                "required": ["urls"], "additionalProperties": False}
ROUTE_SYSTEM = """\
You know how official registries, government databases, filing systems and package indexes build the web
addresses of their record pages. Given a research question and the IDs found so far, return up to 2 exact
addresses of the OFFICIAL record page for this question (not aggregators, not search engines). Build them
only from IDs given to you and only when you are confident of the address format; otherwise return an empty
list. Never invent an ID."""


async def hop_from_evidence(r) -> None:
    """After the first read: IDs that a copy site revealed -> the official record's own page."""
    from .ideas import tier
    official = {e.slot for e in r.ledger.evidence if tier(r, r.ledger.sources[e.source_id]) >= 3}
    if all(s in official for s in r.slots):
        return
    ev_text = " ".join(f"{e.value} {e.quote}" for e in r.ledger.evidence)
    tokens = id_tokens(r.task + " " + ev_text)
    if not tokens:
        return
    urls = memory_urls(r, ev_text)
    if not urls:
        doms = sorted(_allowed_domains(r))[:25]
        try:
            out = await r.llm.json(r.tracer, step="route", model="claude-haiku-5-5", system=ROUTE_SYSTEM,
                                   user=f"Question:\n{r.task}\n\nIDs found so far: {tokens}\n"
                                        f"Sites seen in search results: {doms}",
                                   schema=ROUTE_SCHEMA, effort="low", max_tokens=1000)
            urls = [u for u in out.get("urls", []) if any(t.lower() in u.lower() for t in tokens)]
        except Exception as exc:  # noqa: BLE001
            r.tracer.note("route:failed", error=str(exc))
            return
    if urls:
        before = len(r.ledger.evidence)
        await _open(r, urls, "evidence-ids")
        await r._extract()
        gained = len(r.ledger.evidence) - before
        if gained == 0:
            gained = await _retry_strong(r, urls[:2])
        r.tracer.note("sitemem:hop", urls=urls[:3], newEvidence=gained)


async def _retry_strong(r, urls: list[str]) -> int:
    """A page that opened but gave nothing is often an empty frame: retry once in the strongest mode."""
    mem = getattr(r, "site_memory", None)
    before = len(r.ledger.evidence)
    for url in urls:
        known = mem.best_mode(domain(url)) if mem else None
        if known == ("pro", True) or domain(url) not in {s.domain for s in r.ledger.sources.values() if s.kind == "page"}:
            continue
        try:
            md = await asyncio.wait_for(r.linkup.fetch(r.tracer, url, render_js=True, step="fetch:retry:pro:js",
                                                       mode="pro"), 30)
        except asyncio.TimeoutError:
            md = None
        if not md:
            continue
        old = next((s for s in r.ledger.sources.values() if s.url.rstrip("/") == url.rstrip("/")), None)
        if old is not None and len(md) <= len(old.content) * 1.15:
            continue
        src, _ = r.ledger.add_source(url, "", md, None, "page", None)
        r.dirty.add(src.id)
        n0 = len(r.ledger.evidence)
        await r._extract()
        if len(r.ledger.evidence) > n0 and mem is not None and known:
            mem.record_open(domain(url), known[0], known[1], False)  # the remembered mode returned a frame
            mem.record_open(domain(url), known[0], known[1], False)
            mem.record_open(domain(url), "pro", True, True)
            mem.record_open(domain(url), "pro", True, True)
            mem.record_open(domain(url), "pro", True, True)
    return len(r.ledger.evidence) - before


def after_open(r, url: str, mode: str | None, js: bool, ok: bool, evidence_text: str = "") -> None:
    """Called by the page opener: remember what worked, and learn the address pattern."""
    mem: Any = getattr(r, "site_memory", None)
    if mem is None:
        return
    if mode is not None:
        mem.record_open(domain(url), mode, js, ok)
    if ok:
        mem.learn(url, id_tokens(r.task + " " + " ".join(f"{e.value}" for e in r.ledger.evidence) + " " + evidence_text))


def dump(mem: SiteMemory) -> str:
    rows = mem.db.execute("SELECT domain, template, id_regex, hits FROM patterns ORDER BY hits DESC LIMIT 40").fetchall()
    modes = mem.db.execute("SELECT domain, mode, js, ok, fail FROM modes WHERE ok>0 ORDER BY ok DESC LIMIT 40").fetchall()
    return json.dumps({"patterns": rows, "modes": modes}, indent=1)
