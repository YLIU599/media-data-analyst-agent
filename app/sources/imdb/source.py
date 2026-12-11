"""IMDb as a warehouse-backed source over the lakehouse gold tables.

Aggregates are pushed down to SQL (Databricks SQL warehouse, or DuckDB over a local
extract); only bounded title samples come back to Python. The backend actually used is
recorded in every dataset's provenance, so a fallback to the local extract is visible.
"""

from __future__ import annotations

import time
from datetime import datetime, timezone

import pandas as pd

from app.analysis.stats import stats_from_sums, trend_from_sums
from app.contracts.common import ALL_OPERATIONS, AnalysisPlan, CohortSpec, PlanIssue, TrendBy
from app.contracts.sources import MetricDef, Provenance, SourceCapabilities
from app.core.config import Settings
from app.core.errors import PlanValidationError, SourceUnavailable
from app.sources.base import (
    ITEM_COLUMNS,
    DataSource,
    ItemsResult,
    OrderBy,
    StatsResult,
    TrendResult,
    ValueCountsResult,
)
from app.sources.imdb import queries
from app.sources.imdb.backends.base import QueryResult, SqlBackend
from app.sources.imdb.queries import GENRES, TITLE_TYPES, VOTE_BANDS, CohortFilter, GoldTables, RenderedQuery

YEAR_MIN = 1870
DEFAULT_MIN_VOTES = 1000
MAX_YEAR_TREND_POINTS = 40
LOW_SAMPLE = 10
ATTRIBUTION = "Information courtesy of IMDb (https://www.imdb.com). Used with permission."


class ImdbSource(DataSource):
    id = "imdb"

    def __init__(self, settings: Settings, backend: SqlBackend, fallback: SqlBackend | None = None) -> None:
        self.settings = settings
        self.backend = backend
        self.fallback = fallback
        self._freshness: tuple[float, str | None, str] | None = None  # (fetched_at, snapshot, backend)

    # ------------------------------------------------------------------ execution
    async def _execute(self, render) -> tuple[QueryResult, RenderedQuery, SqlBackend, list[str]]:
        """Run on the primary backend; use the fallback only if configured, and say so."""
        warnings: list[str] = []
        query = render(GoldTables(self.backend.table_prefix))
        try:
            result = await self.backend.execute(query, timeout_s=self.settings.imdb_query_timeout_seconds)
            return result, query, self.backend, warnings
        except SourceUnavailable:
            if self.fallback is None:
                raise
            warnings.append(
                f"The {self.backend.name} backend was unavailable; this result was served from {self.fallback.name}."
            )
            query = render(GoldTables(self.fallback.table_prefix))
            result = await self.fallback.execute(query, timeout_s=self.settings.imdb_query_timeout_seconds)
            return result, query, self.fallback, warnings

    async def _snapshot(self) -> tuple[str | None, str]:
        now = time.monotonic()
        if self._freshness and now - self._freshness[0] < 600:
            return self._freshness[1], self._freshness[2]
        result, _, backend, _ = await self._execute(queries.data_freshness)
        value = result.rows[0][0] if result.rows else None
        snapshot = value.isoformat() if hasattr(value, "isoformat") else (str(value) if value else None)
        self._freshness = (now, snapshot, backend.name)
        return snapshot, backend.name

    async def _provenance(self, result: QueryResult, query: RenderedQuery, backend: SqlBackend) -> Provenance:
        snapshot = None
        try:
            snapshot, _ = await self._snapshot()
        except SourceUnavailable:
            pass
        return Provenance(
            source="imdb",
            backend=backend.name,
            retrieved_at=datetime.now(timezone.utc),
            duration_ms=result.duration_ms,
            row_count=len(result.rows),
            truncated=result.truncated,
            query_id=query.query_id,
            query_params=query.param_summary,
            tables=query.tables,
            snapshot_date=snapshot,
        )

    # ------------------------------------------------------------------ capabilities
    async def capabilities(self) -> SourceCapabilities:
        available, reason = await self.backend.ping()
        backend_name = self.backend.name
        if not available and self.fallback is not None:
            fallback_ok, fallback_reason = await self.fallback.ping()
            if fallback_ok:
                available, reason, backend_name = True, None, self.fallback.name
            else:
                reason = f"{reason}; fallback: {fallback_reason}"
        snapshot = None
        if available:
            try:
                snapshot, backend_name = await self._snapshot()
            except SourceUnavailable as exc:
                available, reason = False, exc.message
        notes = [
            "Built from the IMDb title.basics and title.ratings daily snapshots by the PySpark / Delta Lake "
            "pipeline in pipelines/imdb_lakehouse (bronze, silver, gold).",
            "Adult titles and titles without a start year are excluded from the gold tables.",
            "IMDb ratings (1-10 weighted average) and vote counts are not comparable with Bangumi scores.",
            f"min_votes must be one of {VOTE_BANDS} because aggregates are stored by vote band.",
        ]
        if backend_name.startswith("duckdb-synthetic"):
            notes.insert(0, "This deployment serves a small synthetic sample, not real IMDb data.")
        return SourceCapabilities(
            source="imdb",
            display_name="IMDb",
            description="Movie and TV ratings from the IMDb non-commercial datasets, curated in a Delta Lake lakehouse.",
            backend=backend_name,
            available=available,
            unavailable_reason=reason,
            data_as_of=snapshot,
            cohort_dimensions=["year_range", "title_type", "genre"],
            title_types=TITLE_TYPES,
            genres=GENRES,
            year_min=YEAR_MIN,
            year_max=datetime.now(timezone.utc).year + 1,
            min_votes_options=VOTE_BANDS,
            default_min_votes=DEFAULT_MIN_VOTES,
            operations=list(ALL_OPERATIONS),
            trend_by=["year", "decade"],
            metrics=[
                MetricDef(
                    role="score",
                    source_field="averageRating",
                    label="IMDb rating",
                    description="IMDb's weighted average user rating, 1-10.",
                ),
                MetricDef(
                    role="votes",
                    source_field="numVotes",
                    label="Votes",
                    description="Number of IMDb users who rated the title.",
                ),
            ],
            max_cohorts=4,
            max_items_per_cohort=self.settings.imdb_items_limit,
            attribution=ATTRIBUTION,
            notes=notes,
            example_questions=[
                "How have IMDb ratings of movies changed by decade since 1970?",
                "Compare Drama and Comedy movies released 2010-2019 on IMDb.",
                "What are the most voted IMDb TV series that started 2015-2024?",
                "Which highly voted 2000s movies are rated far above or below what their popularity suggests?",
            ],
        )

    # ------------------------------------------------------------------ validation
    def validate_cohort(self, cohort: CohortSpec) -> list[PlanIssue]:
        issues: list[PlanIssue] = []
        year_max = datetime.now(timezone.utc).year + 1
        if cohort.season is not None:
            issues.append(PlanIssue(field="season", code="unsupported_dimension", message="IMDb cohorts use year ranges, not seasons."))
        if cohort.year_from is None and cohort.year_to is None:
            issues.append(PlanIssue(field="year_from", code="missing", message="Give a start-year range, e.g. 2010-2019."))
        else:
            year_from = cohort.year_from if cohort.year_from is not None else cohort.year_to
            year_to = cohort.year_to if cohort.year_to is not None else cohort.year_from
            if year_from > year_to:
                issues.append(PlanIssue(field="year_from", code="invalid_range", message="year_from must not exceed year_to."))
            if year_from < YEAR_MIN or year_to > year_max:
                issues.append(PlanIssue(field="year_from", code="out_of_range", message=f"Years must be in {YEAR_MIN}-{year_max}."))
        unknown_types = [t for t in cohort.title_types if t not in TITLE_TYPES]
        if unknown_types:
            issues.append(
                PlanIssue(field="title_types", code="unknown_value", message=f"Unknown title types {unknown_types}; use {TITLE_TYPES}.")
            )
        if len(cohort.genres) > 1:
            issues.append(PlanIssue(field="genres", code="too_many", message="At most one genre per cohort."))
        unknown_genres = [g for g in cohort.genres if g not in GENRES]
        if unknown_genres:
            issues.append(PlanIssue(field="genres", code="unknown_value", message=f"Unknown genres {unknown_genres}."))
        if cohort.min_votes is not None and cohort.min_votes not in VOTE_BANDS:
            issues.append(PlanIssue(field="min_votes", code="unsupported_value", message=f"min_votes must be one of {VOTE_BANDS}."))
        return issues

    def validate_plan(self, plan: AnalysisPlan, caps: SourceCapabilities) -> list[PlanIssue]:
        issues = super().validate_plan(plan, caps)
        if "trend" in plan.operations and plan.trend_by == "year":
            for index, cohort in enumerate(plan.cohorts):
                if cohort.year_from is not None and cohort.year_to is not None:
                    if cohort.year_to - cohort.year_from + 1 > MAX_YEAR_TREND_POINTS:
                        issues.append(
                            PlanIssue(
                                field=f"cohorts[{index}].year_to",
                                code="range_too_wide",
                                message=f"Yearly trends cover at most {MAX_YEAR_TREND_POINTS} years; use trend_by=decade.",
                            )
                        )
        return issues

    def cohort_label(self, cohort: CohortSpec) -> str:
        year_from = cohort.year_from if cohort.year_from is not None else cohort.year_to
        year_to = cohort.year_to if cohort.year_to is not None else cohort.year_from
        parts = [str(year_from) if year_from == year_to else f"{year_from}-{year_to}"]
        if cohort.title_types:
            parts.append("/".join(cohort.title_types))
        if cohort.genres:
            parts.append(cohort.genres[0])
        return " ".join(parts)

    def _filter(self, cohort: CohortSpec) -> CohortFilter:
        issues = self.validate_cohort(cohort)
        if issues:
            raise PlanValidationError("Invalid IMDb cohort.", issues=issues)
        year_from = cohort.year_from if cohort.year_from is not None else cohort.year_to
        year_to = cohort.year_to if cohort.year_to is not None else cohort.year_from
        return CohortFilter(
            year_from=int(year_from),
            year_to=int(year_to),
            title_types=tuple(cohort.title_types),
            genre=cohort.genres[0] if cohort.genres else None,
            min_votes=DEFAULT_MIN_VOTES if cohort.min_votes is None else int(cohort.min_votes),
        )

    # ------------------------------------------------------------------ data access
    async def cohort_stats(self, cohort: CohortSpec) -> StatsResult:
        f = self._filter(cohort)
        result, query, backend, warnings = await self._execute(lambda t: queries.cohort_summary(t, f))
        row = dict(zip(result.columns, result.rows[0])) if result.rows else {}
        n_titles = int(row.get("n_titles") or 0)
        stats = stats_from_sums(
            n_titles=n_titles,
            sum_score=float(row.get("sum_rating") or 0.0),
            sum_score_x_votes=float(row.get("sum_rating_x_votes") or 0.0),
            sum_votes=int(row.get("sum_votes") or 0),
        )
        if n_titles < LOW_SAMPLE:
            warnings.append(f"Only {n_titles} titles matched {self.cohort_label(cohort)} with at least {f.min_votes} votes.")
        return StatsResult(stats, await self._provenance(result, query, backend), warnings)

    async def rating_value_counts(self, cohort: CohortSpec) -> ValueCountsResult:
        f = self._filter(cohort)
        result, query, backend, warnings = await self._execute(lambda t: queries.rating_value_counts(t, f))
        frame = result.to_frame()
        if frame.empty:
            frame = pd.DataFrame({"score": pd.Series(dtype=float), "n_titles": pd.Series(dtype=int)})
        frame["score"] = frame["score"].astype(float)
        frame["n_titles"] = frame["n_titles"].astype(int)
        return ValueCountsResult(frame, await self._provenance(result, query, backend), warnings)

    async def trend(self, cohort: CohortSpec, *, by: TrendBy) -> TrendResult:
        if by not in ("year", "decade"):
            raise PlanValidationError(
                "IMDb trends are by year or decade.",
                issues=[PlanIssue(field="trend_by", code="unsupported_trend", message="Use year or decade.")],
            )
        f = self._filter(cohort)
        result, query, backend, warnings = await self._execute(lambda t: queries.trend(t, f, by))  # type: ignore[arg-type]
        grouped = result.to_frame()
        if grouped.empty:
            frame = pd.DataFrame(columns=["period", "n_titles", "mean_score", "weighted_mean_score", "total_votes"])
        else:
            grouped = grouped.rename(columns={"sum_rating": "sum_score", "sum_rating_x_votes": "sum_score_x_votes"})
            frame = trend_from_sums(grouped)
            frame["period"] = frame["period"].astype(int)
        return TrendResult(frame, await self._provenance(result, query, backend), warnings)

    async def cohort_items(self, cohort: CohortSpec, *, order_by: OrderBy, limit: int) -> ItemsResult:
        f = self._filter(cohort)
        label = cohort.label or self.cohort_label(cohort)
        result, query, backend, warnings = await self._execute(lambda t: queries.titles(t, f, order_by, limit))
        raw = result.to_frame()
        frame = pd.DataFrame(
            {
                "item_id": raw.get("tconst", pd.Series(dtype=str)).astype(str),
                "title": raw.get("primary_title", pd.Series(dtype=str)),
                "title_alt": [
                    (o if isinstance(o, str) and o != p else None)
                    for p, o in zip(raw.get("primary_title", []), raw.get("original_title", []))
                ],
                "cohort_label": label,
                "period": raw.get("start_year", pd.Series(dtype=int)).astype(str),
                "year": raw.get("start_year", pd.Series(dtype=int)),
                "release_date": None,
                "score": raw.get("average_rating", pd.Series(dtype=float)).astype(float),
                "votes": raw.get("num_votes", pd.Series(dtype=int)).astype("int64"),
                "url": [f"https://www.imdb.com/title/{t}/" for t in raw.get("tconst", [])],
                "image_url": None,
            },
            columns=ITEM_COLUMNS,
        )
        return ItemsResult(frame, await self._provenance(result, query, backend), warnings)
