"""Command line: linkup-agent "query" --effort medium [--schema f.json] [--input rows.json]"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import pathlib
import sys

from .agent import RunRequest, run_agent
from .env import load_dotenv


def _load_json(path: str | None):
    if not path:
        return None
    return json.loads(pathlib.Path(path).read_text())


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="linkup-agent", description=__doc__)
    ap.add_argument("query", help="the research task")
    ap.add_argument("--effort", choices=["low", "medium", "high"], default="medium")
    ap.add_argument("--schema", help="path to a JSON Schema file for structured output")
    ap.add_argument("--input", help="path to a JSON array of rows to enrich (input.data)")
    ap.add_argument("--max-cost", type=float, help="override the preset's $ cap (per run / per row)")
    ap.add_argument("--out", help="write the full run (with trace) to this JSON file")
    args = ap.parse_args(argv)
    load_dotenv()
    if not os.environ.get("LINKUP_API_KEY"):
        print("error: set LINKUP_API_KEY (and ANTHROPIC_API_KEY) first", file=sys.stderr)
        return 2

    req = RunRequest(
        query=args.query,
        effort=args.effort,
        output_schema=_load_json(args.schema),
        input_data=_load_json(args.input),
        max_cost=args.max_cost,
    )
    run = asyncio.run(run_agent(req))

    if args.out:
        out = pathlib.Path(args.out)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(run, indent=2, ensure_ascii=False))

    o = run["output"]
    print(o["text"] or "(no answer)")
    if o["structured"] is not None:
        print("\nStructured:\n" + json.dumps(o["structured"], indent=2, ensure_ascii=False))
    print("\nGrounding:")
    for g in o["grounding"]:
        urls = ", ".join(c["url"] for c in g["citations"]) or "no source"
        print(f"  - {g['field']} [{g['confidence']}] {urls}")
    c, u = run["costDollars"], run["usage"]
    print(
        f"\n{run['preset']} | {run['status']} / {run['stopReason']} | ${c['total']:.4f} "
        f"(llm ${c['llm']:.4f}, search ${c['search']:.4f}, fetch ${c['fetch']:.4f}) | "
        f"{run['durationMs'] / 1000:.1f}s | {u['searches']} searches, {u['fetches']} fetches, "
        f"{u['llmCalls']} LLM calls, {u['inputTokens']}+{u['outputTokens']} tokens",
        file=sys.stderr,
    )
    if args.out:
        print(f"Full trace: {args.out}", file=sys.stderr)
    return 0 if run["status"] == "completed" else 1


if __name__ == "__main__":
    raise SystemExit(main())
