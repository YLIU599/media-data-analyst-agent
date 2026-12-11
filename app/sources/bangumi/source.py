"""Bangumi (bgm.tv) as a live, item-backed data source.

A cohort is one anime season or a range of whole years. Titles come from the public
browse endpoint, ranked by Bangumi's own rank and capped at ``page_limit * per_page`` per
month, so coverage and truncation are reported with every dataset.
"""

from __future__ import annotations

import asyncio
import time
from datetime import date, datetime, timezone
from typing import Any

import pandas as pd

from app.contracts.common import ALL_OPERATIONS, CohortSpec, PlanIssue, SeasonRef
from app.contracts.sources import MetricDef, Provenance, SourceCapabilities
from app.core.config import Settings
from app.sources.bangumi.client import BangumiClient, MonthPage
from app.sources.bangumi.seasons import season_to_date_bounds, season_to_month_windows, seasons_in_years
from app.sources.base import ITEM_COLUMNS, ItemsBackedSource, ItemsResult

YEAR_MIN = 1990
MAX_YEAR_SPAN = 2
LOW_SAMPLE = 10


def _safe_float(value: Any) -> float | None:
    try:
        return None if value is None else float(value)
    except (TypeError, ValueError):
        return None


def _safe_int(value: Any) -> int:
    try:
        return 0 if value is None else int(value)
    except (TypeError, ValueError):
        return 0


def _parse_date(value: Any) -> date | None:
    text = str(value or "").strip()
    if not text:
        return None
    try:
        return date.fromisoformat(text[:10])
    except ValueError:
        return None


def normalize_subject(raw: dict[str, Any], *, cohort_label: str, period: str) -> dict[str, Any] | None:
    """Map one Bangumi subject to canonical item columns, or None if it lacks a rating.

    Unlike v1.0, a subject with zero ratings is dropped instead of borrowing
    ``collection.total`` as its rating count: the two numbers measure different things.
    """
    rating = raw.get("rating") or {}
    score = _safe_float(rating.get("score"))
    votes = _safe_int(rating.get("total"))
    released = _parse_date(raw.get("date") or raw.get("air_date"))
    if score is None or votes <= 0 or released is None:
        return None
    subject_id = _safe_int(raw.get("id"))
    name = (raw.get("name") or "").strip()
    name_cn = (raw.get("name_cn") or "").strip()
    images = raw.get("images") or {}
    return {
        "item_id": str(subject_id),
        "title": name or name_cn,
        "title_alt": name_cn if name_cn and name_cn != name else None,
        "cohort_label": cohort_label,
        "period": period,
        "year": released.year,
        "release_date": released.isoformat(),
        "score": score,
        "votes": votes,
        "url": f"https://bgm.tv/subject/{subject_id}",
        "image_url": images.get("common") or images.get("large") or images.get("medium"),
    }


class BangumiSource(ItemsBackedSource):
    id = "bangumi"
    backend_name = "bangumi-api"

    def __init__(self, settings: Settings, client_factory=None) -> None:
        self.settings = settings
        self._client_factory = client_factory or (lambda: BangumiClient(settings))
        self._cache: dict[tuple[int, int, int, int], tuple[float, MonthPage]] = {}
        self._cache_lock = asyncio.Lock()

    # ------------------------------------------------------------------ capabilities
    async def capabilities(self) -> SourceCapabilities:
        per_season = self.settings.bangumi_page_limit * self.settings.bangumi_per_page * 3
        return SourceCapabilities(
            source="bangumi",
            display_name="Bangumi (bgm.tv)",
            description="Anime ratings from Bangumi, a Chinese anime and media community, fetched live from its public API.",
            backend=self.backend_name,
            available=True,
            data_as_of="live",
            cohort_dimensions=["season", "year_range"],
            year_min=YEAR_MIN,
            year_max=datetime.now(timezone.utc).year + 1,
            default_min_votes=30,
            operations=list(ALL_OPERATIONS),
            trend_by=["season", "year"],
            metrics=[
                MetricDef(
                    role="score",
                    source_field="rating.score",
                    label="Bangumi score",
                    description="Mean user rating on a 1-10 scale.",
                ),
                MetricDef(
                    role="votes",
                    source_field="rating.total",
                    label="Ratings",
                    description="Number of Bangumi users who rated the title.",
                ),
            ],
            max_cohorts=4,
            max_items_per_cohort=per_season,
            notes=[
                "Season windows are three months centred on the premiere month: winter = Dec-Feb, "
                "spring = Mar-May, summer = Jun-Aug, fall = Sep-Nov.",
                f"Each month is fetched in Bangumi rank order and capped at {per_season // 3} titles; "
                "coverage is reported per dataset.",
                "Bangumi scores and rating counts are not comparable with IMDb ratings and votes.",
            ],
            example_questions=[
                "Compare 2025 spring and 2025 summer anime on Bangumi.",
                "Which season was most popular on Bangumi in 2024?",
                "Which 2025 summer anime are rated much higher than their audience size suggests?",
                "What are the top rated anime of 2024 on Bangumi?",
            ],
        )

    # ------------------------------------------------------------------ validation
    def validate_cohort(self, cohort: CohortSpec) -> list[PlanIssue]:
        issues: list[PlanIssue] = []
        year_max = datetime.now(timezone.utc).year + 1
        if cohort.title_types or cohort.genres:
            issues.append(
                PlanIssue(field="title_types", code="unsupported_dimension", message="Bangumi cohorts are defined by season or year only.")
            )
        has_range = cohort.year_from is not None or cohort.year_to is not None
        if cohort.season is None and not has_range:
            issues.append(PlanIssue(field="season", code="missing", message="Give a season or a year range."))
        if cohort.season is not None and has_range:
            issues.append(PlanIssue(field="season", code="conflict", message="Use either a season or a year range, not both."))
        if cohort.season is not None and not (YEAR_MIN <= cohort.season.year <= year_max):
            issues.append(PlanIssue(field="season.year", code="out_of_range", message=f"Year must be in {YEAR_MIN}-{year_max}."))
        if has_range:
            year_from = cohort.year_from if cohort.year_from is not None else cohort.year_to
            year_to = cohort.year_to if cohort.year_to is not None else cohort.year_from
            if year_from > year_to:
                issues.append(PlanIssue(field="year_from", code="invalid_range", message="year_from must not exceed year_to."))
            elif year_to - year_from + 1 > MAX_YEAR_SPAN:
                issues.append(
                    PlanIssue(field="year_to", code="range_too_wide", message=f"Bangumi year ranges cover at most {MAX_YEAR_SPAN} years.")
                )
            if not (YEAR_MIN <= year_from and year_to <= year_max):
                issues.append(PlanIssue(field="year_from", code="out_of_range", message=f"Years must be in {YEAR_MIN}-{year_max}."))
        if cohort.min_votes is not None and cohort.min_votes < 0:
            issues.append(PlanIssue(field="min_votes", code="out_of_range", message="min_votes must be >= 0."))
        return issues

    def cohort_label(self, cohort: CohortSpec) -> str:
        if cohort.season is not None:
            return cohort.season.label
        year_from = cohort.year_from if cohort.year_from is not None else cohort.year_to
        year_to = cohort.year_to if cohort.year_to is not None else cohort.year_from
        return str(year_from) if year_from == year_to else f"{year_from}-{year_to}"

    def _seasons(self, cohort: CohortSpec) -> list[SeasonRef]:
        if cohort.season is not None:
            return [cohort.season]
        year_from = cohort.year_from if cohort.year_from is not None else cohort.year_to
        year_to = cohort.year_to if cohort.year_to is not None else cohort.year_from
        return seasons_in_years(int(year_from), int(year_to))

    # ------------------------------------------------------------------ retrieval
    async def _month(self, client: BangumiClient, year: int, month: int, semaphore: asyncio.Semaphore) -> tuple[MonthPage, bool]:
        key = (year, month, self.settings.bangumi_page_limit, self.settings.bangumi_per_page)
        now = time.monotonic()
        cached = self._cache.get(key)
        if cached and now - cached[0] < self.settings.bangumi_cache_ttl_seconds:
            return cached[1], True
        async with semaphore:
            page = await client.fetch_month(
                year=year,
                month=month,
                page_limit=self.settings.bangumi_page_limit,
                per_page=self.settings.bangumi_per_page,
            )
        async with self._cache_lock:
            self._cache[key] = (time.monotonic(), page)
        return page, False

    async def load_cohort(self, cohort: CohortSpec) -> ItemsResult:
        label = cohort.label or self.cohort_label(cohort)
        min_votes = self.settings_default_min_votes if cohort.min_votes is None else cohort.min_votes
        seasons = self._seasons(cohort)
        started = time.perf_counter()

        windows = sorted({window for season in seasons for window in season_to_month_windows(season)})
        semaphore = asyncio.Semaphore(self.settings.bangumi_max_concurrency)
        async with self._client_factory() as client:
            results = await asyncio.gather(*(self._month(client, y, m, semaphore) for y, m in windows))
        pages = {(page.year, page.month): page for page, _ in results}
        all_cached = all(was_cached for _, was_cached in results)

        rows_by_id: dict[str, dict[str, Any]] = {}
        for season in seasons:
            start, end = season_to_date_bounds(season)
            for window in season_to_month_windows(season):
                for raw in pages[window].items:
                    row = normalize_subject(raw, cohort_label=label, period=season.label)
                    if row is None or row["votes"] < min_votes:
                        continue
                    released = date.fromisoformat(row["release_date"])
                    if not (start <= released < end):
                        continue
                    existing = rows_by_id.get(row["item_id"])
                    if existing is None or row["votes"] > existing["votes"]:
                        rows_by_id[row["item_id"]] = row

        frame = pd.DataFrame(list(rows_by_id.values()), columns=ITEM_COLUMNS)
        fetched = sum(len(page.items) for page in pages.values())
        listed = sum(page.total or len(page.items) for page in pages.values())
        truncated = any(page.truncated for page in pages.values())

        warnings: list[str] = []
        if truncated:
            warnings.append(
                f"Bangumi listed {listed} titles in these months but only the top {fetched} by Bangumi rank were "
                f"fetched (page limit {self.settings.bangumi_page_limit} x {self.settings.bangumi_per_page} per month)."
            )
        if len(frame) < LOW_SAMPLE:
            warnings.append(f"Only {len(frame)} titles matched {label} with at least {min_votes} ratings.")

        provenance = Provenance(
            source="bangumi",
            backend=self.backend_name,
            retrieved_at=datetime.now(timezone.utc),
            duration_ms=int((time.perf_counter() - started) * 1000),
            row_count=int(len(frame)),
            truncated=truncated,
            cached=all_cached,
            api_calls=[call for window in windows for call in pages[window].api_calls],
            coverage=round(fetched / listed, 4) if listed else None,
        )
        return ItemsResult(frame=frame, provenance=provenance, warnings=warnings)

    @property
    def settings_default_min_votes(self) -> int:
        return 30
