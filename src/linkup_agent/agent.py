"""The research loop.

Pipeline for one task (the whole query, or one input.data row):

  1. search the raw task immediately; at medium/high, plan in parallel
     (low effort skips planning entirely, so simple lookups pay nothing for it)
  2. run the planned queries (Linkup /search)
  3. extract evidence with a cheap model: value + verbatim quote + source id;
     code verifies every quote against the source text (find, then check)
  4. gap rounds: reflect on missing slots -> new queries / full-page fetches ->
     extract -> verify; stop as soon as a round adds no verified evidence
  5. synthesize with the strong model from the verified ledger only
  6. high effort: critique -> targeted fix searches -> rewrite, keeping the
     rewrite only if the critic finds fewer problems (ratchet), else revert
"""

from __future__ import annotations

import asyncio
import datetime as dt
import json
import os
import re
import time
import uuid
from dataclasses import dataclass, replace
from typing import Any

from . import prompts as P
from .ledger import Ledger
from .linkup import LinkupClient
from .llm import ClaudeLLM, LLMError
from .presets import Preset, get_preset
from .schema import concrete_leaf_paths, field_descriptions, to_strict, validate
from .trace import Tracer, merge_tracers

EXTRACT_BATCH = 6
STOP_SEVERITY = ["schema_satisfied", "completed", "iteration_limit_reached", "budget_reached", "error"]


# Switched on by default (see ideas.py and sitemem.py); pass features=() for the bare loop.
DEFAULT_FEATURES = ("site_memory", "fetch_ladder", "prefilter", "list_slices")


@dataclass
class RunRequest:
    query: str
    effort: str = "medium"
    output_schema: dict[str, Any] | None = None
    input_data: list[dict[str, Any]] | None = None
    max_cost: float | None = None  # overrides the preset cap (per run, or per row)
    # Optional model overrides (for model-combination experiments).
    worker_model: str | None = None
    synth_model: str | None = None
    critic_model: str | None = None
    # Default "spec": a cheap reader drafts an answer from the first search; fields confirmed by evidence
    # are accepted, the rest go through the full research loop ("hybrid": the default loop, switching to the
    # official-source loop for software versions, fundraising filings and figures computed from filings).
    # "hybrid" / "v1" / "v2" force a specific loop.
    strategy: str = "spec"
    spec_lenience: str = "fuzzy"
    site_memory: Any = None  # a sitemem.SiteMemory (feature "site_memory")
    preset_overrides: dict | None = None  # e.g. {"max_plan_queries": 8, "gap_rounds": 2}
    features: tuple[str, ...] = DEFAULT_FEATURES  # experimental switches (ideas.FEATURES), applied to the default loop  # strategy "spec" only: strict | fuzzy | loose (see agent_spec.accepted_slots)
    cache: Any = None  # a cache.Cache (v2 only); None disables caching


@dataclass
class _Query:
    q: str
    depth: str = "standard"
    step: str = "search"


class Researcher:
    """Researches one task end to end and returns its answer, grounding and details."""

    def __init__(self, task: str, search_text: str, schema: dict | None, preset: Preset,
                 linkup: Any, llm: Any, tracer: Tracer, date: str):
        self.task = task
        self.search_text = search_text
        self.schema = schema
        self.preset = preset
        self.linkup = linkup
        self.llm = llm
        self.tracer = tracer
        self.date = date
        self.ledger = Ledger()
        self.dirty: set[str] = set()  # source ids with text not yet read
        self.past_queries: list[str] = []
        self.slot_desc: dict[str, str] = field_descriptions(schema) if schema else {}
        self.slots: list[str] = list(self.slot_desc)
        self.plan: dict | None = None
        self.budget_hit = False
        self.rounds_exhausted = False
        self.features: set[str] = set()  # experimental switches, see ideas.py
        self.site_memory = None
        self.extra_reflect_notes = ""

    def has(self, feature: str) -> bool:
        return feature in self.features

    # ------------------------------------------------------------------ run
    async def run(self) -> dict[str, Any]:
        p = self.preset
        first = _Query(self.search_text, p.first_depth, "search:initial")

        if p.plan:
            # Speculative first search runs while the planner thinks, so planning
            # adds cost but (almost) no wall-clock time.
            first_search = asyncio.create_task(self._search_round([first]))
            self.plan = await self._plan()
            await first_search
            if self.plan:
                planned = self.plan["queries"]
                if self.plan["mode"] == "lookup":
                    planned = planned[:1]
                planned_round = self._search_round([
                    _Query(q["q"], q["depth"] if p.allow_deep_search else "standard", "search:plan")
                    for q in planned[: p.max_plan_queries]
                ])
                jobs = [planned_round]
                if self.has("parallel"):
                    jobs.append(self._extract())  # read the first results while the planned searches run
                if self.has("site_memory"):
                    from .sitemem import open_direct
                    jobs.append(open_direct(self))  # go straight to the official record when we know the way
                if self.has("site_search"):
                    from .sitemem import site_search
                    jobs.append(site_search(self))  # the official site's own search box
                await asyncio.gather(*jobs)
        else:
            self.tracer.note("plan:skipped", reason=f"{p.name}: search the task directly")
            await self._search_round([first])

        if not self.slots:
            self.slots = ["answer"]
            self.slot_desc = {"answer": "the direct answer to the task"}

        await self._extract()
        if self.has("site_memory") and p.gap_rounds:  # low effort: no extra lookups
            from .sitemem import hop_from_evidence
            await hop_from_evidence(self)
        if self.has("open_pages"):
            from .ideas import open_pages
            await open_pages(self)
        if self.has("list_slices"):
            from .ideas import list_slices
            from .sources import is_list_task
            if is_list_task(self.task, self.schema) and p.gap_rounds:
                await list_slices(self, rounds=min(3, p.gap_rounds))
        await self._gap_rounds()

        draft = await self._synthesize()
        if draft is None:
            return self._result(None, stop="error", status="failed")
        if p.critic_rounds:
            draft = await self._critic_loop(draft)

        missing = self.ledger.missing_slots(self.slots)
        if self.budget_hit:
            stop = "budget_reached"
        elif missing and self.rounds_exhausted:
            stop = "iteration_limit_reached"
        elif not missing and self.schema:
            stop = "schema_satisfied"
        else:
            stop = "completed"
        return self._result(draft, stop=stop, status="completed")

    # --------------------------------------------------------------- stages
    async def _plan(self) -> dict | None:
        if getattr(self, "_plan_future", None) is not None:  # started speculatively (agent_spec.py)
            fut, self._plan_future = self._plan_future, None
            return await fut
        return await self._plan_impl()

    async def _plan_impl(self) -> dict | None:
        p = self.preset
        slot_rule = (
            P.PLANNER_SLOT_RULE_SCHEMA.format(fields=", ".join(self.slots))
            if self.schema else P.PLANNER_SLOT_RULE_FREE
        )
        system = P.PLANNER_SYSTEM.format(
            date=self.date, slot_rule=slot_rule, max_queries=p.max_plan_queries,
            deep_rule=P.PLANNER_DEEP_ALLOWED if p.allow_deep_search else "",
        )
        schema = P.PLAN_SCHEMA
        if self.has("site_memory"):
            system += P.PLANNER_DIRECT_ADDENDUM
            schema = P.PLAN_SCHEMA_DIRECT
        if self.has("site_search"):
            system += ("" if self.has("site_memory") else "\nAlso return:") + P.PLANNER_SITE_SEARCH_ADDENDUM
            schema = P.with_site_search(schema)
        user = f"Task:\n{self.task}"
        if self.schema:
            user += "\n\nOutput fields:\n" + "\n".join(f"- {k}: {v}" for k, v in self.slot_desc.items())
        try:
            plan = await self.llm.json(
                self.tracer, step="plan", model=p.worker_model, system=system, user=user,
                schema=schema, effort="low", max_tokens=4000,
            )
        except LLMError as exc:
            self.tracer.note("plan:failed", error=str(exc))
            return None
        if not self.schema and plan.get("slots"):
            self.slot_desc = {s["name"]: s["description"] for s in plan["slots"]}
            self.slots = list(self.slot_desc)
        self.tracer.note("plan:result", mode=plan["mode"], slots=self.slots,
                         queries=[q["q"] for q in plan["queries"]])
        return plan

    async def _search_round(self, queries: list[_Query]) -> None:
        fresh = []
        for q in queries:
            key = q.q.strip().lower()
            if key and key not in (x.lower() for x in self.past_queries):
                self.past_queries.append(q.q.strip())
                fresh.append(q)
        if not fresh:
            return
        results = await asyncio.gather(*(
            self.linkup.search(self.tracer, q.q, depth=q.depth,
                               max_results=self.preset.results_per_search, step=q.step)
            for q in fresh
        ))
        for q, rows in zip(fresh, results):
            for r in rows:
                src, new_text = self.ledger.add_source(
                    r.get("url", ""), r.get("name", ""), r.get("content", ""),
                    r.get("publishedAt"), "snippet", q.q,
                )
                if new_text:
                    self.dirty.add(src.id)

    async def _fetch(self, urls: list[str]) -> None:
        async def one(url: str) -> None:
            self.ledger.fetched_urls.add(url)
            if self.has("fetch_ladder") or self.has("site_memory"):
                from .ideas import fetch_ladder
                md = await fetch_ladder(self, url)
            else:
                md = await self.linkup.fetch(self.tracer, url, render_js=False, step="fetch")
                if md is None or len(md) < 500:
                    # Cheap fetch failed or returned a JS shell: retry with rendering.
                    md = await self.linkup.fetch(self.tracer, url, render_js=True, step="fetch:renderJs")
            if md:
                src, _ = self.ledger.add_source(url, "", md, None, "page", None)
                self.dirty.add(src.id)
        await asyncio.gather(*(one(u) for u in urls))

    async def _extract(self) -> None:
        if not self.dirty:
            return
        srcs = [self.ledger.sources[i] for i in self.dirty]
        for s in srcs:
            s.read_text = None
        if self.has("prefilter"):
            from .ideas import prefilter
            dropped = set(s.id for s in srcs)
            srcs = prefilter(self, srcs)
            dropped -= {s.id for s in srcs}
            self.dirty -= dropped
        # Full pages first, then sources surfaced by more queries.
        srcs.sort(key=lambda s: (s.kind == "page", len(s.queries)), reverse=True)
        cap = self.preset.max_sources_per_extract
        picked, skipped = srcs[:cap], srcs[cap:]
        self.dirty.clear()
        if skipped:
            self.tracer.note("extract:capped", read=len(picked), skipped=len(skipped))

        system = P.EXTRACT_SYSTEM.format(date=self.date)
        slots_txt = "\n".join(f"- {k}: {v}" for k, v in self.slot_desc.items())

        async def batch(chunk) -> None:
            docs = []
            for s in chunk:
                limit = self.preset.page_chars if s.kind == "page" else self.preset.snippet_chars
                docs.append(
                    f'<source id="{s.id}" title="{_attr(s.title)}" url="{_attr(s.url)}" '
                    f'published="{s.published_at or "unknown"}">\n{(getattr(s, "read_text", None) or s.content)[:limit]}\n</source>'
                )
            user = f"Task:\n{self.task}\n\nSlots:\n{slots_txt}\n\nSources:\n" + "\n\n".join(docs)
            try:
                out = await self.llm.json(
                    self.tracer, step="extract", model=self.preset.worker_model, system=system,
                    user=user, schema=P.EXTRACT_SCHEMA, effort="low", max_tokens=8000,
                )
            except LLMError as exc:
                self.tracer.note("extract:failed", error=str(exc), sources=[s.id for s in chunk])
                return
            for e in out.get("evidence", []):
                slot = self._match_slot(e["slot"])
                self.ledger.add_evidence(slot, e["value"], e["source_id"], e["quote"], e.get("entity"))

        before_ok, before_bad = len(self.ledger.evidence), len(self.ledger.rejected)
        await asyncio.gather(*(batch(picked[i:i + EXTRACT_BATCH])
                               for i in range(0, len(picked), EXTRACT_BATCH)))
        self.tracer.note(
            "verify",
            verified=len(self.ledger.evidence) - before_ok,
            rejected=len(self.ledger.rejected) - before_bad,
            missingSlots=self.ledger.missing_slots(self.slots),
        )

    async def _todo(self) -> list[str]:
        """Fields that still need work before stopping."""
        missing = self.ledger.missing_slots(self.slots)
        if missing:
            return missing
        if self.has("indep"):
            from .ideas import settled_slots
            settled = settled_slots(self)
            missing = [s for s in self.slots if s not in settled]
            if missing:
                self.tracer.note("indep:unsettled", fields=missing)
                return missing
        if self.has("verify_stop"):
            from .ideas import unsatisfied
            return await unsatisfied(self)
        return []

    async def _gap_rounds(self) -> None:
        p = self.preset
        rounds = p.gap_rounds + (1 if (self.has("verify_stop") or self.has("indep")) and p.gap_rounds else 0)
        for r in range(rounds):
            missing = await self._todo()
            if not missing:
                self.tracer.note("gap:skipped", reason="every slot has verified evidence")
                return
            if self.tracer.over_budget(0.85):
                self.budget_hit = True
                self.tracer.note("gap:stopped", reason="85% of budget spent; answering now")
                return
            decision = await self._reflect(missing)
            if decision is None or decision["done"]:
                return
            before = len(self.ledger.evidence)
            queries = [_Query(q["q"], q["depth"] if p.allow_deep_search else "standard", f"search:gap{r + 1}")
                       for q in decision["queries"][: p.max_gap_queries]]
            await asyncio.gather(self._search_round(queries),
                                 self._fetch(decision["fetch_urls"][: p.max_fetches_per_round]))
            await self._extract()
            gained = len(self.ledger.evidence) - before
            if gained == 0:
                self.tracer.note("gap:stopped", reason="round added no verified evidence")
                return
        if p.gap_rounds and self.ledger.missing_slots(self.slots):
            self.rounds_exhausted = True

    async def _reflect(self, missing: list[str]) -> dict | None:
        p = self.preset
        cands = self.ledger.candidate_fetch_urls(limit=8)
        system = P.REFLECT_SYSTEM.format(date=self.date, max_queries=p.max_gap_queries,
                                         max_fetches=p.max_fetches_per_round)
        evidence = [
            {"slot": e.slot, "entity": e.entity, "value": e.value,
             "source": self.ledger.sources[e.source_id].domain}
            for e in self.ledger.evidence
        ]
        user = (
            f"Task:\n{self.task}\n\nSlots:\n"
            + "\n".join(f"- {k}: {v}" for k, v in self.slot_desc.items())
            + f"\n\nVerified evidence so far:\n{json.dumps(evidence, ensure_ascii=False)}"
            + f"\n\nSlots that still need work: {missing}"
            + (f"\n\nChecker notes:\n{self.extra_reflect_notes}" if self.extra_reflect_notes else "")
            + f"\n\nQueries already run:\n" + "\n".join(f"- {q}" for q in self.past_queries)
            + "\n\nCandidate pages (seen only as snippets):\n"
            + "\n".join(f"- {s.url} | {s.title} | {s.content[:200]!r}" for s in cands)
        )
        try:
            out = await self.llm.json(
                self.tracer, step="reflect", model=p.worker_model, system=system, user=user,
                schema=P.REFLECT_SCHEMA, effort="medium", max_tokens=4000,
            )
        except LLMError as exc:
            self.tracer.note("reflect:failed", error=str(exc))
            return None
        allowed = {s.url for s in cands}
        out["fetch_urls"] = [u for u in out["fetch_urls"] if u in allowed]
        self.tracer.note("reflect:result", done=out["done"], reason=out["reason"],
                         queries=[q["q"] for q in out["queries"]], fetch=out["fetch_urls"])
        return out

    async def _synthesize(self) -> dict | None:
        p = self.preset
        if not self.ledger.evidence:
            self.tracer.note("synthesize:skipped", reason="no verified evidence")
            return {"answer": "I could not find verifiable evidence for this task.",
                    "grounding": [], "data": None}
        strict = to_strict(self.schema) if self.schema else None
        system = P.SYNTH_SYSTEM.format(
            date=self.date,
            grounding_rule=P.GROUNDING_RULE_SCHEMA if self.schema else P.GROUNDING_RULE_TEXT,
        )
        user = f"Task:\n{self.task}\n\n"
        if self.schema:
            user += "Output fields:\n" + "\n".join(f"- {k}: {v}" for k, v in self.slot_desc.items()) + "\n\n"
        ev = self.ledger.evidence_for_prompt()
        if self.has("indep"):
            from . import sources as SRC
            from .ideas import candidates, tier
            support = {}
            for slot in self.slots:
                for c in candidates(self, slot):
                    for i in c["ids"]:
                        support[i] = c["support"]
            for item in ev:
                e = self.ledger.get(item["id"])
                item["trust"] = SRC.TIER_NAME[tier(self, self.ledger.sources[e.source_id])]
                item["independent_sources_for_this_value"] = support.get(item["id"], 0)
            system += ("\nEach evidence item shows its trust and how many INDEPENDENT sources (copies counted once)"
                       " back its value. Prefer official sources, then values with more independent support.")
        user += "Verified evidence:\n" + json.dumps(ev, ensure_ascii=False, indent=1)
        raw = None
        if self.has("ranked_table"):
            from .ideas import RANK_NOTE, ranked_table
            table, raw = ranked_table(self)
            system += RANK_NOTE
            user += table
        try:
            draft = await self.llm.json(
                self.tracer, step="synthesize", model=p.synth_model, system=system, user=user,
                schema=P.synth_schema(strict), effort=p.synth_effort, max_tokens=16000,
            )
        except LLMError as exc:
            self.tracer.note("synthesize:failed", error=str(exc))
            return None
        if raw:
            from .ideas import enforce_ranked
            enforce_ranked(self, draft, raw)
        return draft

    async def _critique(self, draft: dict) -> list[dict] | None:
        user = (
            f"Task:\n{self.task}\n\nDraft answer:\n{json.dumps(draft, ensure_ascii=False, indent=1)}"
            f"\n\nEvidence ledger:\n{json.dumps(self.ledger.evidence_for_prompt(), ensure_ascii=False)}"
        )
        try:
            out = await self.llm.json(
                self.tracer, step="critique", model=self.preset.critic_model,
                system=P.CRITIC_SYSTEM.format(date=self.date), user=user,
                schema=P.CRITIC_SCHEMA, effort="medium", max_tokens=8000,
            )
        except LLMError as exc:
            self.tracer.note("critique:failed", error=str(exc))
            return None
        return out["issues"]

    async def _critic_loop(self, draft: dict) -> dict:
        issues = await self._critique(draft)
        for r in range(self.preset.critic_rounds):
            if not issues:
                self.tracer.note("critique:clean", round=r + 1)
                return draft
            if self.tracer.over_budget(0.85):
                self.budget_hit = True
                self.tracer.note("critique:stopped", reason="85% of budget spent")
                return draft
            fixes = [_Query(i["fix_query"], "standard", f"search:fix{r + 1}")
                     for i in issues if i["fix_query"].strip()][: self.preset.max_gap_queries]
            if not fixes:
                self.tracer.note("critique:stopped", reason="no issue can be fixed by searching")
                return draft
            before = len(self.ledger.evidence)
            await self._search_round(fixes)
            await self._extract()
            if len(self.ledger.evidence) == before:
                self.tracer.note("critique:stopped", reason="fix searches found no new evidence")
                return draft
            revised = await self._synthesize()
            new_issues = await self._critique(revised) if revised else None
            if revised is None or new_issues is None or len(new_issues) >= len(issues):
                self.tracer.note("critique:reverted", before=len(issues),
                                 after=None if new_issues is None else len(new_issues))
                return draft
            self.tracer.note("critique:accepted", before=len(issues), after=len(new_issues))
            draft, issues = revised, new_issues
        return draft

    # ------------------------------------------------------------ helpers
    def _match_slot(self, slot: str) -> str:
        if slot in self.slot_desc:
            return slot
        generic = re.sub(r"\[\d+\]", "[]", slot)
        return generic if generic in self.slot_desc else slot

    def _result(self, draft: dict | None, stop: str, status: str) -> dict[str, Any]:
        grounding, ungrounded, schema_errors = [], [], []
        structured = None
        if draft:
            for g in draft.get("grounding", []):
                evs = [e for e in (self.ledger.get(i) for i in g["evidence_ids"]) if e]
                citations, seen = [], set()
                for e in evs:
                    if e.url in seen:
                        continue
                    seen.add(e.url)
                    src = self.ledger.sources[e.source_id]
                    citations.append({"url": e.url, "title": src.title, "excerpt": e.quote,
                                      "evidenceId": e.id})
                domains = {self.ledger.sources[e.source_id].domain for e in evs}
                confidence = "high" if len(domains) >= 2 else "medium" if evs else "low"
                grounding.append({"field": g["field"], "citations": citations, "confidence": confidence})
            if self.schema:
                structured = draft.get("data")
                schema_errors = validate(structured, self.schema)
                grounded = {g["field"] for g in grounding if g["citations"]}
                for path in concrete_leaf_paths(structured):
                    if path not in grounded:
                        ungrounded.append(path)
                        if path not in {g["field"] for g in grounding}:
                            grounding.append({"field": path, "citations": [], "confidence": "low"})
        return {
            "status": status,
            "stopReason": stop,
            "text": draft.get("answer") if draft else None,
            "structured": structured,
            "grounding": grounding,
            "details": {
                "plan": self.plan,
                "slots": self.slot_desc,
                "queries": self.past_queries,
                "evidence": [e.to_dict() for e in self.ledger.evidence],
                "rejectedEvidence": self.ledger.rejected,
                "sources": [{"id": s.id, "url": s.url, "title": s.title, "kind": s.kind,
                             "published": s.published_at} for s in self.ledger.sources.values()],
                "metrics": {
                    "verifiedEvidence": len(self.ledger.evidence),
                    "rejectedEvidence": len(self.ledger.rejected),
                    "missingSlots": self.ledger.missing_slots(self.slots),
                    "ungroundedFields": ungrounded,
                    "schemaErrors": schema_errors,
                },
            },
        }


def _attr(s: str) -> str:
    return s.replace('"', "'").replace("\n", " ")[:200]


def _row_search_text(query: str, row: dict) -> str:
    values = " ".join(str(v) for v in row.values() if isinstance(v, (str, int, float)))
    return f"{values} {query}"[:400]


def _make(req: RunRequest, task: str, search_text: str, preset, linkup, llm, tracer, date):
    strategy = req.strategy
    if strategy == "spec":
        from .agent_spec import SpeculativeResearcher
        from .sources import hybrid_route, is_list_task
        kind = hybrid_route(task)
        inner = _make(RunRequest(**{**req.__dict__, "strategy": "hybrid"}), task, search_text, preset, linkup,
                      llm, tracer, date)
        # High effort always does the full research; the shortcut is for low and medium.
        fast = (kind is None and not is_list_task(task, req.output_schema) and not req.input_data
                and req.effort != "high")
        tracer.note("route:spec", fastPath=fast)
        return SpeculativeResearcher(inner, use_fast_path=fast, lenience=req.spec_lenience)
    if strategy == "hybrid":
        from .sources import hybrid_route
        kind = hybrid_route(task)
        tracer.note("route:hybrid", questionType=kind or "default", agent="v2b" if kind else "v1")
        strategy = "v2" if kind else "v1"
    if strategy == "v2":
        from .agent_v2 import ResearcherV2
        r2 = ResearcherV2(task, search_text, req.output_schema, preset, linkup, llm, tracer, date,
                          cache=req.cache, effort=req.effort)
        r2.features = set(req.features) & {"fetch_ladder", "site_memory", "site_search"}
        r2.site_memory = req.site_memory
        return r2
    r = Researcher(task, search_text, req.output_schema, preset, linkup, llm, tracer, date)
    r.features = set(req.features)
    r.site_memory = req.site_memory
    if r.has("parallel"):
        from .ideas import HedgedLinkup
        r.linkup = HedgedLinkup(r.linkup)
    return r


async def run_agent(req: RunRequest, *, linkup: Any = None, llm: Any = None) -> dict[str, Any]:
    preset = get_preset(req.effort)
    overrides = {k: getattr(req, k) for k in ("worker_model", "synth_model", "critic_model") if getattr(req, k)}
    if overrides:
        tag = "+".join(f"{k.split('_')[0]}={v}" for k, v in overrides.items())
        preset = replace(preset, name=f"{preset.name}[{tag}]", **overrides)
    if req.preset_overrides:
        preset = replace(preset, name=preset.name + "*", **req.preset_overrides)
    if "site_memory" in req.features and req.site_memory is None:
        from .sitemem import SiteMemory
        req.site_memory = SiteMemory(os.environ.get("LINKUP_AGENT_SITE_MEMORY", ".cache/site_memory.sqlite"))
    cap = req.max_cost or preset.max_cost
    date = dt.date.today().isoformat()
    owns_linkup = linkup is None
    linkup = linkup or LinkupClient()
    llm = llm or ClaudeLLM()
    t0 = time.perf_counter()
    try:
        if req.input_data:
            sem = asyncio.Semaphore(preset.row_concurrency)
            tracers: list[Tracer] = []

            async def one(i: int, row: dict) -> dict:
                async with sem:
                    tracer = Tracer(cap, label=str(i))
                    tracers.append(tracer)
                    task = f"{req.query}\n\nInput row:\n{json.dumps(row, ensure_ascii=False)}"
                    r = _make(req, task, _row_search_text(req.query, row), preset, linkup, llm, tracer, date)
                    try:
                        return await r.run()
                    except Exception as exc:  # one bad row must not sink the batch
                        tracer.note("row:failed", error=repr(exc))
                        return {"status": "failed", "stopReason": "error", "text": None,
                                "structured": None, "grounding": [], "details": {"error": repr(exc)}}

            rows = await asyncio.gather(*(one(i, row) for i, row in enumerate(req.input_data)))
            cost, usage, steps = merge_tracers(tracers)
            stop = max((r["stopReason"] for r in rows), key=STOP_SEVERITY.index)
            output = {
                "text": "\n\n".join(f"**Row {i}:** {r['text'] or 'failed'}" for i, r in enumerate(rows)),
                "structured": [r["structured"] for r in rows] if req.output_schema else None,
                "grounding": [{**g, "field": f"[{i}].{g['field']}"}
                              for i, r in enumerate(rows) for g in r["grounding"]],
            }
            status = "failed" if all(r["status"] == "failed" for r in rows) else "completed"
            details = {"rows": [{"input": row, **r["details"], "stopReason": r["stopReason"]}
                                for row, r in zip(req.input_data, rows)]}
        else:
            tracer = Tracer(cap)
            r = _make(req, req.query, req.query[:1000], preset, linkup, llm, tracer, date)
            res = await r.run()
            cost, usage, steps = tracer.cost_dict(), tracer.usage, tracer.steps
            output = {"text": res["text"], "structured": res["structured"], "grounding": res["grounding"]}
            status, stop, details = res["status"], res["stopReason"], res["details"]
    finally:
        if owns_linkup:
            await linkup.aclose()

    return {
        "id": f"run_{uuid.uuid4().hex[:12]}",
        "status": status,
        "stopReason": stop,
        "query": req.query,
        "effort": req.effort,
        "preset": preset.name + ({"v2": "+v2", "hybrid": "+hybrid", "spec": "+spec"}.get(req.strategy, "")),
        "output": output,
        "usage": usage,
        "costDollars": cost,
        "durationMs": int((time.perf_counter() - t0) * 1000),
        "trace": {"presetConfig": preset.to_dict(), "steps": steps, **details},
    }
