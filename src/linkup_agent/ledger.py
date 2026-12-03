"""Source pool and evidence ledger.

Borrowed from PaperOrchestra's "find, then check" literature pipeline: the cheap
reader proposes evidence (value + verbatim quote + source id), and code checks
that the quote really appears in the source text before it enters the ledger.
The writer may only cite ledger entries, so citations cannot be invented.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import asdict, dataclass, field
from difflib import SequenceMatcher
from urllib.parse import urlparse


@dataclass
class Source:
    id: str
    url: str
    title: str
    content: str
    published_at: str | None = None
    kind: str = "snippet"  # snippet | page
    queries: list[str] = field(default_factory=list)
    extracted_chars: int = 0  # how much of `content` has already been read
    tier: int = 1  # trust: 3 official, 2 reputable, 1 unknown, 0 copycat (set by the agent)
    read_text: str | None = None  # optional trimmed view shown to the reader (quotes checked against content)

    @property
    def domain(self) -> str:
        host = urlparse(self.url).netloc.lower()
        return host[4:] if host.startswith("www.") else host


@dataclass
class Evidence:
    id: str
    slot: str
    value: str
    source_id: str
    url: str
    quote: str
    entity: str | None = None
    match: str = "exact"  # exact | fuzzy

    def to_dict(self) -> dict:
        return asdict(self)


_TRANSLATE = str.maketrans({
    "‘": "'", "’": "'", "“": '"', "”": '"',
    "–": "-", "—": "-", " ": " ",
})
_MARKDOWN = re.compile(r"[*_`#>|\\]")
_WS = re.compile(r"\s+")
_PUNCT = re.compile(r"[^\w\s$%.]")


def normalize(text: str) -> str:
    text = unicodedata.normalize("NFKC", text).translate(_TRANSLATE)
    text = _MARKDOWN.sub(" ", text)
    return _WS.sub(" ", text).strip().lower()


def quote_match(quote: str, content: str, fuzzy_threshold: float = 0.85) -> str | None:
    """Return 'exact' / 'fuzzy' if the quote is found in content, else None."""
    q, c = normalize(quote), normalize(content)
    if len(q) < 8:
        return None  # too short to prove anything
    if q in c:
        return "exact"
    # Tolerate punctuation drift (commas, brackets, quotes) introduced by the reader.
    q2, c2 = _WS.sub(" ", _PUNCT.sub(" ", q)).strip(), _WS.sub(" ", _PUNCT.sub(" ", c))
    if q2 and q2 in c2:
        return "fuzzy"
    # Last resort: a near-identical span (small typos / dropped words).
    m = SequenceMatcher(None, q2, c2, autojunk=False).find_longest_match(0, len(q2), 0, len(c2))
    if m.size == 0:
        return None
    start = max(0, m.b - m.a)
    window = c2[start:start + int(len(q2) * 1.2) + 1]
    if SequenceMatcher(None, q2, window, autojunk=False).ratio() >= fuzzy_threshold:
        return "fuzzy"
    return None


class Ledger:
    def __init__(self) -> None:
        self.sources: dict[str, Source] = {}
        self._by_url: dict[str, str] = {}
        self.evidence: list[Evidence] = []
        self.rejected: list[dict] = []
        self.fetched_urls: set[str] = set()

    # -- sources ----------------------------------------------------------
    def add_source(self, url: str, title: str, content: str, published_at: str | None,
                   kind: str, query: str | None) -> tuple[Source, bool]:
        """Add or update a source; returns (source, has_new_text)."""
        key = url.rstrip("/")
        if key in self._by_url:
            src = self.sources[self._by_url[key]]
            if query and query not in src.queries:
                src.queries.append(query)
            if kind == "page":
                src.content = content
                src.kind = "page"
                src.extracted_chars = 0
                return src, True
            if content and normalize(content) not in normalize(src.content):
                # A new query surfaced a different snippet of the same page.
                src.content = f"{src.content}\n...\n{content}"
                return src, True
            return src, False
        sid = f"S{len(self.sources) + 1}"
        src = Source(sid, url, title or url, content or "", published_at, kind,
                     [query] if query else [])
        self.sources[sid] = src
        self._by_url[key] = sid
        return src, True

    # -- evidence ---------------------------------------------------------
    def add_evidence(self, slot: str, value: str, source_id: str, quote: str,
                     entity: str | None = None) -> Evidence | None:
        src = self.sources.get(source_id)
        record = {"slot": slot, "value": value, "source_id": source_id, "quote": quote}
        if src is None:
            self.rejected.append({**record, "reason": "unknown source id"})
            return None
        match = quote_match(quote, src.content)
        if match is None:
            self.rejected.append({**record, "reason": "quote not found in source"})
            return None
        for e in self.evidence:  # dedupe
            if e.slot == slot and e.source_id == source_id and normalize(e.value) == normalize(value) \
                    and (e.entity or "") == (entity or ""):
                return e
        ev = Evidence(f"E{len(self.evidence) + 1}", slot, value, source_id, src.url,
                      quote, entity, match)
        self.evidence.append(ev)
        return ev

    def get(self, evidence_id: str) -> Evidence | None:
        for e in self.evidence:
            if e.id == evidence_id:
                return e
        return None

    def filled_slots(self) -> set[str]:
        return {e.slot for e in self.evidence}

    def missing_slots(self, slots: list[str]) -> list[str]:
        filled = self.filled_slots()
        return [s for s in slots if s not in filled]

    def candidate_fetch_urls(self, limit: int = 8) -> list[Source]:
        """Snippet-only sources worth reading in full: surfaced by many queries,
        or already holding partial evidence."""
        with_evidence = {e.source_id for e in self.evidence}
        cands = [s for s in self.sources.values() if s.kind == "snippet" and s.url not in self.fetched_urls]
        cands.sort(key=lambda s: (len(s.queries) + (1 if s.id in with_evidence else 0)), reverse=True)
        return cands[:limit]

    def evidence_for_prompt(self) -> list[dict]:
        out = []
        for e in self.evidence:
            src = self.sources[e.source_id]
            out.append({
                "id": e.id,
                "slot": e.slot,
                "entity": e.entity,
                "value": e.value,
                "quote": e.quote,
                "source": src.title,
                "url": src.url,
                "published": src.published_at,
            })
        return out
