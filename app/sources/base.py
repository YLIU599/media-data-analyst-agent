"""The DataSource interface shared by every media platform.

A source declares what it supports (capabilities), validates cohort specs against those
capabilities, and returns data together with provenance. Sources never interpret results;
all statistics are computed by app.analysis or pushed down to SQL.

Two retrieval shapes exist:

* item-backed sources (Bangumi) load a whole cohort and derive every view from it in pandas;
* warehouse-backed sources (IMDb) push aggregation into SQL and only fetch bounded samples.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Literal

import pandas as pd

from app.analysis.stats import CohortStats, stats_from_items, trend_from_items, value_counts_from_items
from app.contracts.common import AnalysisPlan, CohortSpec, PlanIssue, SourceId, TrendBy
from app.contracts.sources import Provenance, SourceCapabilities

ITEM_COLUMNS = [
    "item_id",
    "title",
    "title_alt",
    "cohort_label",
    "period",
    "year",
    "release_date",
    "score",
    "votes",
    "url",
    "image_url",
]

OrderBy = Literal["score", "votes"]


@dataclass
class StatsResult:
    stats: CohortStats
    provenance: Provenance
    warnings: list[str] = field(default_factory=list)


@dataclass
class ItemsResult:
    frame: pd.DataFrame
    provenance: Provenance
    warnings: list[str] = field(default_factory=list)


@dataclass
class ValueCountsResult:
    counts: pd.DataFrame  # columns: score, n_titles
    provenance: Provenance
    warnings: list[str] = field(default_factory=list)


@dataclass
class TrendResult:
    frame: pd.DataFrame  # columns: period, n_titles, mean_score, weighted_mean_score, total_votes
    provenance: Provenance
    warnings: list[str] = field(default_factory=list)


def empty_items_frame() -> pd.DataFrame:
    return pd.DataFrame(columns=ITEM_COLUMNS)


def sort_items(frame: pd.DataFrame, order_by: OrderBy) -> pd.DataFrame:
    if frame.empty:
        return frame
    keys = ["score", "votes"] if order_by == "score" else ["votes", "score"]
    return frame.sort_values(keys + ["item_id"], ascending=[False, False, True], kind="mergesort")


class DataSource(ABC):
    id: SourceId

    @abstractmethod
    async def capabilities(self) -> SourceCapabilities: ...

    @abstractmethod
    def validate_cohort(self, cohort: CohortSpec) -> list[PlanIssue]: ...

    @abstractmethod
    def cohort_label(self, cohort: CohortSpec) -> str:
        """Canonical label used when the caller did not provide one."""

    @abstractmethod
    async def cohort_stats(self, cohort: CohortSpec) -> StatsResult:
        """Exact statistics over the whole cohort."""

    @abstractmethod
    async def cohort_items(self, cohort: CohortSpec, *, order_by: OrderBy, limit: int) -> ItemsResult:
        """Title-level rows in canonical columns, ordered and capped by the source."""

    @abstractmethod
    async def rating_value_counts(self, cohort: CohortSpec) -> ValueCountsResult:
        """Number of titles at each score value, used for distributions and exact medians."""

    @abstractmethod
    async def trend(self, cohort: CohortSpec, *, by: TrendBy) -> TrendResult: ...

    def validate_plan(self, plan: AnalysisPlan, caps: SourceCapabilities) -> list[PlanIssue]:
        issues: list[PlanIssue] = []
        for op in plan.operations:
            if op not in caps.operations:
                issues.append(
                    PlanIssue(field="operations", code="unsupported_operation", message=f"{op} is not supported by {self.id}.")
                )
        if len(plan.cohorts) > caps.max_cohorts:
            issues.append(
                PlanIssue(
                    field="cohorts",
                    code="too_many_cohorts",
                    message=f"{self.id} supports at most {caps.max_cohorts} cohorts per analysis.",
                )
            )
        if "trend" in plan.operations:
            if plan.trend_by is None:
                issues.append(PlanIssue(field="trend_by", code="missing", message="trend needs trend_by."))
            elif plan.trend_by not in caps.trend_by:
                issues.append(
                    PlanIssue(
                        field="trend_by",
                        code="unsupported_trend",
                        message=f"{self.id} supports trend_by in {caps.trend_by}.",
                    )
                )
        if "score_popularity_gap" in plan.operations and len(plan.cohorts) < 1:
            issues.append(PlanIssue(field="cohorts", code="missing", message="Gap analysis needs a cohort."))
        for index, cohort in enumerate(plan.cohorts):
            for issue in self.validate_cohort(cohort):
                issues.append(
                    PlanIssue(field=f"cohorts[{index}].{issue.field}", code=issue.code, message=issue.message)
                )
        return issues


class ItemsBackedSource(DataSource):
    """A source that loads complete cohorts and derives every view from the item frame."""

    @abstractmethod
    async def load_cohort(self, cohort: CohortSpec) -> ItemsResult:
        """All titles in the cohort (after the source's own filters), canonical columns."""

    async def cohort_stats(self, cohort: CohortSpec) -> StatsResult:
        loaded = await self.load_cohort(cohort)
        return StatsResult(stats_from_items(loaded.frame), loaded.provenance, list(loaded.warnings))

    async def cohort_items(self, cohort: CohortSpec, *, order_by: OrderBy, limit: int) -> ItemsResult:
        loaded = await self.load_cohort(cohort)
        frame = sort_items(loaded.frame, order_by).head(limit).reset_index(drop=True)
        provenance = loaded.provenance.model_copy(update={"row_count": int(len(frame))})
        return ItemsResult(frame, provenance, list(loaded.warnings))

    async def rating_value_counts(self, cohort: CohortSpec) -> ValueCountsResult:
        loaded = await self.load_cohort(cohort)
        return ValueCountsResult(value_counts_from_items(loaded.frame), loaded.provenance, list(loaded.warnings))

    async def trend(self, cohort: CohortSpec, *, by: TrendBy) -> TrendResult:
        loaded = await self.load_cohort(cohort)
        column = "period" if by == "season" else "year"
        frame = loaded.frame.copy()
        if by == "year" and not frame.empty and frame["period"].astype(str).str.match(r"^\d{4}-(winter|spring|summer|fall)$").all():
            # Season windows cross calendar years (winter 2024 starts in December 2023).
            frame["year"] = frame["period"].astype(str).str.slice(0, 4).astype(int)
        if by == "decade" and not frame.empty:
            frame["decade"] = (frame["year"].astype(int) // 10) * 10
            column = "decade"
        trend = trend_from_items(frame, column)
        if by == "season" and not trend.empty:
            trend = trend.sort_values("period", key=lambda s: s.map(_season_sort_key)).reset_index(drop=True)
        return TrendResult(trend, loaded.provenance, list(loaded.warnings))


_SEASON_ORDER = {"winter": 0, "spring": 1, "summer": 2, "fall": 3}


def _season_sort_key(label: str) -> tuple[int, int]:
    year, _, name = str(label).partition("-")
    return (int(year) if year.isdigit() else 0, _SEASON_ORDER.get(name, 9))
