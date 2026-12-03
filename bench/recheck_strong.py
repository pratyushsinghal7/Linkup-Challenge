"""Recheck survivors whose basic baseline ran out of searches, using a stronger normal agent
(10 web searches, medium effort). Tasks it answers fully correctly are dropped.

uv run python bench/recheck_strong.py
"""
from __future__ import annotations

import asyncio
import csv
import hashlib
import json
import pathlib
import sys

import anthropic

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "src"))
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import build_db_tasks as B  # noqa: E402
import build_hard_tasks as H  # noqa: E402
from linkup_agent.env import load_dotenv  # noqa: E402

ROOT = pathlib.Path(__file__).resolve().parent.parent
STRONG = ROOT / "bench" / "db" / "strong"


async def strong_baseline(client, t: dict) -> dict:
    path = STRONG / (hashlib.md5(t["task"].encode()).hexdigest()[:16] + ".json")
    if path.exists():
        return json.loads(path.read_text())
    user = f"{t['task']}\n\nFields: {', '.join(t['output_fields'])}"
    if t.get("input_rows_json"):
        user += f"\nRows: {t['input_rows_json']}"
    tools = [{"type": "web_search_20260209", "name": "web_search", "max_uses": 10}]
    text = await H._research_loop(client, phase="baseline", model=H.SONNET, system=H.BASELINE_SYSTEM, user=user,
                                  tools=tools, effort="medium", max_tokens=16000)
    s, mode, why = await B.grade(client, t, {"answer_text": text[-3000:]})
    out = {"score": s, "failure_mode": mode, "why": why, "answer": text[-800:]}
    STRONG.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(out, ensure_ascii=False))
    return out


async def main():
    load_dotenv(str(ROOT / ".env"))
    client = anthropic.AsyncAnthropic(max_retries=4)
    rows = list(csv.DictReader(open(ROOT / "bench" / "tasks_v3.csv")))
    recs = {}
    for line in open(ROOT / "bench" / "db" / "checked.jsonl"):
        r = json.loads(line)
        recs[r["task"]] = r
    sem = asyncio.Semaphore(8)

    async def one(row):
        rec = recs.get(row["task"])
        if not rec or "limit" not in (rec.get("baseline_answer") or "").lower():
            return row, None
        async with sem:
            try:
                return row, await strong_baseline(client, rec)
            except Exception as exc:
                print("recheck failed:", repr(exc), flush=True)
                return row, None
    results = await asyncio.gather(*(one(r) for r in rows))
    kept, dropped = [], 0
    for row, s in results:
        row["strong_baseline_score"] = "" if s is None else s["score"]
        if s is not None and s["score"] >= 1.0:
            dropped += 1
            continue
        kept.append(row)
    for i, row in enumerate(kept, 1):
        row["id"] = str(i)
    with open(ROOT / "bench" / "tasks_v3.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(kept[0]))
        w.writeheader()
        w.writerows(kept)
    checked = sum(1 for _, s in results if s is not None)
    print(f"rechecked {checked}, dropped {dropped} the stronger agent solved; {len(kept)} tasks remain")
    print("spend:", {k: round(v, 2) for k, v in H.SPEND.items()})


asyncio.run(main())
