"""GPT models via the Codex CLI signed in with a ChatGPT account (experiments only).

Each call runs `codex exec` with a JSON output schema in an empty, read-only,
ephemeral session. There is no per-token bill (ChatGPT subscription), so cost is
recorded as $0 and tokens are kept in the trace. Note: the CLI adds ~2s and
~15K tokens of harness prompt per call, so GPT timings include that overhead.
"""

from __future__ import annotations

import asyncio
import json
import os
import pathlib
import tempfile
from typing import Any

from .llm import ClaudeLLM, LLMError
from .trace import Tracer

CODEX_HOME = pathlib.Path(tempfile.gettempdir()) / "linkup-agent-codex" / "home"
WORKDIR = pathlib.Path(tempfile.gettempdir()) / "linkup-agent-codex" / "work"


def _prepare_home() -> None:
    """A clean CODEX_HOME: just the login, no user config, instructions or MCP servers."""
    CODEX_HOME.mkdir(parents=True, exist_ok=True)
    WORKDIR.mkdir(parents=True, exist_ok=True)
    auth = CODEX_HOME / "auth.json"
    if not auth.exists():
        auth.symlink_to(pathlib.Path.home() / ".codex" / "auth.json")
    (CODEX_HOME / "config.toml").touch()


class CodexLLM:
    def __init__(self, concurrency: int = 4, timeout: float = 300):
        _prepare_home()
        self._sem = asyncio.Semaphore(concurrency)
        self._timeout = timeout

    async def json(self, tracer: Tracer, *, step: str, model: str, system: str, user: str,
                   schema: dict[str, Any], effort: str = "low", max_tokens: int = 16000) -> dict[str, Any]:
        prompt = (
            "Answer directly from the text below. Do not run commands, read files or browse.\n\n"
            f"<instructions>\n{system}\n</instructions>\n\n{user}"
        )
        with tempfile.TemporaryDirectory() as tmp:
            schema_path = pathlib.Path(tmp) / "schema.json"
            out_path = pathlib.Path(tmp) / "out.txt"
            schema_path.write_text(json.dumps(schema))
            cmd = ["codex", "exec", "--ephemeral", "--skip-git-repo-check", "-s", "read-only",
                   "-C", str(WORKDIR), "-m", model, "-c", f"model_reasoning_effort={effort}",
                   "--output-schema", str(schema_path), "--json", "-o", str(out_path), "-"]
            async with self._sem:
                started = tracer.now_ms()
                proc = await asyncio.create_subprocess_exec(
                    *cmd, stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
                    stderr=asyncio.subprocess.STDOUT, env={**os.environ, "CODEX_HOME": str(CODEX_HOME)},
                )
                try:
                    stdout, _ = await asyncio.wait_for(proc.communicate(prompt.encode()), self._timeout)
                except asyncio.TimeoutError:
                    proc.kill()
                    tracer.record("llm", step, started, 0.0, model=model, error="codex timeout")
                    raise LLMError(f"{step}: codex timeout") from None
            usage, error = {}, None
            for line in stdout.decode(errors="replace").splitlines():
                try:
                    ev = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if ev.get("type") == "turn.completed":
                    usage = ev.get("usage") or {}
                elif ev.get("type") in ("turn.failed", "error"):
                    error = str(ev.get("error") or ev.get("message"))[:300]
            tracer.record("llm", step, started, 0.0, model=model, effort=effort,
                          inputTokens=usage.get("input_tokens", 0), outputTokens=usage.get("output_tokens", 0),
                          billing="chatgpt-subscription", error=error)
            text = out_path.read_text() if out_path.exists() else ""
        if not text:
            raise LLMError(f"{step}: codex returned nothing ({error})")
        try:
            return json.loads(text)
        except json.JSONDecodeError as exc:
            raise LLMError(f"{step}: invalid JSON from codex: {exc}") from exc


class RouterLLM:
    """Sends claude-* models to the Claude API and gpt-* models to Codex."""

    def __init__(self) -> None:
        self.claude = ClaudeLLM()
        self._codex: CodexLLM | None = None

    async def json(self, tracer: Tracer, *, model: str, **kw: Any) -> dict[str, Any]:
        if model.startswith("gpt-"):
            self._codex = self._codex or CodexLLM()
            return await self._codex.json(tracer, model=model, **kw)
        return await self.claude.json(tracer, model=model, **kw)
