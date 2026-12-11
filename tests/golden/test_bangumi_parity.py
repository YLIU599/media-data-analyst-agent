"""PROTECTED TEST: the v2 analysis reproduces the deployed v1.0 Bangumi numbers.

Expected values were generated once by running the tagged v1.0 code (v1.0-bangumi, 051c310)
on the recorded Bangumi fixture; see tests/fixtures/bangumi/v1_expected_season_gap.json.
Do not regenerate the expected file from v2 code, and do not loosen the tolerances.
"""

from __future__ import annotations

import json

import pytest

from app.analysis.executor import AnalysisExecutor
from app.analysis.gap import compute_gap_frame, largest_abs_gap, summarize_gap
from app.analysis.state import RunState
from app.contracts.common import AnalysisPlan, CohortSpec, SeasonRef
from tests.conftest import FIXTURES

EXPECTED = json.loads((FIXTURES / "bangumi" / "v1_expected_season_gap.json").read_text(encoding="utf-8"))


@pytest.mark.parametrize("case", EXPECTED["cases"], ids=lambda c: f"min_votes={c['min_rating_total']}")
async def test_v2_matches_v1_season_gap(case, registry, settings):
    settings.bangumi_page_limit = 4
    settings.bangumi_per_page = 25
    state = RunState(registry, settings)
    executor = AnalysisExecutor(state)
    labels = [case["season_a"], case["season_b"]]
    cohorts = [
        CohortSpec(season=SeasonRef(year=int(label.split("-")[0]), season=label.split("-")[1]), min_votes=case["min_rating_total"])
        for label in labels
    ]
    plan = AnalysisPlan(source="bangumi", operations=["cohort_compare", "score_popularity_gap"], cohorts=cohorts, top_n=case["top_n"])
    await executor.execute_plan(plan)

    evidence = {(e.op, e.metric, e.cohort_label, e.subject): e.value for e in state.evidence}
    frames = []
    for label in labels:
        items, _ = await executor._items(label, "votes", 10_000)
        frames.append(items.frame)
    import pandas as pd

    gap = compute_gap_frame(pd.concat(frames, ignore_index=True))
    assert len(gap) == case["combined_n_titles"]

    for expected in case["cohorts"]:
        label = expected["season_label"]
        assert evidence[("cohort_compare", "n_titles", label, None)] == expected["n_titles"]
        assert evidence[("cohort_compare", "mean_score", label, None)] == pytest.approx(expected["avg_score"], abs=1e-4)
        assert evidence[("cohort_compare", "mean_votes", label, None)] == pytest.approx(expected["avg_rating_total"], abs=1e-2)
        assert evidence[("score_popularity_gap", "avg_gap", label, None)] == pytest.approx(expected["avg_gap"], abs=1e-4)
        assert evidence[("score_popularity_gap", "median_gap", label, None)] == pytest.approx(expected["median_gap"], abs=1e-4)

        summary = summarize_gap(gap, label, case["top_n"])
        assert [int(x) for x in summary.top_positive["item_id"]] == expected["top_positive_gap_ids"]
        assert [int(x) for x in summary.top_negative["item_id"]] == expected["top_negative_gap_ids"]
        assert summary.top_positive["gap"].round(6).tolist() == pytest.approx(expected["top_positive_gaps"], abs=1e-6)

    assert int(largest_abs_gap(gap)["item_id"]) == case["largest_gap_title_id"]
    a, b = case["cohorts"]
    higher = a["season_label"] if a["avg_score"] > b["avg_score"] else b["season_label"]
    assert higher == case["higher_scoring_season"]
