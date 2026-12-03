"""Grade benchmark runs.

1. answer key: Claude Opus 5.5 with Anthropic's own web search (independent of both
   Linkup's and Exa's indexes) researches each task once -> results/reference/<id>.json
2. grading: a blind judge (no system names) compares each answer to the key,
   field by field -> results/grades/<system>_<effort>/<id>.json
3. report: results/summary.md

uv run python bench/judge.py            # all three phases, resumable
"""

from __future__ import annotations

import argparse
import asyncio
import datetime as dt
import json
import pathlib
import re
import statistics
import sys
from collections import defaultdict

import anthropic

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "src"))
from linkup_agent.env import load_dotenv  # noqa: E402
from linkup_agent.trace import llm_cost  # noqa: E402

ROOT = pathlib.Path(__file__).resolve().parent.parent
RES = ROOT / "results"  # overridden by --results
RAW, REF, GRADES = RES / "raw", RES / "reference", RES / "grades"
MODEL = "claude-opus-5-5"
TODAY = dt.date.today().isoformat()
JUDGE_COST = {"reference": 0.0, "grading": 0.0}

REF_SYSTEM = f"""\
You are building the answer key for a web research benchmark. Today's date is {TODAY}.
Use web search to find the correct, current answer to the question. Prefer primary
sources (official company pages, filings, government registries, reputable press).
For "current" / "most recent" questions answer as of today, and note any recent
change (e.g. an executive who just left, a newer release) in `notes`.
If public sources cannot answer the question, set "answerable" to false.

Finish with ONLY one JSON object in a ```json block:
{{"answerable": true|false,
  "fields": {{"<field>": "<value or null>"}},
  "acceptable_variants": {{"<field>": ["other correct ways to state it"]}},
  "notes": "ambiguities, recent changes, what counts as close-enough",
  "sources": ["urls"]}}
"""

GRADE_SYSTEM = f"""\
You grade an AI research agent's answer against an answer key. Today's date is {TODAY}.
Judge facts only, not style or length. For each expected field give a verdict:
- correct: matches the key (formatting, units, rounding and name variants are fine)
- partial: incomplete, imprecise, or was true recently but is now outdated
- wrong: contradicts the key
- missing: not answered (null, empty, or explicitly unknown)
Use both the structured fields and the text answer; a fact stated only in the text counts.
If the key's notes say the answer is ambiguous, accept any answer consistent with the notes.
If the key says the question is NOT answerable: a field is "correct" when the agent says it
cannot find or verify it, and "wrong" when it asserts a specific value.
Set "made_up" to true if the answer states any specific fact that is false or unsupported.
"""

GRADE_SCHEMA = {
    "type": "object",
    "properties": {
        "fields": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "field": {"type": "string"},
                    "verdict": {"type": "string", "enum": ["correct", "partial", "wrong", "missing"]},
                    "reason": {"type": "string"},
                },
                "required": ["field", "verdict", "reason"],
                "additionalProperties": False,
            },
        },
        "made_up": {"type": "boolean"},
    },
    "required": ["fields", "made_up"],
    "additionalProperties": False,
}

SCORE = {"correct": 1.0, "partial": 0.5, "wrong": 0.0, "missing": 0.0}


def _usage_cost(resp) -> float:
    u = resp.usage
    return llm_cost(MODEL, u.input_tokens or 0, u.output_tokens or 0,
                    getattr(u, "cache_creation_input_tokens", 0) or 0,
                    getattr(u, "cache_read_input_tokens", 0) or 0)


async def build_reference(client, task: dict) -> None:
    path = REF / f"{task['task_id']}.json"
    if path.exists():
        return
    if task.get("gold_json"):  # v3 tasks carry an answer verified in the official source
        gold = json.loads(task["gold_json"])
        ans = task.get("answerability", "answerable")
        path.write_text(json.dumps({
            "answerable": ans != "unanswerable", "fields": gold,
            "acceptable_variants": task.get("acceptable_variants", ""),
            "notes": (f"Gold taken directly from the official source ({task.get('source_urls', '')}). "
                      f"Task type: {ans}. For lists, at least 80% of the gold items with none invented counts "
                      "as correct; extra correct items are fine. Amounts within rounding are fine."),
            "sources": task.get("source_urls", "").split(), "task_id": task["task_id"], "task": task["task"],
            "output_fields": task["output_fields"], "judgeCost": 0}, indent=2, ensure_ascii=False))
        return
    user = f"Question: {task['task']}\nExpected fields: {task['output_fields']}"
    if task.get("input_data_json"):
        user += f"\nAnswer for each of these input rows: {task['input_data_json']}"
    if task.get("schema_json"):
        user += f"\nExpected output shape (JSON Schema): {task['schema_json']}"
    if task.get("source_hint"):
        user += f"\nHint from the task writer (verify it): {task['source_hint']}"
    if task.get("expected_behavior"):
        user += (f"\nNote from the task writer (verify it, do not trust it): intended answerability="
                 f"{task.get('answerability')}; {task['expected_behavior']}")
    messages = [{"role": "user", "content": user}]
    tools = [{"type": "web_search_20260209", "name": "web_search", "max_uses": 8}]
    cost, resp = 0.0, None
    for _ in range(5):  # resume on pause_turn
        resp = await client.beta.messages.create(
            model=MODEL, max_tokens=16000, system=REF_SYSTEM, messages=messages, tools=tools,
            output_config={"effort": "high"},
            betas=["server-side-fallback-2026-07-01"], fallbacks="default",
        )
        cost += _usage_cost(resp)
        searches = getattr(getattr(resp.usage, "server_tool_use", None), "web_search_requests", 0) or 0
        cost += searches * 0.01
        if resp.stop_reason != "pause_turn":
            break
        messages = [{"role": "user", "content": user}, {"role": "assistant", "content": resp.content}]
    text = "\n".join(b.text for b in resp.content if b.type == "text")
    m = re.findall(r"```json\s*(\{.*?\})\s*```", text, re.S) or re.findall(r"(\{.*\})", text, re.S)
    try:
        ref = json.loads(m[-1])
    except (IndexError, json.JSONDecodeError):
        ref = {"answerable": None, "fields": {}, "notes": "PARSE FAILURE: " + text[-1500:], "sources": []}
    ref.update({"task_id": task["task_id"], "task": task["task"], "output_fields": task["output_fields"],
                "judgeCost": round(cost, 4)})
    JUDGE_COST["reference"] += cost
    path.write_text(json.dumps(ref, indent=2, ensure_ascii=False))
    print(f"reference #{task['task_id']:>2} answerable={ref.get('answerable')} ${cost:.3f}", flush=True)


def _norm(x) -> str:
    return re.sub(r"[^a-z0-9]", "", str(x).lower())


def exact_grade(run: dict, ref: dict) -> dict | None:
    """Free check with code: if every gold value is short and appears verbatim (ignoring case and
    punctuation) in the structured answer, mark all fields correct. Anything else goes to the AI grader."""
    if not run.get("gold_json") or run.get("answerability", "answerable") != "answerable" or run.get("schema_json"):
        return None
    gold = json.loads(run["gold_json"])
    if not gold or any(len(str(v)) > 40 or len(_norm(v)) < 2 for v in gold.values()):
        return None
    ans = _norm(json.dumps(run.get("structured"), ensure_ascii=False))
    if all(_norm(v) in ans for v in gold.values()):
        return {"fields": [{"field": k, "verdict": "correct", "reason": "exact match (code check)"} for k in gold],
                "made_up": False, "graded_by": "code"}
    return None


async def grade(client, run: dict, ref: dict, out: pathlib.Path) -> None:
    if out.exists():
        return
    fast = exact_grade(run, ref) if run.get("status") == "completed" else None
    if fast:
        g = fast
    elif run.get("status") != "completed":
        fields = [f.strip() for f in run["output_fields"].split(",")]
        g = {"fields": [{"field": f, "verdict": "missing", "reason": "run failed"} for f in fields],
             "made_up": False}
    else:
        answer = {"structured": run.get("structured"), "text": (run.get("text") or "")[:6000]}
        key = {k: ref.get(k) for k in ("answerable", "fields", "acceptable_variants", "notes")}
        rows = f"\nInput rows: {run['input_data_json']}" if run.get("input_data_json") else ""
        user = (f"Question: {run['task']}\nExpected fields: {run['output_fields']}{rows}\n\n"
                f"Answer key:\n{json.dumps(key, ensure_ascii=False, indent=1)}\n\n"
                f"Agent answer:\n{json.dumps(answer, ensure_ascii=False, indent=1)}")
        resp = await client.beta.messages.create(
            model=MODEL, max_tokens=8000, system=GRADE_SYSTEM,
            messages=[{"role": "user", "content": user}],
            output_config={"effort": "medium", "format": {"type": "json_schema", "schema": GRADE_SCHEMA}},
            betas=["server-side-fallback-2026-07-01"], fallbacks="default",
        )
        JUDGE_COST["grading"] += _usage_cost(resp)
        g = json.loads(next(b.text for b in resp.content if b.type == "text"))
    g["score"] = statistics.mean(SCORE[f["verdict"]] for f in g["fields"]) if g["fields"] else 0.0
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(g, indent=2, ensure_ascii=False))


# ------------------------------------------------------------------- report
def report() -> str:
    refs = {p.stem: json.loads(p.read_text()) for p in REF.glob("*.json")}
    ov_path = RES / "overrides.json"  # human-review corrections, with reasons
    overrides = json.loads(ov_path.read_text()) if ov_path.exists() else {}
    rows, cats = [], defaultdict(dict)
    for d in sorted(GRADES.iterdir()):
        runs, grades = [], []
        for gp in sorted(d.glob("*.json"), key=lambda p: int(p.stem)):
            g = json.loads(gp.read_text())
            g.update(overrides.get(f"{d.name}/{gp.stem}", {}))
            grades.append(g)
            runs.append(json.loads((RAW / d.name / gp.name).read_text()))
        if not runs:
            continue
        scores = [g["score"] for g in grades]
        costs = [r.get("costDollars") or 0 for r in runs]
        times = [r["wallSeconds"] for r in runs]
        filled = cited = 0
        for r in runs:
            s = r.get("structured") or {}
            if not isinstance(s, dict):
                continue
            gfields = {g["field"].removeprefix("structured.") for g in r.get("grounding") or [] if g.get("citations")}
            for k, v in s.items():
                if v not in (None, "", []):
                    filled += 1
                    cited += k in gfields
        unans = [g for r, g in zip(runs, grades) if refs.get(r["task_id"], {}).get("answerable") is False]
        rows.append({
            "name": d.name,
            "score": statistics.mean(scores),
            "fully": sum(1 for x in scores if x == 1.0),
            "n": len(runs),
            "made_up": sum(1 for g in grades if g.get("made_up")),
            "unans_ok": sum(1 for g in unans if g["score"] == 1.0),
            "unans_n": len(unans),
            "cost": statistics.mean(costs),
            "t_med": statistics.median(times),
            "t_max": max(times),
            "cited": cited / filled if filled else 0,
            "failed": sum(1 for r in runs if r.get("status") != "completed"),
        })
        by_cat = defaultdict(list)
        for r, g in zip(runs, grades):
            by_cat[r.get("persona") or r["category"]].append(g["score"])
            if r.get("recency") == "recent_event":
                by_cat["* recent events (last ~75 days)"].append(g["score"])
            if r.get("recency") == "changes_often":
                by_cat["* latest / current facts"].append(g["score"])
            if r.get("language") and r.get("language") != "en":
                by_cat["* non-English"].append(g["score"])
            if r.get("answerability") in ("unanswerable", "false_premise", "partial"):
                by_cat["* honesty tasks"].append(g["score"])
        for c, v in by_cat.items():
            cats[c][d.name] = statistics.mean(v)

    lines = ["| System | Accuracy | Fully correct | Made-up facts | Unanswerable handled | Avg cost | Median time | Slowest | Fields with a source | Failed runs |",
             "|---|---|---|---|---|---|---|---|---|---|"]
    for r in rows:
        lines.append(
            f"| {r['name']} | {r['score']:.0%} | {r['fully']}/{r['n']} | {r['made_up']} | "
            f"{r['unans_ok']}/{r['unans_n']} | ${r['cost']:.3f} | {r['t_med']:.0f}s | {r['t_max']:.0f}s | "
            f"{r['cited']:.0%} | {r['failed']} |")
    names = [r["name"] for r in rows]
    lines += ["", "| Category | " + " | ".join(names) + " |", "|---|" + "---|" * len(names)]
    for c in sorted(cats):
        lines.append(f"| {c} | " + " | ".join(f"{cats[c].get(n, float('nan')):.0%}" for n in names) + " |")
    return "\n".join(lines)


async def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--report-only", action="store_true")
    ap.add_argument("--results", default="results")
    args = ap.parse_args()
    global RES, RAW, REF, GRADES
    RES = ROOT / args.results
    RAW, REF, GRADES = RES / "raw", RES / "reference", RES / "grades"
    load_dotenv(str(ROOT / ".env"))
    if not args.report_only:
        client = anthropic.AsyncAnthropic()
        REF.mkdir(parents=True, exist_ok=True)
        tasks = {}
        for d in RAW.iterdir():
            for p in d.glob("*.json"):
                r = json.loads(p.read_text())
                tasks[r["task_id"]] = r
        sem = asyncio.Semaphore(6)

        async def ref_one(t):
            async with sem:
                await build_reference(client, t)
        await asyncio.gather(*(ref_one(t) for t in tasks.values()))

        refs = {p.stem: json.loads(p.read_text()) for p in REF.glob("*.json")}

        async def grade_one(run_path):
            run = json.loads(run_path.read_text())
            async with sem:
                await grade(client, run, refs[run["task_id"]], GRADES / run_path.parent.name / run_path.name)
        await asyncio.gather(*(grade_one(p) for d in RAW.iterdir() for p in d.glob("*.json")))
        print(f"judge cost: reference ${JUDGE_COST['reference']:.2f}, grading ${JUDGE_COST['grading']:.2f}")
    table = report()
    (RES / "summary.md").write_text(table + "\n")
    print(table)


if __name__ == "__main__":
    asyncio.run(main())
