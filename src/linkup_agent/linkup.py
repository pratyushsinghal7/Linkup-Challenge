"""Async client for Linkup /search and /fetch — the agent's only web tools."""

from __future__ import annotations

import asyncio
import json
import os
from typing import Any

import httpx

from .trace import LINKUP_SEARCH_PRICES, Tracer, linkup_fetch_price

BASE_URL = "https://api.linkup.so/v1"


class LinkupError(RuntimeError):
    pass


class LinkupClient:
    def __init__(self, api_key: str | None = None, timeout: float = 60.0, max_retries: int = 2):
        key = api_key or os.environ.get("LINKUP_API_KEY")
        if not key:
            raise LinkupError("LINKUP_API_KEY is not set")
        self._http = httpx.AsyncClient(
            base_url=BASE_URL,
            timeout=timeout,
            headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
        )
        self._max_retries = max_retries
        self.fetch_errors: dict[str, str] = {}

    async def aclose(self) -> None:
        await self._http.aclose()

    async def _post(self, path: str, body: dict[str, Any]) -> dict[str, Any]:
        last_exc: Exception | None = None
        for attempt in range(self._max_retries + 1):
            try:
                r = await self._http.post(path, json=body)
                if r.status_code == 429 or r.status_code >= 500:
                    raise LinkupError(f"{path} -> HTTP {r.status_code}: {r.text[:300]}")
                if r.status_code >= 400:
                    # Not retryable (bad request, auth, unreachable page...).
                    raise LinkupError(f"{path} -> HTTP {r.status_code}: {r.text[:300]}")
                return r.json()
            except (httpx.TransportError, LinkupError) as exc:
                last_exc = exc
                retryable = isinstance(exc, httpx.TransportError) or (
                    "HTTP 429" in str(exc) or "HTTP 5" in str(exc)
                )
                if not retryable or attempt == self._max_retries:
                    break
                await asyncio.sleep(0.8 * 2**attempt)
        raise LinkupError(str(last_exc))

    async def search(
        self,
        tracer: Tracer,
        q: str,
        depth: str = "standard",
        max_results: int = 10,
        step: str = "search",
        from_date: str | None = None,
        include_domains: list[str] | None = None,
        cache: Any = None,
    ) -> list[dict[str, Any]]:
        body: dict[str, Any] = {
            "q": q,
            "depth": depth,
            "outputType": "searchResults",
            "maxResults": max_results,
        }
        if from_date:
            body["fromDate"] = from_date
        if include_domains:
            body["includeDomains"] = include_domains
        started = tracer.now_ms()
        key = "search:" + json.dumps(body, sort_keys=True)
        if cache is not None:
            hit = cache.get_kv(key, 15 * 60)
            if hit is not None:
                cache.hits["search"] += 1
                tracer.record("search", step, started, 0.0, query=q, depth=depth, results=len(hit),
                              cached=True, domains=include_domains)
                return hit
        try:
            data = await self._post("/search", body)
        except LinkupError as exc:
            tracer.record("search", step, started, 0.0, query=q, depth=depth, error=str(exc))
            return []
        results = [r for r in data.get("results", []) if r.get("type") == "text"]
        tracer.record(
            "search",
            step,
            started,
            LINKUP_SEARCH_PRICES.get(depth, 0.005),
            query=q,
            depth=depth,
            results=len(results),
            urls=[r.get("url") for r in results],
            domains=include_domains,
        )
        if cache is not None:
            cache.put_kv(key, results)
        return results

    async def fetch(self, tracer: Tracer, url: str, render_js: bool = False, step: str = "fetch",
                    cache: Any = None, mode: str = "standard") -> str | None:
        body = {"url": url, "renderJs": render_js, "mode": mode}
        started = tracer.now_ms()
        key = f"page:{mode}:{render_js}:{url}"
        if cache is not None:
            hit = cache.get_kv(key, 15 * 60)
            if hit is not None:
                cache.hits["page"] += 1
                tracer.record("fetch", step, started, 0.0, url=url, renderJs=render_js, chars=len(hit), cached=True)
                return hit
        try:
            data = await self._post("/fetch", body)
        except LinkupError as exc:
            # Failed fetches are still billed conservatively at zero; we don't know.
            tracer.record("fetch", step, started, 0.0, url=url, renderJs=render_js, mode=mode, error=str(exc))
            self.fetch_errors[url] = str(exc)
            return None
        markdown = data.get("markdown") or ""
        tracer.record(
            "fetch",
            step,
            started,
            linkup_fetch_price(render_js, mode),
            url=url,
            renderJs=render_js,
            mode=mode,
            chars=len(markdown),
        )
        if cache is not None and markdown:
            cache.put_kv(key, markdown)
        return markdown
