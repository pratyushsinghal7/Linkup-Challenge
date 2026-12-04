"""Speculative research ("guess, then check"), adapted from speculative decoding.

Speculative decoding: a cheap model drafts tokens, the big model verifies them all in one parallel pass,
accepted drafts are kept and only the first rejection is redone. Here:

  draft   one Linkup /search (the raw question) + a cheap reader (Claude Haiku) records each field's value
          with a verbatim quote (quotes are checked against the page by code, as always)
  check   by code, no extra model call: a field is accepted only if an official source backs it, or two
          independent websites state the same value and no non-copycat source disagrees
  accept  all fields accepted -> write the answer from the accepted evidence (skip planning/extra rounds)
  reject  any field unconfirmed -> continue with the normal (hybrid) research; the drafted evidence and the
          planner, which was started in parallel at t=0, are reused, so the fallback loses little time

Questions routed to the official-source loop (software versions, fundraising filings, computed figures),
list questions and row enrichment skip the fast path: drafts there are usually stale or incomplete, so they
are used only as leads (the drafted IDs feed the official-record lookups).
"""

from __future__ import annotations

import asyncio
import re
from collections import defaultdict
from typing import Any

from . import prompts as P
from . import sources as S
from .agent import _attr, _Query
from .llm import LLMError

DRAFT_MODEL = "claude-haiku-5-5"


def _n(s: Any) -> str:
    return re.sub(r"[^a-z0-9]", "", str(s).lower())[:40]


def _tier(r, src) -> int:
    if hasattr(r, "eff_tier"):
        return r.eff_tier(src)
    return S.trust_tier(src.url, S.entity_domains(r.task))


_TIME_SENSITIVE = re.compile(r"(?i)\b(current(ly)?|latest|most recent(ly)?|newest|now|today|this (week|month|year)|"
                             r"recent(ly)?|just|new(ly)?|as of|still|right now|upcoming|next)\b")


def _nums(s: str) -> list[float]:
    out = []
    for m in re.findall(r"\d[\d,]*\.?\d*", str(s)):
        try:
            out.append(float(m.replace(",", "")))
        except ValueError:
            pass
    return out


def same_value(a: str, b: str) -> bool:
    """Fuzzy equality: same after normalisation, one contains the other, mostly the same words, or same numbers."""
    na, nb = _n(a), _n(b)
    if not na or not nb:
        return False
    if na == nb or (min(len(na), len(nb)) >= 4 and (na in nb or nb in na)):
        return True
    xa, xb = _nums(a), _nums(b)
    if xa and xb and any(abs(x - y) <= 0.01 * max(abs(x), abs(y), 1) for x in xa for y in xb) \
            and not re.search(r"[a-z]{4,}", re.sub(r"(?i)million|billion|thousand|usd|eur|percent|dollars", "", a + b)):
        return True
    wa = set(re.findall(r"[a-z0-9]{3,}", str(a).lower()))
    wb = set(re.findall(r"[a-z0-9]{3,}", str(b).lower()))
    return bool(wa and wb) and len(wa & wb) / len(wa | wb) >= 0.6


def accepted_slots(r, lenience: str = "strict") -> set[str]:
    """Which drafted fields to accept without further research.

    strict  official evidence, or 2+ independent domains state exactly the same value and nothing disagrees
    fuzzy   like strict, but values only need to match loosely (formatting, extra words, rounding),
            and a single disagreeing low-trust site doesn't block a 2-site majority
    loose   fuzzy, plus: one reputable/official source (or the company's own site) is enough, EXCEPT for
            questions about current/latest/recent facts, which still need official or 2-site agreement
    """
    by_slot = defaultdict(list)
    for e in r.ledger.evidence:
        by_slot[e.slot].append(e)
    time_sensitive = bool(_TIME_SENSITIVE.search(r.task))
    ok = set()
    for slot, evs in by_slot.items():
        srcs = [(e, r.ledger.sources[e.source_id]) for e in evs]
        # For "latest / recent / just" questions an official page may be about an OLDER record, so official
        # evidence alone does not settle the field in the looser modes; agreement between sites is required.
        if any(_tier(r, s) >= 3 for _, s in srcs) and not (time_sensitive and lenience != "strict"):
            ok.add(slot)
            continue
        if lenience == "strict":
            doms = defaultdict(set)
            for e, s in srcs:
                if _tier(r, s) >= 1:
                    doms[(e.entity or "", _n(e.value))].add(s.domain)
            if len(doms) == 1 and len(next(iter(doms.values()))) >= 2:
                ok.add(slot)
            continue
        # fuzzy / loose: cluster values that match loosely, count independent domains per cluster
        clusters: list[dict] = []
        for e, s in srcs:
            if _tier(r, s) < 1:
                continue
            for c in clusters:
                if (e.entity or "") == c["entity"] and same_value(e.value, c["value"]):
                    c["domains"].add(s.domain)
                    c["tiers"].append(_tier(r, s))
                    break
            else:
                clusters.append({"entity": e.entity or "", "value": e.value, "domains": {s.domain},
                                 "tiers": [_tier(r, s)]})
        if not clusters:
            continue
        clusters.sort(key=lambda c: len(c["domains"]), reverse=True)
        top, rest = clusters[0], clusters[1:]
        rival = max((len(c["domains"]) for c in rest), default=0)
        if len(top["domains"]) >= 2 and rival <= 1:
            ok.add(slot)
        elif lenience == "loose" and not time_sensitive and not rest and max(top["tiers"]) >= 2:
            ok.add(slot)
    return ok


class SpeculativeResearcher:
    def __init__(self, inner, use_fast_path: bool, lenience: str = "strict"):
        self.r = inner
        self.fast = use_fast_path
        self.lenience = lenience

    async def run(self) -> dict[str, Any]:
        r = self.r
        if not self.fast:
            return await r.run()
        if not r.slots:
            r.slots, r.slot_desc = ["answer"], {"answer": "the direct answer to the task"}
        # t=0: draft search and (speculatively) the planner, in parallel.
        r._plan_future = None
        if r.preset.plan:  # low effort has no planner
            r._plan_future = asyncio.create_task(r._plan_impl())
        draft_q = _Query(r.search_text, r.preset.first_depth, "search:initial")
        await r._search_round([draft_q])
        draft_srcs = [r.ledger.sources[i] for i in list(r.dirty)]
        await self._draft(draft_srcs)
        ok = accepted_slots(r, self.lenience)
        missing = [s for s in r.slots if s not in ok]
        if not missing:
            r.tracer.note("spec:accepted", fields=r.slots, reason="every drafted field confirmed by evidence")
            if r._plan_future is not None:
                r._plan_future.cancel()
                r._plan_future = None
            r.dirty.clear()
            draft = await r._synthesize()
            if draft is None:
                return r._result(None, stop="error", status="failed")
            res = r._result(draft, stop="schema_satisfied" if r.schema else "completed", status="completed")
            res["details"]["speculative"] = {"accepted": True, "fields": r.slots, "lenience": self.lenience}
            return res
        r.tracer.note("spec:rejected", unconfirmed=missing, accepted=sorted(ok))
        res = await r.run()  # sources stay unread by the main reader (dirty), so it re-reads them properly
        res["details"]["speculative"] = {"accepted": False, "unconfirmed": missing, "lenience": self.lenience}
        return res

    async def _draft(self, srcs) -> None:
        r = self.r
        if not srcs:
            return
        docs = []
        for s in srcs[:12]:
            docs.append(f'<source id="{s.id}" title="{_attr(s.title)}" url="{_attr(s.url)}" '
                        f'published="{s.published_at or "unknown"}">\n{s.content[:2500]}\n</source>')
        slots_txt = "\n".join(f"- {k}: {v}" for k, v in r.slot_desc.items())
        try:
            out = await r.llm.json(r.tracer, step="draft", model=DRAFT_MODEL,
                                   system=P.EXTRACT_SYSTEM.format(date=r.date),
                                   user=f"Task:\n{r.task}\n\nSlots:\n{slots_txt}\n\nSources:\n" + "\n\n".join(docs),
                                   schema=P.EXTRACT_SCHEMA, effort="low", max_tokens=6000)
        except LLMError as exc:
            r.tracer.note("draft:failed", error=str(exc))
            return
        for e in out.get("evidence", []):
            r.ledger.add_evidence(r._match_slot(e["slot"]), e["value"], e["source_id"], e["quote"], e.get("entity"))
