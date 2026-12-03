"""Effort presets.

Effort is a versioned budget recipe enforced in code, not a vague instruction to
the model. Every run prints the preset name in its trace so results can be tied
to the exact recipe that produced them.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass

OPUS = "claude-opus-5-5"
SONNET = "claude-sonnet-5-5"
HAIKU = "claude-haiku-5-5"


@dataclass(frozen=True)
class Preset:
    name: str
    # Planning: off for low effort so simple lookups go straight to search.
    plan: bool
    max_plan_queries: int
    allow_deep_search: bool
    first_depth: str  # Linkup depth for the first search on the raw query
    results_per_search: int
    max_sources_per_extract: int  # cap on new sources read per round
    snippet_chars: int  # per-source cap for search snippets fed to the extractor
    page_chars: int  # per-source cap for fetched pages
    # Gap-filling rounds: reflect -> search/fetch -> extract -> verify.
    gap_rounds: int
    max_gap_queries: int
    max_fetches_per_round: int
    # Critique-and-revise rounds on the final answer (kept only if it improves).
    critic_rounds: int
    # Models: a cheap worker for planning/reading, a strong model for writing.
    worker_model: str
    synth_model: str
    synth_effort: str
    critic_model: str
    # Hard spend cap per run (per row when enriching input.data).
    max_cost: float
    row_concurrency: int

    def to_dict(self) -> dict:
        return asdict(self)


LOW = Preset(
    name="low@v1",
    plan=False,
    max_plan_queries=0,
    allow_deep_search=False,
    first_depth="standard",
    results_per_search=10,
    max_sources_per_extract=10,
    snippet_chars=2500,
    page_chars=12000,
    gap_rounds=0,
    max_gap_queries=0,
    max_fetches_per_round=0,
    critic_rounds=0,
    worker_model=HAIKU,
    synth_model=OPUS,
    synth_effort="low",
    critic_model=HAIKU,
    max_cost=0.05,
    row_concurrency=8,
)

MEDIUM = Preset(
    name="medium@v3",
    plan=True,
    max_plan_queries=8,
    allow_deep_search=False,
    first_depth="standard",
    results_per_search=10,
    max_sources_per_extract=60,
    snippet_chars=3000,
    page_chars=15000,
    gap_rounds=2,
    max_gap_queries=4,
    max_fetches_per_round=2,
    critic_rounds=0,
    worker_model=HAIKU,
    synth_model=OPUS,
    synth_effort="medium",
    critic_model=HAIKU,
    max_cost=0.25,
    row_concurrency=6,
)

HIGH = Preset(
    name="high@v1",
    plan=True,
    max_plan_queries=8,
    allow_deep_search=True,
    first_depth="standard",
    results_per_search=15,
    max_sources_per_extract=60,
    snippet_chars=3000,
    page_chars=20000,
    gap_rounds=3,
    max_gap_queries=4,
    max_fetches_per_round=4,
    critic_rounds=2,
    worker_model=HAIKU,
    synth_model=OPUS,
    synth_effort="high",
    critic_model=SONNET,
    max_cost=1.00,
    row_concurrency=4,
)

PRESETS = {"low": LOW, "medium": MEDIUM, "high": HIGH}


def get_preset(effort: str) -> Preset:
    try:
        return PRESETS[effort]
    except KeyError:
        raise ValueError(f"effort must be one of {sorted(PRESETS)}, got {effort!r}") from None
