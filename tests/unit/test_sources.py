"""Bangumi client and source behaviour, IMDb source over the DuckDB sample, and statistics."""

from __future__ import annotations

import httpx
import pandas as pd
import pytest

from app.analysis.stats import quantile_from_counts, share_at_least, stats_from_items, value_counts_from_items
from app.contracts.common import CohortSpec, SeasonRef
from app.core.errors import PlanValidationError, SourceUnavailable
from app.sources.bangumi.client import BangumiClient
from app.sources.bangumi.source import BangumiSource
from tests.conftest import bangumi_fixture, bangumi_transport


async def test_bangumi_retries_without_expired_token(settings):
    settings.bangumi_token = "expired-token"
    seen = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request.headers.get("authorization"))
        if request.headers.get("authorization"):
            return httpx.Response(401, json={"title": "Unauthorized"})
        return httpx.Response(200, json={"data": [], "total": 0})

    async with BangumiClient(settings, transport=httpx.MockTransport(handler)) as client:
        page = await client.fetch_month(year=2025, month=4, page_limit=1, per_page=25)
    assert page.items == [] and seen == ["Bearer expired-token", None]


async def test_bangumi_upstream_error_is_typed_and_hides_body(settings):
    source = BangumiSource(settings, client_factory=lambda: BangumiClient(settings, transport=bangumi_transport({}, fail_with=500)))
    with pytest.raises(SourceUnavailable) as info:
        await source.cohort_stats(CohortSpec(season=SeasonRef(year=2025, season="spring")))
    assert "500" in info.value.message and "error" not in info.value.message.lower().replace("returned", "")


async def test_bangumi_truncation_and_coverage_are_reported(settings):
    settings.bangumi_page_limit = 1
    settings.bangumi_per_page = 25
    source = BangumiSource(settings, client_factory=lambda: BangumiClient(settings, transport=bangumi_transport(bangumi_fixture())))
    result = await source.load_cohort(CohortSpec(season=SeasonRef(year=2025, season="spring"), min_votes=0))
    assert result.provenance.truncated is True  # April lists 73 titles, one page fetches 25
    assert result.provenance.coverage == pytest.approx((13 + 25 + 12) / (13 + 73 + 12), abs=1e-4)
    assert any("only the top" in w for w in result.warnings)


async def test_bangumi_cache_avoids_refetching(registry, bangumi_calls):
    source = registry.get("bangumi")
    spec = CohortSpec(season=SeasonRef(year=2025, season="summer"))
    first = await source.load_cohort(spec)
    calls = len(bangumi_calls)
    second = await source.load_cohort(spec)
    assert len(bangumi_calls) == calls and second.provenance.cached and not first.provenance.cached


def test_bangumi_validation():
    from app.core.config import Settings

    source = BangumiSource(Settings(_env_file=None))
    assert source.validate_cohort(CohortSpec(year_from=2020, year_to=2024))[0].code == "range_too_wide"
    assert source.validate_cohort(CohortSpec(genres=["Drama"], season=SeasonRef(year=2024, season="fall")))[0].code == "unsupported_dimension"
    assert source.validate_cohort(CohortSpec())[0].code == "missing"
    assert source.cohort_label(CohortSpec(year_from=2024, year_to=2024)) == "2024"


async def test_bangumi_trend_orders_seasons(registry):
    source = registry.get("bangumi")
    trend = await source.trend(CohortSpec(year_from=2025, year_to=2025, min_votes=0), by="season")
    assert list(trend.frame["period"]) == ["2025-spring", "2025-summer"]  # fixture covers Mar-Aug only


async def test_imdb_stats_match_title_level_rows(registry):
    imdb = registry.get("imdb")
    spec = CohortSpec(year_from=1990, year_to=2009, title_types=["movie"], min_votes=1000)
    stats = (await imdb.cohort_stats(spec)).stats
    items = await imdb.cohort_items(spec, order_by="votes", limit=2000)
    assert not items.provenance.truncated
    direct = stats_from_items(items.frame)
    assert stats.n_titles == direct.n_titles == len(items.frame)
    assert stats.mean_score == pytest.approx(direct.mean_score)
    assert stats.weighted_mean_score == pytest.approx(direct.weighted_mean_score)
    assert (await imdb.cohort_stats(spec)).provenance.backend == "duckdb-synthetic-sample"


async def test_imdb_genre_filter_and_validation(registry):
    imdb = registry.get("imdb")
    drama = (await imdb.cohort_stats(CohortSpec(year_from=1950, year_to=2025, genres=["Drama"], min_votes=0))).stats
    everything = (await imdb.cohort_stats(CohortSpec(year_from=1950, year_to=2025, min_votes=0))).stats
    assert 0 < drama.n_titles < everything.n_titles
    issues = imdb.validate_cohort(CohortSpec(year_from=2000, year_to=2010, min_votes=500, genres=["Drama", "Comedy"]))
    assert {i.code for i in issues} == {"unsupported_value", "too_many"}
    with pytest.raises(PlanValidationError):
        await imdb.cohort_stats(CohortSpec(season=SeasonRef(year=2020, season="fall")))


async def test_imdb_capabilities_say_synthetic(registry):
    caps = await registry.get("imdb").capabilities()
    assert caps.available and caps.data_as_of == "2026-01-01"
    assert "synthetic sample" in caps.notes[0]


def test_exact_quantiles_from_counts():
    frame = pd.DataFrame({"score": [5.0, 6.0, 7.0, 8.0, 9.0, 9.0], "votes": [1, 1, 1, 1, 1, 1]})
    counts = value_counts_from_items(frame)
    import numpy as np

    for q in (0.25, 0.5, 0.75):
        assert quantile_from_counts(counts, q) == pytest.approx(float(np.quantile(frame["score"], q)))
    assert share_at_least(counts, 8.0) == pytest.approx(50.0)
