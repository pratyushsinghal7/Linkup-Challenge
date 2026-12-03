"""Pick a ~150-question practice set from the 491 hard questions, for fast iteration.

Keeps the questions that tell agents apart (Exa and our Version 1 scored differently), plus a
sample of questions both got right (to catch regressions) and both got wrong (room to improve),
spread across categories. Task ids are unchanged, so Exa's saved answers and grades are reused.

uv run python bench/make_practice_set.py
"""

from __future__ import annotations

import csv
import json
import pathlib
import random
from collections import defaultdict

ROOT = pathlib.Path(__file__).resolve().parent.parent
G = ROOT / "results_v3" / "grades"
SIZE = {"differ": 100, "both_right": 35, "both_wrong": 15}


def main() -> None:
    rows = {r["id"]: r for r in csv.DictReader(open(ROOT / "bench" / "tasks_v3.csv"))}
    groups: dict[str, dict[str, list[str]]] = defaultdict(lambda: defaultdict(list))
    for tid, r in rows.items():
        e, o = G / "exa_medium" / f"{tid}.json", G / "linkup_medium_sonnet-opus" / f"{tid}.json"
        if not (e.exists() and o.exists()):
            continue
        a, b = json.loads(e.read_text())["score"], json.loads(o.read_text())["score"]
        g = "both_right" if a == b == 1 else "both_wrong" if a == b == 0 else "differ"
        groups[g][r["category"]].append(tid)

    rng = random.Random(42)
    picked: list[str] = []
    for g, n in SIZE.items():
        by_cat = groups[g]
        total = sum(len(v) for v in by_cat.values())
        # proportional per category, at least 1 where available, round-robin to fill
        quota = {c: max(1, round(n * len(v) / total)) for c, v in by_cat.items()}
        chosen = []
        for c, v in by_cat.items():
            rng.shuffle(v)
            chosen += v[: quota[c]]
        rng.shuffle(chosen)
        picked += chosen[:n]

    picked = sorted(set(picked), key=int)
    out = ROOT / "bench" / "tasks_practice.csv"
    fields = list(next(iter(rows.values())).keys())
    with out.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows(rows[t] for t in picked)
    cats = defaultdict(int)
    for t in picked:
        cats[rows[t]["category"]] += 1
    print(f"{len(picked)} questions -> {out}")
    print({g: sum(len(v) for v in groups[g].values()) for g in SIZE}, dict(cats))


if __name__ == "__main__":
    main()
