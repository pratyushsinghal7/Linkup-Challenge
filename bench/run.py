"""Run the benchmark tasks on our Linkup agent and on Exa Agent at matched effort.

uv run python bench/run.py --systems linkup,exa --efforts low,medium
Raw results (with full traces) go to results/raw/<system>_<effort>/<task_id>.json.
Already-finished tasks are skipped, so the script can be re-run to resume.
"""

from __future__ import annotations

import argparse
import asyncio
import csv
import json
import os
import pathlib
import sys
import time

import httpx

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "src"))
from linkup_agent import RunRequest, run_agent  # noqa: E402
from linkup_agent.agent import DEFAULT_FEATURES  # noqa: E402
from linkup_agent.env import load_dotenv  # noqa: E402
from linkup_agent.codex_llm import RouterLLM  # noqa: E402
from linkup_agent.linkup import LinkupClient  # noqa: E402

ROOT = pathlib.Path(__file__).resolve().parent.parent

H, S, O, F = "claude-haiku-5-5", "claude-sonnet-5-5", "claude-opus-5-5", "claude-fable-5-2"
# reader/planner model -> writer model. "default" = presets as shipped (Haiku reads, Opus writes).
COMBOS = {
    "default": {},
    "haiku-sonnet": {"worker_model": H, "synth_model": S},
    "haiku-haiku": {"worker_model": H, "synth_model": H},
    "sonnet-sonnet": {"worker_model": S, "synth_model": S},
    "sonnet-opus": {"worker_model": S, "synth_model": O},
    "haiku-fable": {"worker_model": H, "synth_model": F},
    # GPT via the Codex CLI (ChatGPT login; only the GPT-5.6 family is available on this plan).
    "luna-sol": {"worker_model": "gpt-5.6-luna", "synth_model": "gpt-5.6-sol"},
    "haiku-sol": {"worker_model": H, "synth_model": "gpt-5.6-sol"},
    "luna-opus": {"worker_model": "gpt-5.6-luna", "synth_model": O},
    # v2 agent: official-source routing, trust ranking, cache, find-all loop
    "sonnet-opus-v2": {"worker_model": S, "synth_model": O, "strategy": "v2"},
    "sonnet-opus-hybrid": {"worker_model": S, "synth_model": O, "strategy": "hybrid"},
    **{f"hybrid-{f}": {"worker_model": S, "synth_model": O, "strategy": "hybrid", "features": (f,)}
       for f in ("indep", "verify_stop", "open_pages", "ranked_table", "prefilter", "list_slices", "parallel")},
    # v4a: site memory + smarter opener + skip useless results + fuzzy guess-then-check (Sonnet reads, Opus writes)
    "v4a": {"worker_model": S, "synth_model": O, "strategy": "spec", "spec_lenience": "fuzzy",
            "features": ("site_memory", "fetch_ladder", "prefilter")},
    # v4b: v4a + "spend like Exa": cheap reader, about twice the searches, one more round, list slices
    "v4b": {"worker_model": H, "synth_model": O, "strategy": "spec", "spec_lenience": "fuzzy",
            "features": ("site_memory", "fetch_ladder", "prefilter", "list_slices"),
            "preset_overrides": {"max_plan_queries": 8, "gap_rounds": 2, "max_gap_queries": 4,
                                 "max_sources_per_extract": 60, "max_cost": 0.25}},
    # v4c: v4b + the official site's own search page (planner proposes it, site memory keeps what works)
    "v4c": {"worker_model": H, "synth_model": O, "strategy": "spec", "spec_lenience": "fuzzy",
            "features": ("site_memory", "fetch_ladder", "prefilter", "list_slices", "site_search")},
    "hybrid-ladder": {"worker_model": S, "synth_model": O, "strategy": "hybrid", "features": ("fetch_ladder",)},
    "hybrid-ladder-open": {"worker_model": S, "synth_model": O, "strategy": "hybrid",
                           "features": ("fetch_ladder", "open_pages")},
    "sonnet-opus-spec": {"worker_model": S, "synth_model": O, "strategy": "spec"},
    "sonnet-opus-spec-fuzzy": {"worker_model": S, "synth_model": O, "strategy": "spec", "spec_lenience": "fuzzy"},
    "sonnet-opus-spec-loose": {"worker_model": S, "synth_model": O, "strategy": "spec", "spec_lenience": "loose"},
}
CACHE = None  # set from --cache
SITEMEM = None  # set from --sitemem
RAW = ROOT / "results" / "raw"


def load_tasks(path: pathlib.Path) -> list[dict]:
    with path.open() as f:
        return list(csv.DictReader(f))


def task_schema(task: dict) -> dict:
    """Same schema for both systems: the task's list schema, or one string field per output field."""
    if task.get("schema_json"):
        return json.loads(task["schema_json"])
    fields = [x.strip() for x in task["output_fields"].split(",") if x.strip()]
    return {
        "type": "object",
        "properties": {f: {"type": "string", "description": f.replace("_", " ")} for f in fields},
    }


def task_rows(task: dict) -> list[dict] | None:
    return json.loads(task["input_data_json"]) if task.get("input_data_json") else None


def exa_schema(task: dict) -> dict:
    """With input.data, Exa gets one schema for the whole output: a list of filled rows."""
    rows = task_rows(task)
    if not rows:
        return task_schema(task)
    item = task_schema(task)
    item = {**item, "properties": {**{k: {"type": "string"} for k in rows[0]}, **item["properties"]}}
    return {"type": "object", "properties": {"rows": {"type": "array", "items": item}}}


# ----------------------------------------------------------------- systems
EXA_KEYS: list[str] = []  # EXA_API_KEY, then EXA_API_KEY2... used in order as credits run out
EXA_KEY_IDX = [0]
LLM = None  # shared router (Claude API + Codex), created in main()


async def run_linkup(task: dict, effort: str, linkup: LinkupClient, combo: str = "default") -> dict:
    t0 = time.perf_counter()
    try:
        run = await run_agent(
            RunRequest(task["task"], effort=effort, output_schema=task_schema(task),
                       input_data=task_rows(task), cache=CACHE if COMBOS[combo].get("strategy") == "v2" else None,
                       site_memory=SITEMEM if "site_memory" in COMBOS[combo].get("features", DEFAULT_FEATURES) else None,
                       **COMBOS[combo]),
            linkup=linkup, llm=LLM,
        )
    except Exception as exc:  # record failures instead of crashing the batch
        return {"system": "linkup", "status": "failed", "error": repr(exc),
                "wallSeconds": time.perf_counter() - t0}
    return {
        "system": "linkup",
        "status": run["status"],
        "stopReason": run["stopReason"],
        "text": run["output"]["text"],
        "structured": run["output"]["structured"],
        "grounding": run["output"]["grounding"],
        "costDollars": run["costDollars"]["total"],
        "wallSeconds": time.perf_counter() - t0,
        "raw": run,
    }


async def run_exa(task: dict, effort: str, http: httpx.AsyncClient, timeout_s: int = 900) -> dict:
    t0 = time.perf_counter()
    body = {"query": task["task"], "effort": effort, "outputSchema": exa_schema(task)}
    if task_rows(task):
        body["input"] = {"data": task_rows(task)}
    try:
        for attempt in range(6):
            used = EXA_KEY_IDX[0]
            r = await http.post("/agent/runs", json=body, headers={"x-api-key": EXA_KEYS[used]})
            if r.status_code == 429:  # rate limited: back off and retry
                await asyncio.sleep(5 * (attempt + 1))
                continue
            if r.status_code in (402, 403) or (r.status_code == 400 and "credit" in r.text.lower()):
                if EXA_KEY_IDX[0] != used:  # another request already moved on to the next key: just retry
                    continue
                if EXA_KEY_IDX[0] + 1 < len(EXA_KEYS):  # out of credits: switch to the next key
                    EXA_KEY_IDX[0] += 1
                    print(f"exa: switching to key #{EXA_KEY_IDX[0] + 1} ({r.status_code}: {r.text[:120]})", flush=True)
                    continue
            break
        r.raise_for_status()
        run = r.json()
        key = EXA_KEYS[EXA_KEY_IDX[0]]
        while run["status"] in ("queued", "running"):
            if time.perf_counter() - t0 > timeout_s:
                return {"system": "exa", "status": "failed", "error": "client timeout",
                        "wallSeconds": time.perf_counter() - t0, "raw": run}
            await asyncio.sleep(3)
            g = await http.get(f"/agent/runs/{run['id']}", headers={"x-api-key": key})
            g.raise_for_status()
            run = g.json()
    except Exception as exc:
        return {"system": "exa", "status": "failed", "error": repr(exc),
                "wallSeconds": time.perf_counter() - t0}
    out = run.get("output") or {}
    return {
        "system": "exa",
        "status": run["status"],
        "stopReason": run.get("stopReason"),
        "text": out.get("text"),
        "structured": out.get("structured"),
        "grounding": out.get("grounding") or [],
        "costDollars": (run.get("costDollars") or {}).get("total"),
        "wallSeconds": time.perf_counter() - t0,
        "raw": run,
    }


# -------------------------------------------------------------------- main
async def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--systems", default="linkup,exa")
    ap.add_argument("--efforts", default="low,medium")
    ap.add_argument("--tasks", default=str(ROOT / "bench" / "tasks.csv"))
    ap.add_argument("--only", help="comma-separated task ids")
    ap.add_argument("--results", default="results", help="results folder (e.g. results_v2)")
    ap.add_argument("--limit", type=int, help="first N tasks only")
    ap.add_argument("--cache", default="off", help="v2 cache file path, or 'off'")
    ap.add_argument("--sitemem", default="off", help="site memory file path, or 'off'")
    ap.add_argument("--tag", default="", help="suffix for the results folder name")
    ap.add_argument("--concurrency", type=int, default=6)
    ap.add_argument("--combos", default="default", help=f"linkup model combos: {','.join(COMBOS)}")
    args = ap.parse_args()
    load_dotenv(str(ROOT / ".env"))
    global RAW, CACHE, SITEMEM
    if args.sitemem != "off":
        from linkup_agent.sitemem import SiteMemory
        SITEMEM = SiteMemory(args.sitemem)
    RAW = ROOT / args.results / "raw"
    if args.cache != "off":
        from linkup_agent.cache import Cache
        CACHE = Cache(args.cache)

    tasks = load_tasks(pathlib.Path(args.tasks))
    if args.only:
        keep = set(args.only.split(","))
        tasks = [t for t in tasks if t["id"] in keep]
    if args.limit:
        tasks = tasks[: args.limit]

    global LLM
    LLM = RouterLLM()
    EXA_KEYS.extend(os.environ[k] for k in sorted(os.environ) if k.startswith("EXA_API_KEY") and os.environ[k])
    linkup = LinkupClient()
    exa_http = httpx.AsyncClient(
        base_url="https://api.exa.ai", timeout=60,
        headers={"x-api-key": os.environ["EXA_API_KEY"], "Content-Type": "application/json"},
    )
    sems = {"linkup": asyncio.Semaphore(args.concurrency), "exa": asyncio.Semaphore(args.concurrency)}

    async def one(system: str, effort: str, task: dict, combo: str = "default") -> None:
        suffix = ("" if combo == "default" else f"_{combo}") + (f"_{args.tag}" if args.tag else "")
        out_dir = RAW / f"{system}_{effort}{suffix}"
        out_dir.mkdir(parents=True, exist_ok=True)
        path = out_dir / f"{task['id']}.json"
        if path.exists() and json.loads(path.read_text()).get("status") == "completed":
            return
        async with sems[system]:
            res = await (run_linkup(task, effort, linkup, combo) if system == "linkup"
                         else run_exa(task, effort, exa_http))
        res.update({"task_id": task["id"], "category": task["category"], "task": task["task"],
                    "output_fields": task["output_fields"], "effort": effort, "combo": combo,
                    **{k: task.get(k, "") for k in ("persona", "schema_json", "input_data_json", "freshness",
                                                     "answerability", "difficulty", "expected_behavior",
                                                     "recency", "source_hint", "language", "gold_json",
                                                     "acceptable_variants", "source_urls", "why_hard")}})
        path.write_text(json.dumps(res, indent=2, ensure_ascii=False))
        cost = res.get("costDollars")
        print(f"{system:6} {effort:6} {combo:13} #{task['id']:>2} {res['status']:9} "
              f"{res['wallSeconds']:6.1f}s ${cost if cost is not None else float('nan'):.4f}", flush=True)

    # Combos run one after another so they don't slow each other down (fair timing).
    for combo in args.combos.split(","):
        jobs = [one(s, e, t, combo) for e in args.efforts.split(",") for s in args.systems.split(",")
                for t in tasks if s == "linkup" or combo == "default"]
        await asyncio.gather(*jobs)
    await linkup.aclose()
    await exa_http.aclose()


if __name__ == "__main__":
    asyncio.run(main())
