"""Offline fakes for Linkup and Claude so the loop can be tested without keys."""

from __future__ import annotations

from typing import Any, Callable

from linkup_agent.trace import LINKUP_SEARCH_PRICES, linkup_fetch_price


class FakeLinkup:
    def __init__(self, search_results: dict[str, list[dict]] | Callable[[str], list[dict]],
                 pages: dict[str, str] | None = None):
        self._results = search_results
        self.pages = pages or {}
        self.searches: list[tuple[str, str]] = []
        self.fetches: list[tuple[str, bool]] = []

    async def search(self, tracer, q, depth="standard", max_results=10, step="search", from_date=None, **kw):
        started = tracer.now_ms()
        self.searches.append((q, depth))
        if callable(self._results):
            rows = self._results(q)
        else:
            rows = next((v for k, v in self._results.items() if k.lower() in q.lower()), [])
        tracer.record("search", step, started, LINKUP_SEARCH_PRICES[depth], query=q, depth=depth,
                      results=len(rows))
        return rows[:max_results]

    async def fetch(self, tracer, url, render_js=False, step="fetch", **kw):
        started = tracer.now_ms()
        self.fetches.append((url, render_js))
        md = self.pages.get(url)
        tracer.record("fetch", step, started, linkup_fetch_price(render_js), url=url)
        return md

    async def aclose(self):
        pass


def result(url: str, name: str, content: str, published: str | None = None) -> dict:
    r = {"type": "text", "url": url, "name": name, "content": content, "favicon": ""}
    if published:
        r["publishedAt"] = published
    return r


class FakeLLM:
    """Scripted Claude: handlers[step] is a dict, or a function(user_prompt, call_index) -> dict."""

    def __init__(self, handlers: dict[str, Any], cost_per_call: float = 0.001):
        self.handlers = handlers
        self.calls: list[dict] = []
        self.cost_per_call = cost_per_call

    async def json(self, tracer, *, step, model, system, user, schema, effort="low", max_tokens=16000):
        n = sum(1 for c in self.calls if c["step"] == step)
        self.calls.append({"step": step, "model": model, "user": user, "schema": schema, "effort": effort})
        started = tracer.now_ms()
        h = self.handlers[step]
        out = h(user, n) if callable(h) else h
        tracer.record("llm", step, started, self.cost_per_call, model=model, inputTokens=100, outputTokens=50)
        return out

    def steps(self) -> list[str]:
        return [c["step"] for c in self.calls]
