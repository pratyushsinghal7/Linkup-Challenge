"""Citation accuracy: does the page an agent cites actually contain the value it reported?

For each answered field that has a cited URL, open the first cited page (Linkup /fetch, stepping up to
JavaScript / pro mode when needed) and check the value:
  - code check first (names, numbers, dates, IDs appear on the page)
  - otherwise a small Haiku check on the passages around the value's words
Outcomes per field: supported / not supported / page could not be opened / no citation given.

uv run python bench/citations.py --results results_v2 --systems exa_medium,linkup_medium_v4a
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import os
import pathlib
import re
import sys
from collections import Counter

import anthropic
import httpx

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "bench"))
from linkup_agent.env import load_dotenv  # noqa: E402
from linkup_agent.schema import get_path  # noqa: E402
from probe_linkup import n, value_found  # noqa: E402

PAGES = ROOT / ".cache" / "citation_pages"
HAIKU = "claude-haiku-5-5"
SCHEMA = {"type": "object", "properties": {"supported": {"type": "boolean"}}, "required": ["supported"],
          "additionalProperties": False}


def leaves(data, prefix=""):
    if isinstance(data, dict):
        for k, v in data.items():
            yield from leaves(v, f"{prefix}.{k}" if prefix else k)
    elif isinstance(data, list):
        if data and all(not isinstance(x, (dict, list)) for x in data):
            yield prefix, "; ".join(map(str, data))
        else:
            for i, v in enumerate(data):
                yield from leaves(v, f"{prefix}[{i}]")
    elif data not in (None, ""):
        yield prefix, str(data)


def citation_for(grounding: list, path: str) -> str | None:
    def norm(f):
        return re.sub(r"^(structured|data|output)\.", "", f or "")
    best = None
    for g in grounding or []:
        f = norm(g.get("field"))
        if g.get("citations") and (f == path or path.startswith(f + ".") or path.startswith(f + "[") or
                                   f.endswith("." + path)):
            if best is None or len(f) > len(best[0]):
                best = (f, g["citations"][0].get("url"))
    return best[1] if best else None


async def open_page(http, url: str, sem) -> str | None:
    PAGES.mkdir(parents=True, exist_ok=True)
    path = PAGES / (hashlib.md5(url.encode()).hexdigest() + ".txt")
    if path.exists():
        t = path.read_text()
        return t or None
    text = None
    async with sem:
        for mode, js in (("standard", False), ("standard", True), ("pro", False)):
            try:
                r = await http.post("/fetch", json={"url": url, "mode": mode, "renderJs": js})
                md = (r.json().get("markdown") or "") if r.status_code == 200 else ""
            except (httpx.HTTPError, ValueError):
                md = ""
            if len(md) >= 800:
                text = md
                break
    path.write_text(text or "")
    return text


async def supported(client, value: str, page: str, question: str, field: str) -> bool:
    if value_found(value, n(page)):
        return True
    words = [w for w in re.findall(r"[A-Za-zÀ-ÿ0-9]{4,}", value)][:8]
    low = page.lower()
    hits = [m.start() for w in words for m in re.finditer(re.escape(w.lower()), low)][:8]
    if not hits:
        return False
    windows = "\n...\n".join(page[max(0, h - 400): h + 400] for h in sorted(set(h // 600 * 600 for h in hits))[:6])
    resp = await client.messages.create(
        model=HAIKU, max_tokens=300,
        system="Decide whether the page passages support the stated value for the field. Formatting, units and "
               "rounding differences are fine. Answer supported=false if the passages don't state it.",
        messages=[{"role": "user", "content": f"Question: {question}\nField: {field}\nStated value: {value[:500]}"
                                              f"\n\nPage passages:\n{windows[:6000]}"}],
        output_config={"effort": "low", "format": {"type": "json_schema", "schema": SCHEMA}})
    return json.loads(next(b.text for b in resp.content if b.type == "text"))["supported"]


async def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--results", default="results_v2")
    ap.add_argument("--systems", required=True)
    args = ap.parse_args()
    load_dotenv(str(ROOT / ".env"))
    client = anthropic.AsyncAnthropic(max_retries=4)
    http = httpx.AsyncClient(base_url="https://api.linkup.so/v1", timeout=60,
                             headers={"Authorization": f"Bearer {os.environ['LINKUP_API_KEY']}"})
    sem, lsem = asyncio.Semaphore(8), asyncio.Semaphore(8)
    systems = args.systems.split(",")
    raw = ROOT / args.results / "raw"
    ids = set.intersection(*[{p.stem for p in (raw / s).glob("*.json")} for s in systems])
    out = {}
    for s in systems:
        async def one(tid):
            r = json.loads((raw / s / f"{tid}.json").read_text())
            if r.get("status") != "completed" or r.get("answerability") in ("unanswerable", "false_premise"):
                return []
            res = []
            for path, value in list(leaves(r.get("structured")))[:8]:
                url = citation_for(r.get("grounding"), path)
                if not url:
                    res.append("no citation")
                    continue
                page = await open_page(http, url, sem)
                if not page:
                    res.append("page could not be opened")
                    continue
                async with lsem:
                    try:
                        ok = await supported(client, value, page, r["task"], path)
                    except Exception:  # noqa: BLE001
                        ok = False
                res.append("supported" if ok else "not supported")
            return res
        results = await asyncio.gather(*(one(t) for t in sorted(ids)))
        c = Counter(x for rs in results for x in rs)
        out[s] = c
    await http.aclose()
    print(f"{len(ids)} questions\n")
    print("| System | Fields checked | Cited page supports the value | Does not support | Page could not be opened | No citation |")
    print("|---|---|---|---|---|---|")
    for s, c in out.items():
        tot = sum(c.values()) or 1
        opened = c["supported"] + c["not supported"]
        print(f"| {s} | {tot} | {c['supported']} ({c['supported'] / max(1, opened):.0%} of opened pages) | "
              f"{c['not supported']} | {c['page could not be opened']} | {c['no citation']} |")
    (ROOT / args.results / "citations.json").write_text(json.dumps({s: dict(c) for s, c in out.items()}, indent=1))


if __name__ == "__main__":
    asyncio.run(main())
