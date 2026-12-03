"""Run trace: every tool call and LLM call, with tokens, dollars and timing."""

from __future__ import annotations

import time
from typing import Any

# $ per million tokens (input, output). Anthropic first-party list prices.
LLM_PRICES: dict[str, tuple[float, float]] = {
    "claude-opus-5-5": (4.00, 20.00),
    "claude-sonnet-5-5": (2.00, 10.00),
    "claude-haiku-5-5": (0.10, 0.50),
    "claude-fable-5-2": (8.00, 40.00),
    # Possible server-side refusal fallbacks.
    "claude-opus-5": (5.00, 25.00),
    "claude-opus-4-8": (5.00, 25.00),
    "claude-sonnet-5": (2.00, 10.00),
}
HAIKU_LONG_PROMPT = (0.50, 2.50)  # Haiku 5.5 above 100K prompt tokens

# Linkup list prices per call.
LINKUP_SEARCH_PRICES = {"flash": 0.005, "fast": 0.005, "standard": 0.005, "deep": 0.05}


def linkup_fetch_price(render_js: bool, mode: str = "standard") -> float:
    if mode == "pro":
        return 0.01 if render_js else 0.005
    return 0.005 if render_js else 0.001


def llm_cost(model: str, input_tokens: int, output_tokens: int,
             cache_write: int = 0, cache_read: int = 0, fallback_model: str | None = None) -> float:
    prices = LLM_PRICES.get(model) or LLM_PRICES.get(fallback_model or "", (4.00, 20.00))
    if model == "claude-haiku-5-5" and input_tokens + cache_write + cache_read > 100_000:
        prices = HAIKU_LONG_PROMPT
    p_in, p_out = prices
    return (
        input_tokens * p_in
        + cache_write * p_in * 1.25
        + cache_read * p_in * 0.10
        + output_tokens * p_out
    ) / 1_000_000


class Tracer:
    """Collects steps and running cost for one run (or one input row)."""

    def __init__(self, max_cost: float, label: str | None = None):
        self.max_cost = max_cost
        self.label = label
        self.t0 = time.perf_counter()
        self.steps: list[dict[str, Any]] = []
        self.cost = {"llm": 0.0, "search": 0.0, "fetch": 0.0}
        self.usage = {
            "llmCalls": 0,
            "searches": 0,
            "fetches": 0,
            "inputTokens": 0,
            "outputTokens": 0,
        }

    # -- recording -------------------------------------------------------
    def now_ms(self) -> int:
        return int((time.perf_counter() - self.t0) * 1000)

    def record(self, kind: str, step: str, started_ms: int, cost: float, **fields: Any) -> None:
        entry = {
            "kind": kind,
            "step": step,
            "startMs": started_ms,
            "durationMs": self.now_ms() - started_ms,
            "costDollars": round(cost, 6),
        }
        if self.label is not None:
            entry["row"] = self.label
        entry.update(fields)
        self.steps.append(entry)
        bucket = {"llm": "llm", "search": "search", "fetch": "fetch"}.get(kind)
        if bucket:
            self.cost[bucket] += cost
        if kind == "llm":
            self.usage["llmCalls"] += 1
            self.usage["inputTokens"] += fields.get("inputTokens", 0)
            self.usage["outputTokens"] += fields.get("outputTokens", 0)
        elif kind == "search":
            self.usage["searches"] += 1
        elif kind == "fetch":
            self.usage["fetches"] += 1

    def note(self, step: str, **fields: Any) -> None:
        """A zero-cost decision record (e.g. 'skipped planning', 'stopped: no gain')."""
        self.record("decision", step, self.now_ms(), 0.0, **fields)

    # -- budget ------------------------------------------------------------
    @property
    def total_cost(self) -> float:
        return sum(self.cost.values())

    def over_budget(self, fraction: float = 1.0) -> bool:
        return self.total_cost >= self.max_cost * fraction

    # -- export -------------------------------------------------------------
    def cost_dict(self) -> dict[str, float]:
        out = {k: round(v, 6) for k, v in self.cost.items()}
        out["total"] = round(self.total_cost, 6)
        return out


def merge_tracers(tracers: list[Tracer]) -> tuple[dict, dict, list]:
    cost = {"llm": 0.0, "search": 0.0, "fetch": 0.0}
    usage = {"llmCalls": 0, "searches": 0, "fetches": 0, "inputTokens": 0, "outputTokens": 0}
    steps: list = []
    for t in tracers:
        for k in cost:
            cost[k] += t.cost[k]
        for k in usage:
            usage[k] += t.usage[k]
        steps.extend(t.steps)
    cost_out = {k: round(v, 6) for k, v in cost.items()}
    cost_out["total"] = round(sum(cost.values()), 6)
    return cost_out, usage, steps
