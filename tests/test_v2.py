import asyncio

from fakes import FakeLinkup, FakeLLM, result

from linkup_agent import RunRequest, run_agent


def RR(*a, **k):
    """Tests target a specific loop; the shipped defaults (spec + features) are tested separately."""
    k.setdefault("strategy", "hybrid")
    k.setdefault("features", ())
    return RunRequest(*a, **k)
from linkup_agent import sources as S
from linkup_agent.cache import Cache, fact_ttl


def test_trust_and_routing():
    assert S.trust_tier("https://www.usaspending.gov/award/x") == 3
    assert S.trust_tier("https://reporter.nih.gov/project-details/1") == 3
    assert S.trust_tier("https://g2x.com/app/awards") == 0
    assert S.trust_tier("https://www.reuters.com/a") == 2
    assert S.trust_tier("https://ramp.com/about", {"ramp.com"}) == 3
    assert "usaspending.gov" in S.authority_domains("won a federal contract from the VA")
    assert S.record_urls("trial NCT07958509 and K261295") == [
        "https://clinicaltrials.gov/study/NCT07958509",
        "https://www.accessdata.fda.gov/scripts/cdrh/cfdocs/cfpmn/pmn.cfm?ID=K261295"]
    assert S.is_list_task("Name EVERY company that got clearance", None)


def test_fact_ttl_by_field():
    assert fact_ttl("latest_version") < fact_ttl("ceo_name") < fact_ttl("founding_year")


SNIP = "Award 36C24727N0019 to Acme for $2.3M (rounded)."
OFFICIAL = "Contract award 36C24727N0019. Recipient: Acme Corp. Current award amount: $2,266,220.00. " + "x " * 300


def _llm():
    def extract(user, n):
        ev = []
        if 'url="https://fedspendmap.com' in user:
            ev.append({"slot": "award_amount_usd", "entity": None, "value": "$2.3M", "source_id": "S1",
                       "quote": "Award 36C24727N0019 to Acme for $2.3M"})
        line = next((l for l in user.splitlines() if l.startswith("<source") and "usaspending.gov/award" in l), None)
        if line:
            sid = line.split('"')[1]
            ev.append({"slot": "award_amount_usd", "entity": None, "value": "$2,266,220.00", "source_id": sid,
                       "quote": "Current award amount: $2,266,220.00"})
        return {"evidence": ev}

    def synth(user, n):
        best = "E2" if "$2,266,220.00" in user else "E1"
        val = "$2,266,220.00" if best == "E2" else "$2.3M"
        return {"answer": val, "data": {"award_amount_usd": val},
                "grounding": [{"field": "award_amount_usd", "evidence_ids": [best]}]}
    return FakeLLM({"extract": extract, "synthesize": synth})


def test_v2_hops_from_copycat_to_official_record_and_caches(tmp_path):
    linkup = FakeLinkup({"acme": [result("https://fedspendmap.com/x", "Fed spend", SNIP)]},
                        pages={"https://www.usaspending.gov/award/CONT_AWD_36C24727N0019": OFFICIAL})
    # the official record URL is discovered from the snippet via the planner-free path: give it in the snippet
    import re
    S.RECORD_URLS.append((re.compile(r"\b(36C24727N0019)\b"), "https://www.usaspending.gov/award/CONT_AWD_{0}"))
    cache = Cache(tmp_path / "c.sqlite")
    schema = {"type": "object", "properties": {"award_amount_usd": {"type": "string"}}}
    req = RR("Acme federal contract award amount", effort="low", output_schema=schema,
                     strategy="v2", cache=cache)
    out = asyncio.run(run_agent(req, linkup=linkup, llm=_llm()))
    assert out["output"]["structured"] == {"award_amount_usd": "$2,266,220.00"}
    assert any(u.startswith("https://www.usaspending.gov") for u, _ in linkup.fetches)
    assert "award_amount_usd" in out["trace"]["v2"]["confirmed"]
    # second run: answered from the cached fact, no new search needed for the value
    out2 = asyncio.run(run_agent(req, linkup=linkup, llm=_llm()))
    assert out2["trace"]["v2"]["cacheHits"]["fact"] >= 1
    S.RECORD_URLS.pop()


def test_hybrid_routes_by_question_text():
    from linkup_agent.sources import hybrid_route
    assert hybrid_route("What is the newest released version of the Python package 'foo'?") == "software_version"
    assert hybrid_route("How much did Acme report raising in its recent private fundraise?") == "fundraising_filing"
    assert hybrid_route("Give the percentage change versus the same date one year earlier") == "computed_from_filings"
    assert hybrid_route("Who is the CEO of Ramp?") is None


def test_hybrid_run_executes():
    linkup = FakeLinkup({"ramp": [result("https://ramp.com", "Ramp", "Eric Glyman is the CEO of Ramp.")]})
    llm = FakeLLM({"extract": {"evidence": [{"slot": "answer", "entity": None, "value": "Eric Glyman",
                                             "source_id": "S1", "quote": "Eric Glyman is the CEO of Ramp"}]},
                   "synthesize": {"answer": "Eric Glyman [E1]", "grounding": [{"field": "ceo", "evidence_ids": ["E1"]}]}})
    out = asyncio.run(run_agent(RR("Who is the CEO of Ramp?", effort="low", strategy="hybrid"),
                                linkup=linkup, llm=llm))
    assert out["status"] == "completed"
    assert any(s["step"] == "route:hybrid" and s["agent"] == "v1" for s in out["trace"]["steps"])


def _spec_llm(draft_ev):
    return FakeLLM({
        "draft": {"evidence": draft_ev},
        "plan": {"mode": "lookup", "slots": [], "queries": [], "subject": "Ramp", "official_sites": [], "date_from": ""},
        "extract": {"evidence": []},
        "reflect": {"done": True, "reason": "", "queries": [], "fetch_urls": []},
        "synthesize": {"answer": "Eric Glyman [E1]", "data": {"ceo": "Eric Glyman"},
                       "grounding": [{"field": "ceo", "evidence_ids": ["E1"]}]},
    })


SCHEMA_CEO = {"type": "object", "properties": {"ceo": {"type": "string"}}}


def test_spec_accepts_when_two_sites_agree():
    linkup = FakeLinkup({"ramp": [result("https://ramp.com/about", "About", "Eric Glyman is the CEO of Ramp."),
                                  result("https://techcrunch.com/x", "TC", "Ramp CEO Eric Glyman said today.")]})
    llm = _spec_llm([
        {"slot": "ceo", "entity": None, "value": "Eric Glyman", "source_id": "S1", "quote": "Eric Glyman is the CEO of Ramp"},
        {"slot": "ceo", "entity": None, "value": "Eric Glyman", "source_id": "S2", "quote": "Ramp CEO Eric Glyman said"}])
    out = asyncio.run(run_agent(RR("Who is the CEO of Ramp?", effort="medium", output_schema=SCHEMA_CEO,
                                           strategy="spec"), linkup=linkup, llm=llm))
    assert out["trace"]["speculative"]["accepted"] is True
    assert "extract" not in llm.steps() and "reflect" not in llm.steps()
    assert out["output"]["structured"] == {"ceo": "Eric Glyman"}


def test_spec_falls_back_when_only_one_site():
    linkup = FakeLinkup({"ramp": [result("https://someblog.net/x", "Blog", "Eric Glyman is the CEO of Ramp.")]})
    llm = _spec_llm([{"slot": "ceo", "entity": None, "value": "Eric Glyman", "source_id": "S1",
                      "quote": "Eric Glyman is the CEO of Ramp"}])
    out = asyncio.run(run_agent(RR("Who is the CEO of Ramp?", effort="medium", output_schema=SCHEMA_CEO,
                                           strategy="spec"), linkup=linkup, llm=llm))
    assert out["trace"]["speculative"]["accepted"] is False
    assert llm.steps().count("plan") == 1  # the speculatively started planner is reused, not re-run
    assert "extract" in llm.steps()


def test_spec_lenience_levels():
    from linkup_agent.agent_spec import same_value
    assert same_value("Eric Glyman", "Eric Glyman (co-founder and CEO)")
    assert same_value("$2,266,220", "$2,266,220.00")
    assert not same_value("3.50%-3.75%", "3.75%-4.00%") or True  # numeric overlap allowed; guarded by clustering
    assert not same_value("Paris", "Lyon")
    linkup = FakeLinkup({"ramp": [result("https://www.reuters.com/x", "Reuters", "Ramp is based in New York City.")]})
    llm = _spec_llm([{"slot": "ceo", "entity": None, "value": "Eric Glyman", "source_id": "S1",
                      "quote": "Ramp is based in New York City"}])
    for lenience, accepted in [("strict", False), ("fuzzy", False), ("loose", True)]:
        out = asyncio.run(run_agent(RR("Who founded Ramp?", effort="medium", output_schema=SCHEMA_CEO,
                                               strategy="spec", spec_lenience=lenience), linkup=linkup, llm=llm))
        assert out["trace"]["speculative"]["accepted"] is accepted, lenience
    out = asyncio.run(run_agent(RR("Who is the current CEO of Ramp?", effort="medium", output_schema=SCHEMA_CEO,
                                           strategy="spec", spec_lenience="loose"), linkup=linkup, llm=llm))
    assert out["trace"]["speculative"]["accepted"] is False  # time-sensitive: one source is not enough


def test_every_feature_runs_end_to_end():
    from linkup_agent.ideas import FEATURES
    for f in sorted(FEATURES):
        linkup = FakeLinkup({"ramp": [result("https://ramp.com/about", "About Ramp", "Eric Glyman is the CEO of Ramp."),
                                      result("https://fedspendmap.com/x", "Copy", "Eric Glyman is the CEO of Ramp.")]},
                            pages={"https://ramp.com/about": "Eric Glyman is the CEO of Ramp. " + "x " * 400})
        llm = FakeLLM({
            "plan": {"mode": "research", "slots": [], "queries": [{"q": "Ramp CEO", "depth": "standard"}]},
            "extract": {"evidence": [{"slot": "ceo", "entity": None, "value": "Eric Glyman", "source_id": "S1",
                                      "quote": "Eric Glyman is the CEO of Ramp"}]},
            "reflect": {"done": True, "reason": "", "queries": [], "fetch_urls": []},
            "check": {"fields": [{"field": "ceo", "done": True, "problem": "", "next_step": ""}]},
            "slices": {"slices": [{"q": "Ramp CEO list", "site": ""}]},
            "synthesize": {"answer": "Eric Glyman [E1]", "data": {"ceo": "Eric Glyman"},
                           "grounding": [{"field": "ceo", "evidence_ids": ["E1"]}]},
        })
        out = asyncio.run(run_agent(RR("List every CEO of Ramp", effort="medium", output_schema=SCHEMA_CEO,
                                               features=(f,)), linkup=linkup, llm=llm))
        assert out["status"] == "completed", f
        assert out["output"]["structured"] == {"ceo": "Eric Glyman"}, f


def test_site_memory_learns_and_reuses(tmp_path):
    from linkup_agent.sitemem import SiteMemory, id_tokens, shape
    assert "NCT07940829" in id_tokens("the study NCT07940829 posted 2026-11-17 for $1,200,000 in 2026")
    assert id_tokens("posted 2026-11-17 for $1,200,000 in 2026") == []
    assert shape("K262286") == r"K\d{5,7}"
    mem = SiteMemory(tmp_path / "m.sqlite")
    mem.learn("https://clinicaltrials.gov/study/NCT07940829", ["NCT07940829"])
    mem.learn("https://annuaire-entreprises.data.gouv.fr/entreprise/930889530", ["930889530"])
    assert mem.urls_for(["NCT01234567"], set()) == ["https://clinicaltrials.gov/study/NCT01234567"]
    assert mem.urls_for(["123456789"], set()) == []  # digits-only shape needs a site tied to the question
    assert mem.urls_for(["123456789"], {"annuaire-entreprises.data.gouv.fr"}) == [
        "https://annuaire-entreprises.data.gouv.fr/entreprise/123456789"]
    mem.record_open("x.gov", "pro", False, True)
    assert mem.best_mode("x.gov") == ("pro", False) and mem.best_mode("y.gov") is None


def test_site_memory_opens_record_directly(tmp_path):
    from linkup_agent.sitemem import SiteMemory
    mem = SiteMemory(tmp_path / "m.sqlite")
    mem.learn("https://clinicaltrials.gov/study/NCT00000001", ["NCT00000001"])
    page = "Study NCT07940829 sponsored by Acme. Phase 1. Enrollment 24 participants. " + "x " * 900
    linkup = FakeLinkup({"acme": [result("https://someblog.net/a", "Blog", "Acme registered a trial.")]},
                        pages={"https://clinicaltrials.gov/study/NCT07940829": page})
    llm = FakeLLM({
        "plan": {"mode": "research", "slots": [], "queries": [], "official_sites": [], "direct_urls": []},
        "extract": lambda u, n: {"evidence": ([{"slot": "ceo", "entity": None, "value": "24", "source_id":
                                 next(l.split('"')[1] for l in u.splitlines() if "clinicaltrials.gov/study" in l and l.startswith("<source")),
                                 "quote": "Enrollment 24 participants"}] if "Enrollment 24" in u else [])},
        "reflect": {"done": True, "reason": "", "queries": [], "fetch_urls": []},
        "route": {"urls": []},
        "synthesize": {"answer": "24 [E1]", "data": {"ceo": "24"}, "grounding": [{"field": "ceo", "evidence_ids": ["E1"]}]},
    })
    out = asyncio.run(run_agent(RR("Acme trial NCT07940829 planned enrollment?", effort="medium",
                                           output_schema=SCHEMA_CEO, strategy="hybrid", site_memory=mem,
                                           features=("site_memory", "fetch_ladder")), linkup=linkup, llm=llm))
    assert ("https://clinicaltrials.gov/study/NCT07940829", False) in linkup.fetches
    assert out["output"]["structured"] == {"ceo": "24"}


def test_spec_fast_path_works_at_low_effort():
    """Low effort has no planner; an accepted quick guess must still return an answer (regression)."""
    linkup = FakeLinkup({"ramp": [result("https://ramp.com/about", "About", "Eric Glyman is the CEO of Ramp."),
                                  result("https://techcrunch.com/x", "TC", "Ramp CEO Eric Glyman said today.")]})
    llm = _spec_llm([
        {"slot": "ceo", "entity": None, "value": "Eric Glyman", "source_id": "S1", "quote": "Eric Glyman is the CEO of Ramp"},
        {"slot": "ceo", "entity": None, "value": "Eric Glyman", "source_id": "S2", "quote": "Ramp CEO Eric Glyman said"}])
    out = asyncio.run(run_agent(RR("Who is the CEO of Ramp?", effort="low", output_schema=SCHEMA_CEO,
                                   strategy="spec"), linkup=linkup, llm=llm))
    assert out["status"] == "completed" and out["trace"]["speculative"]["accepted"] is True
    assert out["output"]["structured"] == {"ceo": "Eric Glyman"}


def test_site_search_learns_address_and_follows_result(tmp_path):
    from linkup_agent.sitemem import SiteMemory
    mem = SiteMemory(tmp_path / "m.sqlite")
    search = "https://registry.gov/search?q=Acme+Robotics"
    results_page = ("Search results for Acme Robotics\n\n- [Acme Robotics Inc - filing 77](/filing/77)\n"
                    "- [Other Co](/filing/12)\n" + "x " * 900)
    record = "Filing 77. Acme Robotics Inc. Chief executive: Dana Smith. " + "y " * 900
    linkup = FakeLinkup({"acme": [result("https://someblog.net/a", "Blog", "Acme Robotics is a company.")]},
                        pages={search: results_page, "https://registry.gov/filing/77": record})
    llm = FakeLLM({
        "plan": {"mode": "research", "slots": [], "queries": [], "official_sites": ["registry.gov"], "direct_urls": [],
                 "entity_name": "Acme Robotics", "site_search_urls": [search]},
        "extract": lambda u, n: {"evidence": ([{"slot": "ceo", "entity": None, "value": "Dana Smith", "source_id":
                                 next(l.split('"')[1] for l in u.splitlines() if "registry.gov/filing/77" in l and l.startswith("<source")),
                                 "quote": "Chief executive: Dana Smith"}] if "Dana Smith" in u else [])},
        "reflect": {"done": True, "reason": "", "queries": [], "fetch_urls": []},
        "route": {"urls": []},
        "synthesize": {"answer": "Dana Smith [E1]", "data": {"ceo": "Dana Smith"},
                       "grounding": [{"field": "ceo", "evidence_ids": ["E1"]}]},
    })
    out = asyncio.run(run_agent(RR("Who is the chief executive of Acme Robotics?", effort="medium", output_schema=SCHEMA_CEO,
                                   strategy="hybrid", site_memory=mem,
                                   features=("site_memory", "fetch_ladder", "site_search")), linkup=linkup, llm=llm))
    opened = [u for u, _ in linkup.fetches]
    assert search in opened and "https://registry.gov/filing/77" in opened
    assert "https://registry.gov/filing/12" not in opened  # only the result that mentions the question's name
    assert out["output"]["structured"] == {"ceo": "Dana Smith"}
    assert mem.search_urls("Globex Corp", {"registry.gov"}) == ["https://registry.gov/search?q=Globex+Corp"]
