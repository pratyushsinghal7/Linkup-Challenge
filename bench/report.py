"""Rebuild every results table in the README from the saved runs. No API keys, no cost.

uv run python bench/report.py            # prints all tables and writes results_summary.md

Reads results/ (30 sample tasks), results_v2/ (customer-style) and results_v3/ (hard questions):
raw/<system>/<id>.json are the runs with traces, grades/<system>/<id>.json the graded fields.
Scores are the raw grades (the two hand corrections in results/overrides.json are not applied).
"""

from __future__ import annotations

import csv
import json
import pathlib
import re
import statistics as st
import sys
from collections import Counter, defaultdict
from urllib.parse import urlparse

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
from linkup_agent.sources import hybrid_route  # noqa: E402

OUT: list[str] = []


def say(line: str = "") -> None:
    OUT.append(line)
    print(line)


def ids_of(res: str, system: str) -> set[str]:
    return {p.stem for p in (ROOT / res / "grades" / system).glob("*.json")}


def grade(res: str, system: str, i: str) -> dict:
    return json.loads((ROOT / res / "grades" / system / f"{i}.json").read_text())


def run(res: str, system: str, i: str) -> dict:
    return json.loads((ROOT / res / "raw" / system / f"{i}.json").read_text())


def common(res: str, systems: list[str]) -> list[str]:
    systems = [s for s in systems if (ROOT / res / "grades" / s).exists()]
    return sorted(set.intersection(*[ids_of(res, s) for s in systems]), key=int)


def table(res: str, systems: dict[str, str], ids: list[str], title: str) -> None:
    say(f"\n### {title} (n={len(ids)})\n")
    say("| System | Correct | Fully right | Made-up fact | Cost/q | Median time | Slowest 10% | Searches/q |")
    say("|---|---|---|---|---|---|---|---|")
    for label, s in systems.items():
        if not (ROOT / res / "grades" / s).exists():
            continue
        g = [grade(res, s, i) for i in ids]
        r = [run(res, s, i) for i in ids]
        sc = [x["score"] for x in g]
        t = sorted(x["wallSeconds"] for x in r)
        searches = [((x.get("raw") or {}).get("usage") or {}).get("searches", 0) for x in r]
        say(f"| {label} | {st.mean(sc):.1%} | {sum(x == 1 for x in sc)} | {sum(bool(x.get('made_up')) for x in g)} | "
            f"${st.mean(x.get('costDollars') or 0 for x in r):.3f} | {st.median(t):.0f}s | {t[int(.9 * len(t))]:.0f}s | "
            f"{st.mean(searches):.1f} |")


def head_to_head(res: str, a: str, b: str, ids: list[str]) -> str:
    w = sum(grade(res, a, i)["score"] > grade(res, b, i)["score"] for i in ids)
    l = sum(grade(res, a, i)["score"] < grade(res, b, i)["score"] for i in ids)
    return f"better on {w}, worse on {l}, tie on {len(ids) - w - l}"


# ----------------------------------------------------------------- customer-style
def customer() -> None:
    res = "results_v2"
    systems = {"Exa low": "exa_low", "Exa medium": "exa_medium", "Ours low": "linkup_low_final",
               "Ours medium (run 1)": "linkup_medium_v4b", "Ours medium (run 2)": "linkup_medium_v4b_rep2",
               "Ours high": "linkup_high_final", "Ours earlier default (Sonnet reads)": "linkup_medium_sonnet-opus-hybrid"}
    ids = common(res, list(systems.values()))
    say("\n## Customer-style questions")
    table(res, systems, ids, "All questions")
    say(f"\nOurs medium vs Exa medium: {head_to_head(res, 'linkup_medium_v4b', 'exa_medium', ids)}.")
    say("\n| Kind of question | n | " + " | ".join(systems) + " |")
    say("|---|---|" + "---|" * len(systems))
    kinds = defaultdict(list)
    for i in ids:
        kinds[run(res, "exa_medium", i).get("answerability") or "?"].append(i)
    for k, v in sorted(kinds.items(), key=lambda x: -len(x[1])):
        say(f"| {k} | {len(v)} | " + " | ".join(f"{st.mean(grade(res, s, i)['score'] for i in v):.0%}" for s in systems.values()) + " |")
    hon = kinds.get("unanswerable", []) + kinds.get("false_premise", [])
    say(f"\nHonesty questions fully right (of {len(hon)}): " + ", ".join(
        f"{label} {sum(grade(res, s, i)['score'] == 1 for i in hon)}" for label, s in systems.items()))
    cit = ROOT / res / "citations.json"
    if cit.exists():
        say("\nCitation check (bench/citations.py):")
        for s, c in json.loads(cit.read_text()).items():
            opened = c.get("supported", 0) + c.get("not supported", 0)
            say(f"- {s}: cited page supports the value in {c.get('supported', 0)}/{opened} opened pages "
                f"({c.get('supported', 0) / max(1, opened):.0%}); fields with no citation: {c.get('no citation', 0)}")


# ----------------------------------------------------------------- sample 30
def sample() -> None:
    res = "results"
    systems = {"Exa low": "exa_low", "Exa medium": "exa_medium", "Exa high": "exa_high",
               "Ours low": "linkup_low_final", "Ours medium": "linkup_medium_v4b", "Ours high": "linkup_high_final",
               "Earlier default, run 1": "linkup_medium_sonnet-opus-hybrid",
               "Earlier default, run 2": "linkup_medium_sonnet-opus-hybrid_rep2"}
    say("\n## The 30 sample tasks")
    table(res, systems, common(res, list(systems.values())), "All tasks")
    pairs = {"Haiku → Haiku": "haiku-haiku", "Haiku → Sonnet": "haiku-sonnet", "Haiku → Opus": "", "Haiku → Fable": "haiku-fable",
             "Sonnet → Sonnet": "sonnet-sonnet", "Sonnet → Opus": "sonnet-opus", "Haiku → GPT-5.6 Sol": "haiku-sol",
             "GPT-5.6 Luna → Sol": "luna-sol", "GPT-5.6 Luna → Opus": "luna-opus"}
    say("\n### Model pairs, first version\n")
    say("| Reader → writer | Low: correct | Medium: correct | Medium: cost/q |")
    say("|---|---|---|---|")
    for label, combo in pairs.items():
        row = []
        for eff in ("low", "medium"):
            s = f"linkup_{eff}" + (f"_{combo}" if combo else "")
            if not (ROOT / res / "grades" / s).exists():
                row.append("–")
                continue
            ids = sorted(ids_of(res, s), key=int)
            row.append(f"{st.mean(grade(res, s, i)['score'] for i in ids):.0%}")
            if eff == "medium":
                row.append(f"${st.mean(run(res, s, i).get('costDollars') or 0 for i in ids):.3f}")
        say(f"| {label} | " + " | ".join(row) + " |")


# ----------------------------------------------------------------- hard questions
def hard() -> None:
    res = "results_v3"
    say("\n## Hard official-database questions")
    full = {"Exa medium": "exa_medium", "Ours, earlier version": "linkup_medium_sonnet-opus-hybrid",
            "Ours, final version": "linkup_medium_v4b", "Ours, first benchmarked version": "linkup_medium_sonnet-opus"}
    ids = common(res, list(full.values()))
    table(res, full, ids, "Full set")
    say(f"\nFinal version vs Exa: {head_to_head(res, 'linkup_medium_v4b', 'exa_medium', ids)}.")
    cats = defaultdict(list)
    for i in ids:
        cats[run(res, "exa_medium", i)["category"]].append(i)
    say("\n| Question type | n | Exa | Ours earlier | Ours final | Points the final version loses |")
    say("|---|---|---|---|---|---|")
    for c, v in sorted(cats.items(), key=lambda x: -(sum(grade(res, 'exa_medium', i)['score'] - grade(res, 'linkup_medium_v4b', i)['score'] for i in x[1]))):
        e = [grade(res, "exa_medium", i)["score"] for i in v]
        a = [grade(res, "linkup_medium_sonnet-opus-hybrid", i)["score"] for i in v]
        b = [grade(res, "linkup_medium_v4b", i)["score"] for i in v]
        say(f"| {c} | {len(v)} | {st.mean(e):.0%} | {st.mean(a):.0%} | {st.mean(b):.0%} | {(sum(e) - sum(b)) / len(ids) * 100:+.1f} |")

    practice = [r["id"] for r in csv.DictReader(open(ROOT / "bench" / "tasks_practice.csv"))]
    effort = {"Exa low": "exa_low", "Exa medium": "exa_medium", "Ours low": "linkup_low_final",
              "Ours medium": "linkup_medium_v4b", "Ours high": "linkup_high_final"}
    pid = [i for i in common(res, list(effort.values())) if i in practice]
    table(res, effort, pid, "Practice set by effort level")

    exps = {"Exa medium": "exa_medium", "Earlier default, run 1": "linkup_medium_sonnet-opus-hybrid",
            "Earlier default, run 2 (identical)": "linkup_medium_sonnet-opus-hybrid_rep2",
            "3 official-source loop, 1st try": "linkup_medium_sonnet-opus-v2_cold",
            "3 official-source loop, 2nd try": "linkup_medium_sonnet-opus-v2_v2b_cold",
            "4 picker + early stop + cache": "linkup_medium_sonnet-opus-v2_v2c",
            "6 guess-then-check, strict": "linkup_medium_sonnet-opus-spec",
            "6 guess-then-check, fuzzy": "linkup_medium_sonnet-opus-spec-fuzzy",
            "6 guess-then-check, loose": "linkup_medium_sonnet-opus-spec-loose",
            "7 count copies once": "linkup_medium_hybrid-indep", "8 check before stopping": "linkup_medium_hybrid-verify_stop",
            "9 open pages more often": "linkup_medium_hybrid-open_pages", "10 ranked answer table": "linkup_medium_hybrid-ranked_table",
            "11 drop useless results": "linkup_medium_hybrid-prefilter", "12 list slices": "linkup_medium_hybrid-list_slices",
            "13 no waits + resend": "linkup_medium_hybrid-parallel", "15 smarter page opener": "linkup_medium_hybrid-ladder",
            "15 + open pages": "linkup_medium_hybrid-ladder-open", "16 site memory + cheap wins (A)": "linkup_medium_v4a",
            "14+16 final version (B)": "linkup_medium_v4b",
            "final version, re-run 4 Dec": "linkup_medium_v4b_dec4",
            "19 final + the site's own search (4 Dec)": "linkup_medium_v4c"}
    say("\n### Every experiment on the practice set\n")
    say("| Experiment | n | Correct | Cost/q | Median time |")
    say("|---|---|---|---|---|")
    for label, s in exps.items():
        if not (ROOT / res / "grades" / s).exists():
            continue
        v = [i for i in ids_of(res, s) if i in practice]
        if not v:
            v = sorted(ids_of(res, s))  # experiments 3-4 ran on the 149 lost + 60 other questions
        say(f"| {label} | {len(v)} | {st.mean(grade(res, s, i)['score'] for i in v):.1%} | "
            f"${st.mean(run(res, s, i).get('costDollars') or 0 for i in v):.3f} | "
            f"{st.median(run(res, s, i)['wallSeconds'] for i in v):.0f}s |")
    losses(res)


def losses(res: str) -> None:
    """Tag each question where Exa beat the first benchmarked version, from our own trace."""
    v1, exa = "linkup_medium_sonnet-opus", "exa_medium"
    official = ["ted.europa.eu", "usaspending.gov", "reporter.nih.gov", "pypi.org", "github.com", "clinicaltrials.gov",
                "fda.gov", "sec.gov", "annuaire-entreprises", "gleif", "data.gouv"]
    dom = lambda u: urlparse(u).netloc.lower().removeprefix("www.")  # noqa: E731
    nn = lambda x: re.sub(r"[^a-z0-9]", "", str(x).lower())  # noqa: E731
    ids = common(res, [v1, exa])
    lost = [i for i in ids if grade(res, v1, i)["score"] < grade(res, exa, i)["score"]]
    c = Counter()
    for i in lost:
        r, e = run(res, v1, i), run(res, exa, i)
        tr = r["raw"]["trace"]
        steps = tr["steps"]
        gold = [nn(v)[:20] for v in json.loads(r["gold_json"]).values() if len(nn(v)) >= 4]
        ev = nn(json.dumps(tr.get("evidence", [])))
        in_results = any(any(o in dom(s["url"]) for o in official) for s in tr.get("sources", []))
        in_evidence = any(any(o in dom(x["url"]) for o in official) for x in tr.get("evidence", []))
        c["Exa cited the official database"] += any(any(o in dom(ci["url"]) for o in official)
                                                    for g in e.get("grounding", []) for ci in g.get("citations", []))
        c["We never opened a page"] += not any(s["kind"] == "fetch" for s in steps)
        c["We stopped as soon as every field had some answer"] += any(s["step"] == "gap:skipped" for s in steps)
        c["We had the right value in evidence and wrote a different one"] += any(v in ev for v in gold)
        if not any(v in ev for v in gold):
            c["Official record in our results, answered from a copy"] += in_results and not in_evidence
            c["Official source never appeared in any Linkup result"] += not in_results
    say(f"\n### Why we lost: {len(lost)} questions where Exa beat the first benchmarked version\n")
    say("| Cause | Questions | Share |")
    say("|---|---|---|")
    for k, v in c.most_common():
        say(f"| {k} | {v} | {v / len(lost):.0%} |")
    # how much an identical re-run changes the picture (questions the router leaves on the same loop)
    h = "linkup_medium_sonnet-opus-hybrid"
    tasks = {r["id"]: r["task"] for r in csv.DictReader(open(ROOT / "bench" / "tasks_v3.csv"))}
    same = [i for i in common(res, [v1, h]) if hybrid_route(tasks[i]) is None]
    a, b = [i for i in same if i in lost], [i for i in same if i not in lost]
    say(f"\nIdentical re-run, no changes: questions lost to Exa went {st.mean(grade(res, v1, i)['score'] for i in a):.0%} → "
        f"{st.mean(grade(res, h, i)['score'] for i in a):.0%} (n={len(a)}); the others went "
        f"{st.mean(grade(res, v1, i)['score'] for i in b):.0%} → {st.mean(grade(res, h, i)['score'] for i in b):.0%} (n={len(b)}).")


def totals() -> None:
    ours, exa, n_ours, n_exa, searches, fetches = Counter(), 0.0, 0, 0, 0, 0
    for res in ("results", "results_v2", "results_v3", "results_warm"):
        for p in (ROOT / res / "raw").glob("*/*.json"):
            r = json.loads(p.read_text())
            if p.parent.name.startswith("exa"):
                exa += r.get("costDollars") or 0
                n_exa += r.get("status") == "completed"
            elif r.get("raw"):
                c, u = r["raw"]["costDollars"], r["raw"]["usage"]
                ours["Claude"] += c.get("llm", 0)
                ours["Linkup"] += c.get("search", 0) + c.get("fetch", 0)
                searches += u.get("searches", 0)
                fetches += u.get("fetches", 0)
                n_ours += 1
    say("\n## Totals across the saved runs\n")
    say(f"- Our agent: {n_ours:,} runs, ${sum(ours.values()):,.0f} at list price (Claude ${ours['Claude']:,.0f}, "
        f"Linkup ${ours['Linkup']:,.0f}; {searches:,} searches, {fetches:,} page opens)")
    say(f"- Exa Agent: {n_exa:,} runs, ${exa:,.0f}")


if __name__ == "__main__":
    say("# Results rebuilt from the saved runs")
    customer()
    sample()
    hard()
    totals()
    (ROOT / "results_summary.md").write_text("\n".join(OUT) + "\n")
