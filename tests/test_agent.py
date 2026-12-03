import asyncio

from fakes import FakeLinkup, FakeLLM, result

from linkup_agent import RunRequest, run_agent


def RR(*a, **k):
    """Tests target a specific loop; the shipped defaults (spec + features) are tested separately."""
    k.setdefault("strategy", "hybrid")
    k.setdefault("features", ())
    return RunRequest(*a, **k)

CEO_SNIPPET = "Ramp is a finance automation platform. Eric Glyman is the co-founder and CEO of Ramp."
HQ_PAGE = "# About Ramp\n\nRamp is headquartered in New York City, with offices in San Francisco and Miami.\n" + "Ramp builds corporate cards and spend management software. " * 10


def run(req, linkup, llm):
    return asyncio.run(run_agent(req, linkup=linkup, llm=llm))


def test_low_effort_skips_planning_and_grounds_answer():
    linkup = FakeLinkup({"ceo": [
        result("https://ramp.com/about", "About Ramp", CEO_SNIPPET),
        result("https://en.wikipedia.org/wiki/Ramp", "Ramp - Wikipedia", "Ramp's CEO is Eric Glyman."),
    ]})
    llm = FakeLLM({
        "extract": {"evidence": [
            {"slot": "answer", "entity": None, "value": "Eric Glyman", "source_id": "S1",
             "quote": "Eric Glyman is the co-founder and CEO of Ramp"},
            {"slot": "answer", "entity": None, "value": "Eric Glyman", "source_id": "S2",
             "quote": "Ramp's CEO is Eric Glyman"},
            {"slot": "answer", "entity": None, "value": "Karim Atiyeh", "source_id": "S2",
             "quote": "Karim Atiyeh is the CEO"},  # hallucinated quote -> rejected
        ]},
        "synthesize": {"answer": "Eric Glyman [E1][E2].",
                       "grounding": [{"field": "ceo_name", "evidence_ids": ["E1", "E2", "E99"]}]},
    })
    out = run(RR("Who is the CEO of Ramp?", effort="low"), linkup, llm)

    assert llm.steps() == ["extract", "synthesize"]  # no planner at low effort
    assert len(linkup.searches) == 1
    assert out["status"] == "completed" and out["preset"] == "low@v1+hybrid"
    g = out["output"]["grounding"][0]
    assert g["confidence"] == "high"  # two independent domains
    assert [c["url"] for c in g["citations"]] == ["https://ramp.com/about", "https://en.wikipedia.org/wiki/Ramp"]
    assert out["trace"]["metrics"]["rejectedEvidence"] == 1
    assert out["usage"]["searches"] == 1 and out["usage"]["llmCalls"] == 2
    assert out["costDollars"]["total"] == round(0.005 + 2 * 0.001, 6)
    assert any(s["step"] == "plan:skipped" for s in out["trace"]["steps"])


SCHEMA = {"type": "object", "properties": {
    "ceo": {"type": "string"}, "headquarters": {"type": "string"}}}


def test_medium_plans_fills_gap_with_fetch_and_satisfies_schema():
    linkup = FakeLinkup(
        {"ramp": [result("https://ramp.com/about", "About Ramp", CEO_SNIPPET)]},
        pages={"https://ramp.com/about": CEO_SNIPPET + "\n" + HQ_PAGE},
    )

    def extract(user, n):
        if n == 0:
            return {"evidence": [{"slot": "ceo", "entity": None, "value": "Eric Glyman", "source_id": "S1",
                                  "quote": "Eric Glyman is the co-founder and CEO of Ramp."}]}
        return {"evidence": [{"slot": "headquarters", "entity": None, "value": "New York City",
                              "source_id": "S1", "quote": "Ramp is headquartered in New York City"}]}

    llm = FakeLLM({
        "plan": {"mode": "research", "slots": [], "queries": [
            {"q": "Ramp CEO", "depth": "deep"}, {"q": "Ramp headquarters city", "depth": "standard"}]},
        "extract": extract,
        "reflect": {"done": False, "reason": "hq missing", "queries": [],
                    "fetch_urls": ["https://ramp.com/about", "https://not-a-candidate.com"]},
        "synthesize": {"answer": "Eric Glyman [E1]; HQ New York City [E2].",
                       "data": {"ceo": "Eric Glyman", "headquarters": "New York City"},
                       "grounding": [{"field": "ceo", "evidence_ids": ["E1"]},
                                     {"field": "headquarters", "evidence_ids": ["E2"]}]},
    })
    out = run(RR("Ramp CEO and headquarters", effort="medium", output_schema=SCHEMA), linkup, llm)

    assert llm.steps() == ["plan", "extract", "reflect", "extract", "synthesize"]
    assert all(d == "standard" for _, d in linkup.searches)  # deep not allowed at medium
    assert linkup.fetches == [("https://ramp.com/about", False)]  # non-candidate URL filtered out
    assert out["stopReason"] == "schema_satisfied"
    assert out["output"]["structured"] == {"ceo": "Eric Glyman", "headquarters": "New York City"}
    assert {g["field"]: g["confidence"] for g in out["output"]["grounding"]} == {
        "ceo": "medium", "headquarters": "medium"}
    assert out["trace"]["metrics"]["ungroundedFields"] == []
    synth_schema = llm.calls[-1]["schema"]
    assert synth_schema["properties"]["data"]["additionalProperties"] is False


def test_gap_round_stops_when_no_new_evidence_and_flags_ungrounded():
    linkup = FakeLinkup({"ramp": [result("https://ramp.com/about", "About Ramp", CEO_SNIPPET)]})
    llm = FakeLLM({
        "plan": {"mode": "lookup", "slots": [], "queries": []},
        "extract": {"evidence": [{"slot": "ceo", "entity": None, "value": "Eric Glyman", "source_id": "S1",
                                  "quote": "Eric Glyman is the co-founder and CEO of Ramp."}]},
        "reflect": {"done": False, "reason": "try again", "queries": [{"q": "Ramp HQ address", "depth": "standard"}],
                    "fetch_urls": []},
        # The writer fills headquarters from memory and grounds nothing for it.
        "synthesize": {"answer": "x", "data": {"ceo": "Eric Glyman", "headquarters": "NYC"},
                       "grounding": [{"field": "ceo", "evidence_ids": ["E1"]}]},
    })
    out = run(RR("Ramp CEO and HQ", effort="medium", output_schema=SCHEMA), linkup, llm)
    notes = [s for s in out["trace"]["steps"] if s["step"] == "gap:stopped"]
    assert notes and "no verified evidence" in notes[0]["reason"]
    assert out["stopReason"] == "completed"
    assert out["trace"]["metrics"]["missingSlots"] == ["headquarters"]
    assert out["trace"]["metrics"]["ungroundedFields"] == ["headquarters"]
    hq = next(g for g in out["output"]["grounding"] if g["field"] == "headquarters")
    assert hq == {"field": "headquarters", "citations": [], "confidence": "low"}


def test_input_rows_are_researched_independently():
    def search(q):
        name = q.split()[0]
        return [result(f"https://{name.lower()}.com", name, f"{name} CEO is Person {name}.")]

    def extract(user, n):
        sid_line = next(line for line in user.splitlines() if line.startswith('<source id="S1"'))
        name = sid_line.split("https://")[1].split(".com")[0].capitalize()
        return {"evidence": [{"slot": "ceo", "entity": name, "value": f"Person {name}",
                              "source_id": "S1", "quote": f"{name} CEO is Person {name}."}]}

    def synth(user, n):
        name = "Ramp" if "Ramp" in user.split("Verified evidence")[1] else "Brex"
        return {"answer": f"Person {name} [E1]", "data": {"ceo": f"Person {name}"},
                "grounding": [{"field": "ceo", "evidence_ids": ["E1"]}]}

    linkup = FakeLinkup(search)
    llm = FakeLLM({"extract": extract, "synthesize": synth})
    schema = {"type": "object", "properties": {"ceo": {"type": "string"}}}
    out = run(RR("Find the CEO", effort="low", output_schema=schema,
                         input_data=[{"company": "Ramp"}, {"company": "Brex"}]), linkup, llm)
    assert out["output"]["structured"] == [{"ceo": "Person Ramp"}, {"ceo": "Person Brex"}]
    assert [g["field"] for g in out["output"]["grounding"]] == ["[0].ceo", "[1].ceo"]
    assert out["usage"]["searches"] == 2
    assert {s["row"] for s in out["trace"]["steps"]} == {"0", "1"}
    assert out["stopReason"] == "schema_satisfied"


def test_high_critic_revision_reverted_when_not_better():
    linkup = FakeLinkup(lambda q: [result(f"https://site{len(q)}.com", "t", CEO_SNIPPET)])
    llm = FakeLLM({
        "plan": {"mode": "research", "slots": [{"name": "ceo", "description": "CEO"}], "queries": []},
        "extract": lambda u, n: {"evidence": [{"slot": "ceo", "entity": None, "value": "Eric Glyman",
                                               "source_id": f"S{n + 1}",
                                               "quote": "Eric Glyman is the co-founder and CEO of Ramp."}]},
        "synthesize": lambda u, n: {"answer": f"draft {n}", "grounding": [{"field": "ceo", "evidence_ids": ["E1"]}]},
        "critique": lambda u, n: {"issues": [{"field": "ceo", "problem": "maybe stale",
                                              "fix_query": f"Ramp CEO 2026 check {n}"}]},
    })
    out = run(RR("Who runs Ramp?", effort="high"), linkup, llm)
    assert out["output"]["text"] == "draft 0"  # revision had as many issues -> reverted
    assert any(s["step"] == "critique:reverted" for s in out["trace"]["steps"])


def test_budget_cap_stops_gap_rounds():
    linkup = FakeLinkup({"ramp": [result("https://ramp.com", "Ramp", CEO_SNIPPET)]})
    llm = FakeLLM({
        "plan": {"mode": "research", "slots": [], "queries": []},
        "extract": {"evidence": [{"slot": "ceo", "entity": None, "value": "Eric Glyman", "source_id": "S1",
                                  "quote": "Eric Glyman is the co-founder and CEO of Ramp."}]},
        "synthesize": {"answer": "a", "data": {"ceo": "Eric Glyman", "headquarters": None},
                       "grounding": [{"field": "ceo", "evidence_ids": ["E1"]}]},
    }, cost_per_call=0.01)
    out = run(RR("Ramp", effort="medium", output_schema=SCHEMA, max_cost=0.01), linkup, llm)
    assert "reflect" not in llm.steps()
    assert out["stopReason"] == "budget_reached"
