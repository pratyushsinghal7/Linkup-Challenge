"""Local cache (SQLite): search/page cache, fact store, route cache, learned site trust.

- pages/searches: identical Linkup calls within a few minutes are reused
- facts: confirmed (subject, field) -> value with source; expiry depends on how fast the field changes
- routes: (subject, field) -> the URL that answered it; on reuse we re-open that one page to get
  today's value ("cache the route, not the answer")
- site trust: per-domain agree/disagree counts with official sources, nudging trust tiers
"""

from __future__ import annotations

import json
import os
import pathlib
import re
import sqlite3
import time
from typing import Any

DEFAULT_PATH = pathlib.Path(os.environ.get("LINKUP_AGENT_CACHE", ".cache/linkup_agent.sqlite"))
SEARCH_TTL = 15 * 60
PAGE_TTL = 15 * 60

# Field-name hints -> how long a fact stays valid (seconds).
_HOUR, _DAY = 3600, 86400
TTL_RULES: list[tuple[re.Pattern, int]] = [
    (re.compile(r"latest|version|release|current|status|price|deadline|rate|stock"), 1 * _HOUR),
    (re.compile(r"ceo|cfo|cto|chief|president|head|director|dirigeant|officer|title|employer|headcount|employees"),
     30 * _DAY),
    (re.compile(r"amount|value|raised|funding|revenue|award|enrollment|phase"), 7 * _DAY),
    (re.compile(r"founded|founding|year|creation|siren|siret|nct|k_number|number|id$|_id|address|hq|headquarter"),
     365 * _DAY),
]


def fact_ttl(field: str) -> int:
    f = field.lower()
    for pat, ttl in TTL_RULES:
        if pat.search(f):
            return ttl
    return 7 * _DAY


def norm(s: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^\w\s]", " ", s.lower())).strip()[:300]


class Cache:
    def __init__(self, path: pathlib.Path | str = DEFAULT_PATH):
        path = pathlib.Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(str(path), check_same_thread=False, timeout=30)
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.executescript("""
            CREATE TABLE IF NOT EXISTS kv (k TEXT PRIMARY KEY, v TEXT, t REAL);
            CREATE TABLE IF NOT EXISTS facts (subject TEXT, field TEXT, value TEXT, url TEXT, quote TEXT,
                                              tier INT, t REAL, ttl INT, PRIMARY KEY (subject, field));
            CREATE TABLE IF NOT EXISTS routes (subject TEXT, field TEXT, url TEXT, t REAL,
                                               PRIMARY KEY (subject, field, url));
            CREATE TABLE IF NOT EXISTS site_trust (domain TEXT PRIMARY KEY, agree INT, disagree INT);
        """)
        self.hits = {"search": 0, "page": 0, "fact": 0, "route": 0}

    # --------------------------------------------------- searches and pages
    def get_kv(self, key: str, ttl: int) -> Any:
        row = self.db.execute("SELECT v, t FROM kv WHERE k=?", (key,)).fetchone()
        if row and time.time() - row[1] < ttl:
            return json.loads(row[0])
        return None

    def put_kv(self, key: str, value: Any) -> None:
        self.db.execute("REPLACE INTO kv VALUES (?,?,?)", (key, json.dumps(value), time.time()))
        self.db.commit()

    # ------------------------------------------------------------- facts
    def get_facts(self, subject: str) -> dict[str, dict]:
        now, out = time.time(), {}
        for field, value, url, quote, tier, t, ttl in self.db.execute(
                "SELECT field, value, url, quote, tier, t, ttl FROM facts WHERE subject=?", (norm(subject),)):
            if now - t < ttl:
                out[field] = {"value": value, "url": url, "quote": quote, "tier": tier, "age_s": int(now - t)}
        return out

    def put_fact(self, subject: str, field: str, value: str, url: str, quote: str, tier: int) -> None:
        self.db.execute("REPLACE INTO facts VALUES (?,?,?,?,?,?,?,?)",
                        (norm(subject), field, value, url, quote, tier, time.time(), fact_ttl(field)))
        self.db.commit()

    # ------------------------------------------------------------ routes
    def get_routes(self, subject: str) -> dict[str, list[str]]:
        out: dict[str, list[str]] = {}
        for field, url in self.db.execute("SELECT field, url FROM routes WHERE subject=? ORDER BY t DESC",
                                          (norm(subject),)):
            out.setdefault(field, []).append(url)
        return out

    def put_route(self, subject: str, field: str, url: str) -> None:
        self.db.execute("REPLACE INTO routes VALUES (?,?,?,?)", (norm(subject), field, url, time.time()))
        self.db.commit()

    # -------------------------------------------------------- site trust
    def trust_adjust(self, domain: str) -> int:
        row = self.db.execute("SELECT agree, disagree FROM site_trust WHERE domain=?", (domain,)).fetchone()
        if not row or row[0] + row[1] < 5:
            return 0
        rate = row[0] / (row[0] + row[1])
        return 1 if rate >= 0.9 else -1 if rate <= 0.5 else 0

    def record_agreement(self, domain: str, agreed: bool) -> None:
        self.db.execute("INSERT INTO site_trust VALUES (?,?,?) ON CONFLICT(domain) DO UPDATE SET "
                        "agree=agree+excluded.agree, disagree=disagree+excluded.disagree",
                        (domain, int(agreed), int(not agreed)))
        self.db.commit()
