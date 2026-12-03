from linkup_agent.ledger import Ledger, quote_match
from linkup_agent.schema import (
    concrete_leaf_paths, field_descriptions, get_path, leaf_paths, to_strict, validate,
)
from linkup_agent.trace import llm_cost

SCHEMA = {
    "type": "object",
    "properties": {
        "ceo": {"type": "string", "description": "current CEO"},
        "employees": {"type": "integer", "minimum": 0},
        "rounds": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {"name": {"type": "string"}, "amount_usd": {"type": "number"}},
                "required": ["name"],
            },
        },
        "tags": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["ceo"],
}


def test_quote_match_exact_and_normalized():
    content = "Ramp’s **CEO** is Eric Glyman.\nThe company   was founded in 2019."
    assert quote_match("Ramp's CEO is Eric Glyman.", content) == "exact"
    assert quote_match("The company was founded in 2019", content) == "exact"


def test_quote_match_fuzzy_and_reject():
    content = "In March 2026, Ramp raised a $500 million Series E led by Founders Fund."
    assert quote_match("Ramp raised a $500 million Series E, led by Founders Fund", content) == "fuzzy"
    assert quote_match("Ramp raised $2 billion from Sequoia in a Series F", content) is None
    assert quote_match("Ramp", content) is None  # too short to prove anything


def test_ledger_rejects_unverified_and_dedupes():
    led = Ledger()
    s, new = led.add_source("https://ramp.com/about", "About", "Eric Glyman is the CEO of Ramp.", None, "snippet", "q1")
    assert new and s.id == "S1"
    _, new2 = led.add_source("https://ramp.com/about/", "About", "Eric Glyman is the CEO of Ramp.", None, "snippet", "q2")
    assert not new2 and led.sources["S1"].queries == ["q1", "q2"]
    assert led.add_evidence("ceo", "Eric Glyman", "S1", "Eric Glyman is the CEO of Ramp") is not None
    assert led.add_evidence("ceo", "Eric Glyman", "S1", "Eric Glyman is the CEO of Ramp") is led.evidence[0]
    assert led.add_evidence("ceo", "Karim Atiyeh", "S1", "Karim Atiyeh is the CEO of Ramp") is None
    assert led.add_evidence("ceo", "x", "S9", "whatever quote here") is None
    assert [r["reason"] for r in led.rejected] == ["quote not found in source", "unknown source id"]
    assert led.missing_slots(["ceo", "hq"]) == ["hq"]


def test_schema_paths_and_strict():
    assert leaf_paths(SCHEMA) == ["ceo", "employees", "rounds[].name", "rounds[].amount_usd", "tags[]"]
    assert "current CEO" in field_descriptions(SCHEMA)["ceo"]
    strict = to_strict(SCHEMA)
    assert strict["additionalProperties"] is False
    assert strict["required"] == ["ceo", "employees", "rounds", "tags"]
    assert strict["properties"]["employees"] == {"anyOf": [{"type": "integer"}, {"type": "null"}]}
    rounds = strict["properties"]["rounds"]["anyOf"][0]
    assert rounds["items"]["additionalProperties"] is False
    assert SCHEMA["properties"]["employees"]["minimum"] == 0  # original untouched


def test_validate_and_paths():
    data = {"ceo": "Eric Glyman", "employees": None, "rounds": [{"name": "E", "amount_usd": 5e8}], "tags": ["fintech"]}
    assert validate(data, SCHEMA) == []
    assert validate({"ceo": 3}, SCHEMA)
    assert validate({"employees": -1}, SCHEMA)  # constraint kept client-side
    assert get_path(data, "rounds[0].amount_usd") == 5e8
    assert get_path(data, "rounds[3].name") is None
    assert concrete_leaf_paths(data) == ["ceo", "rounds[0].name", "rounds[0].amount_usd", "tags"]


def test_llm_cost():
    assert round(llm_cost("claude-opus-5-5", 1_000_000, 0), 2) == 4.00
    assert round(llm_cost("claude-haiku-5-5", 10_000, 1_000), 6) == round((10_000 * 0.10 + 1_000 * 0.50) / 1e6, 6)
