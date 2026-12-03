"""Compare one of our runs against Exa (saved answers) and Version 1 on a task list.

uv run python bench/compare.py linkup_medium_sonnet-opus-hybrid [--tasks bench/tasks_practice.csv]
"""

from __future__ import annotations

import argparse
import csv
import json
import pathlib
import statistics as st

ROOT = pathlib.Path(__file__).resolve().parent.parent
RES = ROOT / "results_v3"


def load(system: str, tid: str):
    g, r = RES / "grades" / system / f"{tid}.json", RES / "raw" / system / f"{tid}.json"
    if not (g.exists() and r.exists()):
        return None
    return json.loads(g.read_text()), json.loads(r.read_text())


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("system")
    ap.add_argument("--tasks", default=str(ROOT / "bench" / "tasks_practice.csv"))
    args = ap.parse_args()
    ids = [r["id"] for r in csv.DictReader(open(args.tasks))]
    systems = ["exa_medium", "linkup_medium_sonnet-opus", args.system]
    ids = [i for i in ids if all(load(s, i) for s in systems)]
    print(f"{len(ids)} questions\n")
    print(f"{'system':40} {'correct':>8} {'fully':>6} {'made-up':>8} {'$/q':>7} {'median':>7}")
    for s in systems:
        rows = [load(s, i) for i in ids]
        sc = [g["score"] for g, _ in rows]
        print(f"{s:40} {st.mean(sc):8.0%} {sum(x == 1 for x in sc):6} {sum(bool(g.get('made_up')) for g, _ in rows):8} "
              f"{st.mean(r.get('costDollars') or 0 for _, r in rows):7.3f} {st.median(r['wallSeconds'] for _, r in rows):6.0f}s")
    better = sum(load(args.system, i)[0]["score"] > load("exa_medium", i)[0]["score"] for i in ids)
    worse = sum(load(args.system, i)[0]["score"] < load("exa_medium", i)[0]["score"] for i in ids)
    print(f"\n{args.system} vs Exa: better {better}, worse {worse}, tie {len(ids) - better - worse}")


if __name__ == "__main__":
    main()
