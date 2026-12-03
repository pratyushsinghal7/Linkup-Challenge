"""Thin Claude wrapper: JSON-schema-constrained calls with cost tracking."""

from __future__ import annotations

import json
from typing import Any

import anthropic

from .trace import Tracer, llm_cost

# Models that get Anthropic's server-side refusal fallback (opt-in, recommended).
FALLBACK_ENABLED = {"claude-opus-5-5", "claude-sonnet-5-5", "claude-fable-5-2"}
FALLBACK_BETA = "server-side-fallback-2026-07-01"


class LLMError(RuntimeError):
    pass


class ClaudeLLM:
    def __init__(self, client: anthropic.AsyncAnthropic | None = None):
        self.client = client or anthropic.AsyncAnthropic()

    async def json(
        self,
        tracer: Tracer,
        *,
        step: str,
        model: str,
        system: str,
        user: str,
        schema: dict[str, Any],
        effort: str = "low",
        max_tokens: int = 16000,
    ) -> dict[str, Any]:
        kwargs: dict[str, Any] = dict(
            model=model,
            max_tokens=max_tokens,
            system=system,
            messages=[{"role": "user", "content": user}],
            output_config={
                "effort": effort,
                "format": {"type": "json_schema", "schema": schema},
            },
        )
        started = tracer.now_ms()
        try:
            if model in FALLBACK_ENABLED:
                resp = await self.client.beta.messages.create(
                    betas=[FALLBACK_BETA], fallbacks="default", **kwargs
                )
            else:
                resp = await self.client.messages.create(**kwargs)
        except anthropic.APIStatusError as exc:
            tracer.record("llm", step, started, 0.0, model=model, error=f"{exc.status_code}: {exc.message}")
            raise LLMError(f"{step}: {exc.status_code} {exc.message}") from exc
        except anthropic.APIConnectionError as exc:
            tracer.record("llm", step, started, 0.0, model=model, error="connection error")
            raise LLMError(f"{step}: connection error") from exc

        u = resp.usage
        in_tok = u.input_tokens or 0
        out_tok = u.output_tokens or 0
        cache_w = getattr(u, "cache_creation_input_tokens", 0) or 0
        cache_r = getattr(u, "cache_read_input_tokens", 0) or 0
        cost = llm_cost(resp.model, in_tok, out_tok, cache_w, cache_r, fallback_model=model)
        tracer.record(
            "llm",
            step,
            started,
            cost,
            model=resp.model,
            effort=effort,
            inputTokens=in_tok + cache_w + cache_r,
            outputTokens=out_tok,
            stopReason=resp.stop_reason,
        )

        if resp.stop_reason == "refusal":
            raise LLMError(f"{step}: model refused")
        if resp.stop_reason == "max_tokens":
            raise LLMError(f"{step}: hit max_tokens before finishing JSON")
        text = next((b.text for b in resp.content if b.type == "text"), None)
        if text is None:
            raise LLMError(f"{step}: no text block in response")
        try:
            return json.loads(text)
        except json.JSONDecodeError as exc:
            raise LLMError(f"{step}: invalid JSON: {exc}") from exc
