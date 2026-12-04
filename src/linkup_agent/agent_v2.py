"""Research loop v2: read fewer, better sources.

Changes over v1 (agent.py), driven by the loss analysis on the hard benchmark:
  1. Source-of-truth routing: a source map + the planner name the official sites; we search
     them with Linkup's domain filter, and open record pages directly when the question (or a
     copycat page) contains an identifier.
  2. Trust: every source gets a tier (official > reputable > unknown > copycat). Trusted
     sources are read first; a field only counts as done when an official source backs it or
     two independent sites agree; the writer is told to prefer official and newest.
  3. Cache: identical searches/pages are reused; confirmed facts are stored with an expiry
     that depends on how fast the field changes; the URL that answered each field is stored
     and re-opened next time ("cache the route, not the answer"); site trust is learned.
  4. Find-all loop: list tasks keep searching (official site + date filter) until a round
     finds no new items.
"""

from __future__ import annotations

import asyncio
import json
import re
from typing import Any

from . import prompts as P
from . import sources as S
from .agent import Researcher, _attr, _Query
from .llm import LLMError
from .schema import get_path

LIST_ROUNDS = {"low": 1, "medium": 2, "high": 4}
READ_CAP = {"low": 10, "medium": 30, "high": 60}  # sources read per pass (relevant ones only)
_STOP = set("""the a an of in on at to for and or with by from is was are were what which who whom whose when
where how why does did do this that these those its it as be been their his her our your ask find give tell
latest recent recently current new most please could would can name list each every all about into than then
le la les de des du et en un une der die das und ein eine el los las del y il di per que""".split())


def _n(s: Any) -> str:
    return re.sub(r"[^a-z0-9]", "", str(s).lower())


class ResearcherV2(Researcher):
    def __init__(self, *args, cache: Any = None, effort: str = "medium", v3_extras: bool = False, **kw):
        super().__init__(*args, **kw)
        # v3 extras (easy/hard picker, same-record check, early stop, answer-from-cache) measured worse;
        # off by default, so this class behaves as version 2b.
        self.v3 = v3_extras
        self.cache = cache
        self.effort = effort
        self.entity_domains = S.entity_domains(self.task)
        self.authority = S.authority_domains(self.task)
        self.list_task = S.is_list_task(self.task, self.schema)
        self.subject = re.sub(r"\s+", " ", self.search_text)[:200]
        self.date_from: str | None = None

    # ----------------------------------------------------------- helpers
    def _tier(self, url: str) -> int:
        t = S.trust_tier(url, self.entity_domains)
        if self.cache is not None:
            t = max(0, min(3, t + self.cache.trust_adjust(S.domain(url))))
        return t

    def eff_tier(self, src) -> int:
        """Official only when the page is about this record; an official page about something else is 'unknown'."""
        if self.v3 and src.tier >= 3 and src.kind != "cache" and self._keys() and self._relevance(src) == 0:
            return 1
        return src.tier

    def confirmed_slots(self) -> set[str]:
        """A slot is confirmed by official evidence, or by two independent sites agreeing."""
        out = set()
        by_slot: dict[str, list] = {}
        for e in self.ledger.evidence:
            by_slot.setdefault(e.slot, []).append(e)
        for slot, evs in by_slot.items():
            if any(self.eff_tier(self.ledger.sources[e.source_id]) >= 3 for e in evs):
                out.add(slot)
                continue
            doms_by_val: dict[str, set] = {}
            for e in evs:
                if self.ledger.sources[e.source_id].tier >= 1:
                    doms_by_val.setdefault(_n(e.value)[:40], set()).add(self.ledger.sources[e.source_id].domain)
            if any(len(d) >= 2 for d in doms_by_val.values()):
                out.add(slot)
        return out

    def _keys(self) -> set[str]:
        """Distinctive words of the task: names, IDs, numbers, quoted strings (cheap relevance signal)."""
        if not hasattr(self, "_kcache"):
            toks = re.findall(r"[A-Za-zÀ-ÿ0-9][\w\-.']{2,}", self.task)
            self._kcache = {_n(x) for x in toks if x.lower() not in _STOP and (x[0].isupper() or any(c.isdigit() for c in x)
                                                                          or len(x) >= 8)} - {""}
        return self._kcache

    def _relevance(self, s) -> int:
        text = _n(s.title + " " + s.url + " " + s.content[:4000])
        return sum(1 for k in self._keys() if k and k in text)

    def unconfirmed(self) -> list[str]:
        c = self.confirmed_slots()
        return [s for s in self.slots if s not in c]

    def _memory_urls(self) -> list[str]:
        if not self.has("site_memory"):
            return []
        from .sitemem import memory_urls
        return memory_urls(self)

    # ------------------------------------------------------------- run
    async def run(self) -> dict[str, Any]:
        p = self.preset
        first = _Query(self.search_text, p.first_depth, "search:initial")
        if not self.slots:
            self.slots = ["answer"]
            self.slot_desc = {"answer": "the direct answer to the task"}

        # Cached facts / routes for this subject (subject refined by the planner below).
        reused = await self._use_cache(self.subject)
        if self.v3 and reused and not self.unconfirmed() and not self.ledger.missing_slots(self.slots):
            self.tracer.note("cache:answered", reason="every field has a fresh cached fact; no research needed")
            return await self._finish()

        kickoff = [self._search_round([first]), self._official_search(self.search_text, "search:official"),
                   self._fetch(S.record_urls(self.task) + self._memory_urls(), step="fetch:record")]
        if p.plan:
            jobs = [asyncio.create_task(j) for j in kickoff]
            self.plan = await self._plan()
            await asyncio.gather(*jobs)
            if self.plan:
                if self.plan.get("subject") and not reused:
                    self.subject = self.plan["subject"]
                    await self._use_cache(self.subject)
                self.date_from = self.plan.get("date_from") or None
                extra = [d.lower().removeprefix("www.") for d in self.plan.get("official_sites", [])]
                new_auth = [d for d in extra if d and d not in self.authority]
                self.authority = (self.authority + new_auth)[:4]
                self.entity_domains |= {d for d in extra if "." in d and not S.trust_tier("https://" + d) >= 3}
                planned = self.plan["queries"][:1] if self.plan["mode"] == "lookup" else self.plan["queries"]
                tasks = [self._search_round([_Query(q["q"], q["depth"] if p.allow_deep_search else "standard",
                                                    "search:plan") for q in planned[: p.max_plan_queries]])]
                if new_auth and planned:
                    tasks.append(self._official_search(planned[0]["q"], "search:official", domains=new_auth))
                if self.has("site_search"):
                    from .sitemem import site_search
                    tasks.append(site_search(self))
                await asyncio.gather(*tasks)
        else:
            self.tracer.note("plan:skipped", reason=f"{p.name}: search the task directly")
            await asyncio.gather(*kickoff)

        # Speculative prefetch: open the most relevant official pages in parallel with reading, instead of
        # waiting for the reader to point at them. A wrong guess costs ~$0.001 and is never read.
        likely = sorted((s for s in self.ledger.sources.values() if s.kind == "snippet" and s.tier >= 3
                         and s.url not in self.ledger.fetched_urls and self._relevance(s) > 0),
                        key=lambda s: (-self._relevance(s), -len(s.queries)))[:2]
        if likely:
            self.tracer.note("prefetch:speculative", urls=[s.url for s in likely])
        await asyncio.gather(self._extract(), self._fetch([s.url for s in likely], step="fetch:speculative"))
        await self._extract()
        easy = self.v3 and bool(self.plan) and self.plan.get("mode") == "lookup" and not self.list_task
        self.route = "easy" if easy else "hard"
        if easy and not self.ledger.missing_slots(self.slots):
            # Router: a simple lookup that is already answered goes straight to writing.
            self.tracer.note("route:easy", reason="planner: simple lookup, every field already has evidence")
        else:
            self.route = "hard"
            await self._hop_to_records()
            if self.list_task:
                await self._list_rounds()
            await self._gap_rounds()
        return await self._finish()

    async def _finish(self) -> dict[str, Any]:
        p = self.preset
        draft = await self._synthesize()
        if draft is None:
            return self._result(None, stop="error", status="failed")
        if p.critic_rounds:
            draft = await self._critic_loop(draft)
        self._remember(draft)

        missing = self.ledger.missing_slots(self.slots)
        if self.budget_hit:
            stop = "budget_reached"
        elif missing and self.rounds_exhausted:
            stop = "iteration_limit_reached"
        elif not missing and self.schema:
            stop = "schema_satisfied"
        else:
            stop = "completed"
        res = self._result(draft, stop=stop, status="completed")
        res["details"]["v2"] = {
            "route": getattr(self, "route", "cache"),
            "authority": self.authority, "listTask": self.list_task, "subject": self.subject,
            "confirmed": sorted(self.confirmed_slots()),
            "sourceTiers": {S.TIER_NAME[t]: sum(1 for s in self.ledger.sources.values() if s.tier == t)
                            for t in range(4)},
            "cacheHits": dict(self.cache.hits) if self.cache is not None else None,
        }
        return res

    # ---------------------------------------------------------- planning
    async def _plan(self) -> dict | None:
        if getattr(self, "_plan_future", None) is not None:  # started speculatively (agent_spec.py)
            fut, self._plan_future = self._plan_future, None
            return await fut
        return await self._plan_impl()

    async def _plan_impl(self) -> dict | None:
        p = self.preset
        slot_rule = (P.PLANNER_SLOT_RULE_SCHEMA.format(fields=", ".join(self.slots))
                     if self.schema else P.PLANNER_SLOT_RULE_FREE)
        system = P.PLANNER_SYSTEM.format(date=self.date, slot_rule=slot_rule, max_queries=p.max_plan_queries,
                                         deep_rule=P.PLANNER_DEEP_ALLOWED if p.allow_deep_search else "")
        system += P.PLANNER_V2_ADDENDUM
        schema = P.PLAN_SCHEMA_V2
        if self.has("site_search"):
            system += P.PLANNER_SITE_SEARCH_ADDENDUM
            schema = P.with_site_search(schema)
        user = f"Task:\n{self.task}"
        if self.schema:
            user += "\n\nOutput fields:\n" + "\n".join(f"- {k}: {v}" for k, v in self.slot_desc.items())
        try:
            plan = await self.llm.json(self.tracer, step="plan", model=p.worker_model, system=system, user=user,
                                       schema=schema, effort="low", max_tokens=4000)
        except LLMError as exc:
            self.tracer.note("plan:failed", error=str(exc))
            return None
        if not self.schema and plan.get("slots") and self.slots == ["answer"]:
            self.slot_desc = {s["name"]: s["description"] for s in plan["slots"]}
            self.slots = list(self.slot_desc)
        self.tracer.note("plan:result", mode=plan["mode"], slots=self.slots, subject=plan.get("subject"),
                         official=plan.get("official_sites"), queries=[q["q"] for q in plan["queries"]])
        return plan

    # ---------------------------------------------------------- web calls
    def _add(self, r: dict, kind: str, query: str | None) -> None:
        src, new_text = self.ledger.add_source(r.get("url", ""), r.get("name", ""), r.get("content", ""),
                                               r.get("publishedAt"), kind, query)
        src.tier = self._tier(src.url)
        if new_text:
            self.dirty.add(src.id)

    async def _search_round(self, queries: list[_Query], domains: list[str] | None = None) -> None:
        fresh = []
        for q in queries:
            key = (q.q.strip().lower(), tuple(domains or ()))
            if q.q.strip() and key not in getattr(self, "_seen_q", set()):
                self.__dict__.setdefault("_seen_q", set()).add(key)
                if q.q.strip() not in self.past_queries:
                    self.past_queries.append(q.q.strip())
                fresh.append(q)
        if not fresh:
            return
        results = await asyncio.gather(*(
            self.linkup.search(self.tracer, q.q, depth=q.depth, max_results=self.preset.results_per_search,
                               step=q.step, include_domains=domains, cache=self.cache,
                               from_date=self.date_from if domains else None)
            for q in fresh))
        for q, rows in zip(fresh, results):
            for r in rows:
                self._add(r, "snippet", q.q)

    async def _official_search(self, q: str, step: str, domains: list[str] | None = None) -> None:
        doms = domains or self.authority
        if doms:
            await self._search_round([_Query(q, "standard", step)], domains=doms)

    async def _fetch(self, urls: list[str], step: str = "fetch") -> None:
        async def one(url: str) -> None:
            if url in self.ledger.fetched_urls:
                return
            self.ledger.fetched_urls.add(url)
            if self.has("fetch_ladder") or self.has("site_memory"):
                from .ideas import fetch_ladder
                md = await fetch_ladder(self, url, step=step, cache=self.cache)
            else:
                md = await self.linkup.fetch(self.tracer, url, render_js=False, step=step, cache=self.cache)
                if md is None or len(md) < 500:
                    md = await self.linkup.fetch(self.tracer, url, render_js=True, step=step + ":renderJs",
                                                 cache=self.cache)
            if md:
                self._add({"url": url, "name": "", "content": md}, "page", None)
        await asyncio.gather(*(one(u) for u in urls if u))

    # ------------------------------------------------------------ reading
    async def _extract(self) -> None:
        """One pass over the best sources only: pages and official first, copycats last (or never)."""
        if not self.dirty:
            return
        srcs = [self.ledger.sources[i] for i in self.dirty]
        self.dirty.clear()
        first = [s for s in srcs if s.kind in ("page", "cache") or (self.eff_tier(s) >= 3 and self._relevance(s) > 0)]
        if self.v3 and first and len(first) < len(srcs):
            await self._extract_batch(first)
            if not self.unconfirmed() and not self.list_task:
                self.tracer.note("extract:stopped-early", skipped=len(srcs) - len(first),
                                 reason="the official record answered every field")
                return
            srcs = [s for s in srcs if s not in first]
        good = [s for s in srcs if s.tier >= 1]
        copy = [s for s in srcs if s not in good]
        if len(good) < 4:
            await self._extract_batch(srcs)
            return
        await self._extract_batch(good)
        # Copycat sites are a fallback: read them only for fields that still have no evidence at all,
        # and use what they say as a lead (IDs to open on the official site), not as the final word.
        if copy and self.ledger.missing_slots(self.slots):
            self.tracer.note("extract:copycat-fallback", count=len(copy))
            await self._extract_batch(copy)

    async def _extract_batch(self, srcs) -> None:
        cap = READ_CAP.get(self.effort, 30)
        rel = {s.id: self._relevance(s) for s in srcs}
        relevant = [s for s in srcs if rel[s.id] > 0 or s.kind == "cache"]
        if relevant:
            if len(relevant) < len(srcs):
                self.tracer.note("extract:skipped-irrelevant", count=len(srcs) - len(relevant))
            srcs = relevant
        srcs.sort(key=lambda s: (s.kind == "page", min(rel[s.id], 3), s.tier, rel[s.id], len(s.queries)), reverse=True)
        picked = srcs[:cap]
        if len(srcs) > cap:
            self.tracer.note("extract:capped", read=cap, skipped=len(srcs) - cap)
        system = P.EXTRACT_SYSTEM.format(date=self.date) + P.EXTRACT_V2_ADDENDUM
        slots_txt = "\n".join(f"- {k}: {v}" for k, v in self.slot_desc.items())

        async def batch(chunk) -> None:
            docs = []
            for s in chunk:
                limit = self.preset.page_chars if s.kind == "page" else self.preset.snippet_chars
                docs.append(f'<source id="{s.id}" title="{_attr(s.title)}" url="{_attr(s.url)}" '
                            f'trust="{S.TIER_NAME[s.tier]}" published="{s.published_at or "unknown"}">\n'
                            f'{s.content[:limit]}\n</source>')
            user = f"Task:\n{self.task}\n\nSlots:\n{slots_txt}\n\nSources:\n" + "\n\n".join(docs)
            try:
                out = await self.llm.json(self.tracer, step="extract", model=self.preset.worker_model,
                                          system=system, user=user, schema=P.EXTRACT_SCHEMA, effort="low",
                                          max_tokens=8000)
            except LLMError as exc:
                self.tracer.note("extract:failed", error=str(exc), sources=[s.id for s in chunk])
                return
            for e in out.get("evidence", []):
                self.ledger.add_evidence(self._match_slot(e["slot"]), e["value"], e["source_id"], e["quote"],
                                         e.get("entity"))

        before = len(self.ledger.evidence)
        await asyncio.gather(*(batch(picked[i:i + 6]) for i in range(0, len(picked), 6)))
        self.tracer.note("verify", verified=len(self.ledger.evidence) - before,
                         unconfirmed=self.unconfirmed(), read=len(picked))

    # -------------------------------------------- hop to the official record
    async def _hop_to_records(self) -> None:
        """Open official record pages: IDs found in evidence/snippets, and top official snippet hits."""
        if self.tracer.over_budget(0.85):
            return
        # IDs that the evidence itself points to (e.g. a copycat page quoting the official record number).
        blob = " ".join(e.value + " " + e.quote for e in self.ledger.evidence if e.slot in self.slot_desc)
        urls = [u for u in S.record_urls(blob) if u not in self.ledger.fetched_urls]
        with_ev = {e.source_id for e in self.ledger.evidence}
        official = [s for s in self.ledger.sources.values()
                    if s.kind == "snippet" and s.tier >= 3 and s.url not in self.ledger.fetched_urls
                    and (s.id in with_ev or not with_ev)]
        official.sort(key=lambda s: (s.id in with_ev, len(s.queries)), reverse=True)
        n = max(2, self.preset.max_fetches_per_round)
        urls = (urls[:2] + [s.url for s in official])[:n]
        if not urls:
            return
        await self._fetch(urls, step="fetch:official")
        await self._extract()

    # ------------------------------------------------------------ list loop
    async def _list_rounds(self) -> None:
        def items() -> set[str]:
            return {_n(e.entity or e.value)[:40] for e in self.ledger.evidence}
        for r in range(LIST_ROUNDS.get(self.effort, 2)):
            if self.tracer.over_budget(0.85):
                self.budget_hit = True
                return
            before = items()
            decision = await self._reflect(self.slots, list_mode=True)
            if decision is None or decision["done"]:
                return
            qs = [_Query(q["q"], "standard", f"search:list{r + 1}") for q in decision["queries"][:3]]
            await asyncio.gather(self._search_round(qs, domains=self.authority or None),
                                 self._search_round(qs[:1]),
                                 self._fetch(decision["fetch_urls"][:2], step="fetch:list"))
            await self._extract()
            new = items() - before
            self.tracer.note("list:round", round=r + 1, newItems=len(new), total=len(items()))
            if not new:
                return

    # ------------------------------------------------------------ gap rounds
    async def _gap_rounds(self) -> None:
        p = self.preset
        for r in range(p.gap_rounds):
            todo = self.unconfirmed()
            if not todo:
                self.tracer.note("gap:skipped", reason="every field confirmed (official source or 2 agreeing sites)")
                return
            if self.tracer.over_budget(0.85):
                self.budget_hit = True
                self.tracer.note("gap:stopped", reason="85% of budget spent; answering now")
                return
            decision = await self._reflect(todo)
            if decision is None or decision["done"]:
                return
            before = len(self.ledger.evidence)
            qs = [_Query(q["q"], q["depth"] if p.allow_deep_search else "standard", f"search:gap{r + 1}")
                  for q in decision["queries"][: p.max_gap_queries]]
            await asyncio.gather(self._search_round(qs[:1], domains=self.authority or None),
                                 self._search_round(qs),
                                 self._fetch(decision["fetch_urls"][: p.max_fetches_per_round]))
            await self._extract()
            await self._hop_to_records()
            if len(self.ledger.evidence) == before:
                self.tracer.note("gap:stopped", reason="round added no verified evidence")
                return
        if p.gap_rounds and self.unconfirmed():
            self.rounds_exhausted = True

    async def _reflect(self, missing: list[str], list_mode: bool = False) -> dict | None:
        p = self.preset
        cands = sorted(self.ledger.candidate_fetch_urls(limit=12), key=lambda s: -s.tier)[:8]
        system = P.REFLECT_SYSTEM.format(date=self.date, max_queries=p.max_gap_queries,
                                         max_fetches=p.max_fetches_per_round)
        if list_mode:
            system += P.LIST_REFLECT_ADDENDUM
        if self.authority:
            system += f"\nThe official sources for this task are: {', '.join(self.authority)}."
        evidence = [{"slot": e.slot, "entity": e.entity, "value": e.value,
                     "source": self.ledger.sources[e.source_id].domain,
                     "trust": S.TIER_NAME[self.eff_tier(self.ledger.sources[e.source_id])]} for e in self.ledger.evidence]
        user = (f"Task:\n{self.task}\n\nSlots:\n" + "\n".join(f"- {k}: {v}" for k, v in self.slot_desc.items())
                + f"\n\nEvidence so far:\n{json.dumps(evidence, ensure_ascii=False)[:12000]}"
                + f"\n\nSlots not yet confirmed by an official source or two agreeing sites: {missing}"
                + "\n\nQueries already run:\n" + "\n".join(f"- {q}" for q in self.past_queries)
                + "\n\nCandidate pages (seen only as snippets):\n"
                + "\n".join(f"- {s.url} | {S.TIER_NAME[s.tier]} | {s.title} | {s.content[:200]!r}" for s in cands))
        try:
            out = await self.llm.json(self.tracer, step="reflect", model=p.worker_model, system=system, user=user,
                                      schema=P.REFLECT_SCHEMA, effort="medium", max_tokens=4000)
        except LLMError as exc:
            self.tracer.note("reflect:failed", error=str(exc))
            return None
        allowed = {s.url for s in cands}
        out["fetch_urls"] = [u for u in out["fetch_urls"] if u in allowed]
        self.tracer.note("reflect:result", done=out["done"], reason=out["reason"], listMode=list_mode,
                         queries=[q["q"] for q in out["queries"]], fetch=out["fetch_urls"])
        return out

    # ------------------------------------------------------------- writing
    async def _synthesize(self) -> dict | None:
        p = self.preset
        if not self.ledger.evidence:
            self.tracer.note("synthesize:skipped", reason="no verified evidence")
            return {"answer": "I could not find verifiable evidence for this task.", "grounding": [], "data": None}
        from .schema import to_strict
        strict = to_strict(self.schema) if self.schema else None
        system = P.SYNTH_SYSTEM.format(date=self.date, grounding_rule=P.GROUNDING_RULE_SCHEMA if self.schema
                                       else P.GROUNDING_RULE_TEXT) + P.SYNTH_V2_ADDENDUM
        ev = []
        for item in self.ledger.evidence_for_prompt():
            e = self.ledger.get(item["id"])
            item["trust"] = S.TIER_NAME[self.eff_tier(self.ledger.sources[e.source_id])]
            ev.append(item)
        ev.sort(key=lambda x: ["copycat", "unknown", "reputable", "official"].index(x["trust"]), reverse=True)
        user = f"Task:\n{self.task}\n\n"
        if self.schema:
            user += "Output fields:\n" + "\n".join(f"- {k}: {v}" for k, v in self.slot_desc.items()) + "\n\n"
        user += "Verified evidence (most trusted first):\n" + json.dumps(ev, ensure_ascii=False, indent=1)
        try:
            return await self.llm.json(self.tracer, step="synthesize", model=p.synth_model, system=system,
                                       user=user, schema=P.synth_schema(strict), effort=p.synth_effort,
                                       max_tokens=16000)
        except LLMError as exc:
            self.tracer.note("synthesize:failed", error=str(exc))
            return None

    # --------------------------------------------------------------- cache
    async def _use_cache(self, subject: str) -> bool:
        """Seed the ledger from fresh cached facts; re-open cached routes for the rest."""
        if self.cache is None or self.list_task:
            return False
        facts = self.cache.get_facts(subject)
        used = False
        for field, f in facts.items():
            if field not in self.slot_desc:
                continue
            src, _ = self.ledger.add_source(f["url"], f"cached: {f['url']}", f["quote"], None, "cache", None)
            src.tier = f["tier"]
            if self.ledger.add_evidence(field, f["value"], src.id, f["quote"]):
                used = True
                self.cache.hits["fact"] += 1
        routes = self.cache.get_routes(subject)
        reopen = [urls[0] for field, urls in routes.items() if field in self.slot_desc and field not in facts]
        if reopen:
            self.cache.hits["route"] += len(reopen)
            await self._fetch(reopen[:3], step="fetch:route")
            used = True
        if used:
            self.tracer.note("cache:used", subject=subject, facts=list(facts), routes=reopen[:3])
        return used

    def _remember(self, draft: dict) -> None:
        if self.cache is None or not draft or self.list_task:
            return
        confirmed = self.confirmed_slots()
        data = draft.get("data")
        for g in draft.get("grounding", []):
            evs = [e for e in (self.ledger.get(i) for i in g["evidence_ids"]) if e]
            if not evs:
                continue
            best = max(evs, key=lambda e: self.ledger.sources[e.source_id].tier)
            src = self.ledger.sources[best.source_id]
            field = re.sub(r"\[\d+\]", "[]", g["field"])
            if field not in self.slot_desc or (field not in confirmed and src.tier < 3):
                continue
            value = get_path(data, g["field"]) if isinstance(data, dict) else None
            value = best.value if value in (None, "") else value
            if src.kind != "cache":
                self.cache.put_fact(self.subject, field, str(value), src.url, best.quote, src.tier)
                self.cache.put_route(self.subject, field, src.url)
            if self.eff_tier(src) >= 3:  # learn which other sites agree with official records
                for e in self.ledger.evidence:
                    s2 = self.ledger.sources[e.source_id]
                    if e.slot == best.slot and s2.domain != src.domain and s2.kind != "cache":
                        self.cache.record_agreement(s2.domain, _n(e.value)[:30] == _n(best.value)[:30])
