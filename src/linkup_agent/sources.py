"""Where facts officially live, and how much to trust a source.

Three cheap stand-ins for "go to the official record":
  1. a source map: kinds of facts -> the official site(s) that publish them
  2. record addresses: an identifier in the question/evidence -> the record's URL
  3. trust tiers by kind of site, adjusted by what we learn over time (cache.py)
"""

from __future__ import annotations

import re
from urllib.parse import urlparse

# --------------------------------------------------------------- source map
# Each entry: words that signal the kind of fact -> official domains to search.
SOURCE_MAP: list[tuple[tuple[str, ...], tuple[str, ...]]] = [
    (("federal contract", "award id", "contract award", "government contract", "usaspending"),
     ("usaspending.gov", "sam.gov")),
    (("nih grant", "nih ", "research grant", "grant number", "r01", "principal investigator"),
     ("reporter.nih.gov",)),
    (("clinical trial", "clinical study", "nct", "registered a new study", "trial phase", "enrollment"),
     ("clinicaltrials.gov",)),
    (("510(k)", "fda clearance", "fda cleared", "device clearance", "premarket"),
     ("accessdata.fda.gov", "fda.gov")),
    (("python package", "pypi", "pip install"), ("pypi.org",)),
    (("npm package",), ("npmjs.com",)),
    (("github", "release tag", "latest release"), ("github.com",)),
    (("tender", "ausschreibung", "appel d'offres", "licitación", "gara d'appalto", "aanbesteding", "upphandling",
      "przetarg", "zakázk", "concurso público", "ted notice", "bid deadline"), ("ted.europa.eu",)),
    (("sec filing", "10-k", "10-q", "8-k", "form d", "private fundraise", "fundraising notice", "raised", "offering",
      "balance sheet", "cik"), ("sec.gov",)),
    (("siren", "siret", "kbis", "rcs", "registre", "dirigeants", "société"),
     ("annuaire-entreprises.data.gouv.fr", "infogreffe.fr", "pappers.fr")),
    (("companies house", "company number"), ("find-and-update.company-information.service.gov.uk",)),
    (("handelsregister", "hrb", "gmbh"), ("handelsregister.de", "northdata.com")),
    (("lei", "ultimate parent", "parent company", "legal entity identifier"), ("gleif.org", "lei-lookup.com")),
    (("patent",), ("patents.google.com", "uspto.gov", "epo.org")),
]

# Identifier -> official record address.
RECORD_URLS: list[tuple[re.Pattern, str]] = [
    (re.compile(r"\b(NCT\d{8})\b"), "https://clinicaltrials.gov/study/{0}"),
    (re.compile(r"\b(K\d{6})\b"), "https://www.accessdata.fda.gov/scripts/cdrh/cfdocs/cfpmn/pmn.cfm?ID={0}"),
    (re.compile(r"\b(\d{5,6}-20\d{2})\b"), "https://ted.europa.eu/en/notice/-/detail/{0}"),
    (re.compile(r"(?i)\bpython package ['\"‘“]([A-Za-z0-9_.\-]+)['\"’”]"), "https://pypi.org/project/{0}/"),
    (re.compile(r"(?i)\bgithub(?: project| repo(?:sitory)?)? ([A-Za-z0-9_.\-]+/[A-Za-z0-9_.\-]+)"),
     "https://github.com/{0}/releases/latest"),
    (re.compile(r"(?i)\bSIREN\D{0,12}(\d{9})\b"), "https://annuaire-entreprises.data.gouv.fr/entreprise/{0}"),
]

# ------------------------------------------------------------------- trust
OFFICIAL_SUFFIXES = (".gov", ".gov.uk", ".gouv.fr", ".europa.eu", ".admin.ch", ".bund.de", ".go.jp", ".gc.ca",
                     ".gov.au", ".govt.nz", ".gob.es", ".gov.it", ".overheid.nl", ".mil")
OFFICIAL_DOMAINS = {d for _, ds in SOURCE_MAP for d in ds} | {
    "sec.gov", "pypi.org", "npmjs.com", "crates.io", "rubygems.org", "nuget.org", "gleif.org", "search.gleif.org",
    "data.gouv.fr", "insee.fr", "who.int", "worldbank.org", "imf.org", "oecd.org"}
REPUTABLE = {"reuters.com", "bloomberg.com", "ft.com", "wsj.com", "apnews.com", "bbc.co.uk", "bbc.com",
             "nytimes.com", "cnbc.com", "techcrunch.com", "theverge.com", "wikipedia.org", "businesswire.com",
             "prnewswire.com", "globenewswire.com", "nature.com", "science.org", "lemonde.fr", "handelsblatt.com",
             "fiercebiotech.com", "statnews.com", "nikkei.com"}
# Sites that copy, scrape or re-sell other sites' data (often stale or rounded), and social networks.
COPYCAT_HINTS = ("linkedin.", "apify.", "zoominfo.", "rocketreach.", "signalhire.", "govtribe.", "fedspend",
                 "g2x.", "govintel.", "highergov.", "opengovus.", "bidnet", "tenderimpulse", "tendersontime",
                 "globaltenders", "libraries.io", "piwheels.", "pydigger", "socket.dev", "snyk.io", "deps.dev",
                 "pepy.tech", "craft.co", "owler.", "cbinsights.", "tracxn.", "dnb.com", "facebook.", "x.com",
                 "twitter.", "reddit.", "medium.com", "scribd.", "slideshare.")


def domain(url: str) -> str:
    h = urlparse(url).netloc.lower()
    return h[4:] if h.startswith("www.") else h


def _matches(d: str, base: str) -> bool:
    return d == base or d.endswith("." + base)


def trust_tier(url: str, entity_domains: set[str] = frozenset()) -> int:
    """3 = official record, 2 = reputable, 1 = unknown, 0 = copycat/social."""
    d = domain(url)
    if any(_matches(d, e) for e in entity_domains):
        return 3  # the company's own website, for facts about that company
    if d.endswith(OFFICIAL_SUFFIXES) or any(_matches(d, o) for o in OFFICIAL_DOMAINS):
        return 3
    if any(h in d for h in COPYCAT_HINTS):
        return 0
    if any(_matches(d, r) for r in REPUTABLE):
        return 2
    return 1


TIER_NAME = {3: "official", 2: "reputable", 1: "unknown", 0: "copycat"}


def authority_domains(text: str) -> list[str]:
    t = text.lower()
    out: list[str] = []
    for words, doms in SOURCE_MAP:
        if any(w in t for w in words):
            out += [d for d in doms if d not in out]
    return out[:4]


def record_urls(text: str) -> list[str]:
    out: list[str] = []
    for pat, tmpl in RECORD_URLS:
        for m in pat.finditer(text):
            url = tmpl.format(m.group(1))
            if url not in out:
                out.append(url)
    return out[:4]


ENTITY_DOMAIN = re.compile(r"\(([a-z0-9\-]+\.[a-z]{2,}(?:\.[a-z]{2})?)\)|\b([a-z0-9\-]+\.(?:com|io|ai|co|app|so|dev))\b")


def entity_domains(text: str) -> set[str]:
    return {a or b for a, b in ENTITY_DOMAIN.findall(text.lower())} - {"e.g", "i.e"}


LIST_WORDS = re.compile(r"(?i)\b(every|all (?:the )?(?:companies|grants|items|names)|complete list|list (?:all|of|every)|"
                        r"which companies|name \d+|find \d+|tous les|alle)\b")


def is_list_task(task: str, schema: dict | None) -> bool:
    if schema:
        for v in (schema.get("properties") or {}).values():
            if isinstance(v, dict) and v.get("type") == "array" and isinstance(v.get("items"), dict) \
                    and v["items"].get("type") == "object":
                return True
    return bool(LIST_WORDS.search(task))


# ------------------------------------------------- hybrid router (v1 by default, 2b for 3 kinds)
# Question kinds where version 2b clearly beat version 1 on the hard benchmark. Decided from the
# question text only (never from benchmark labels).
_ROUTES = [
    ("software_version", re.compile(r"(?i)\b(version|release[sd]?|release tag|pypi|python package|npm|github project|"
                                    r"changelog|semver)\b")),
    ("fundraising_filing", re.compile(r"(?i)(fundrais|private (?:raise|placement|offering)|raised? (?:money|capital)|"
                                      r"form d\b|offering (?:size|amount)|total offering|amount (?:it )?(?:reported )?rais|"
                                      r"disclosed (?:a )?(?:private )?(?:raise|fundraise)|first sale)")),
    ("computed_from_filings", re.compile(r"(?i)(percent(?:age)? change|year[- ]over[- ]year|\byoy\b|growth rate|"
                                         r"compared? (?:with|to) the same|versus the same|one year earlier|"
                                         r"difference between|ratio of|how much (?:did|has) .* (?:grow|increase|decrease))")),
]


def hybrid_route(task: str) -> str | None:
    for name, pat in _ROUTES:
        if pat.search(task):
            return name
    return None
