"""Live smoke test of the Claude side with canned Linkup results (no Linkup key needed).

Checks that the real API accepts our schemas/params and that quotes verify.
Run: uv run python scripts/smoke_claude.py [low|medium|high]
"""
import asyncio, json, sys, pathlib
sys.path.insert(0, str(pathlib.Path(__file__).parent.parent / "tests"))
from fakes import FakeLinkup, result  # noqa: E402
from linkup_agent import RunRequest, run_agent  # noqa: E402

SOURCES = [
    result("https://en.wikipedia.org/wiki/Anthropic", "Anthropic - Wikipedia",
           "Anthropic PBC is an American artificial intelligence company founded in 2021. "
           "It is headquartered in San Francisco, California. Dario Amodei is the company's CEO, "
           "and Daniela Amodei serves as president."),
    result("https://www.anthropic.com/company", "Company \\ Anthropic",
           "Anthropic is an AI safety and research company based in San Francisco. "
           "Our CEO, Dario Amodei, co-founded the company with Daniela Amodei and others in 2021."),
]
SCHEMA = {"type": "object", "properties": {
    "ceo": {"type": "string"}, "founded_year": {"type": "integer"},
    "headquarters_city": {"type": "string"}, "employee_count": {"type": "integer"}}}

async def main(effort):
    linkup = FakeLinkup(lambda q: SOURCES)
    run = await run_agent(RunRequest("Anthropic company profile", effort=effort, output_schema=SCHEMA), linkup=linkup)
    pathlib.Path("runs").mkdir(exist_ok=True)
    pathlib.Path(f"runs/smoke_{effort}.json").write_text(json.dumps(run, indent=2))
    print(json.dumps({k: run[k] for k in ("status", "stopReason", "costDollars", "durationMs", "usage")}, indent=1))
    print(json.dumps(run["output"], indent=1)[:2500])
    print("metrics:", json.dumps(run["trace"]["metrics"]))
    print("steps:", [(s["step"], s.get("model"), s.get("durationMs"), s.get("error")) for s in run["trace"]["steps"] if s["kind"] in ("llm",)])

asyncio.run(main(sys.argv[1] if len(sys.argv) > 1 else "medium"))
