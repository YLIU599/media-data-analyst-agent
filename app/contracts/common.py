"""Shared request vocabulary: sources, cohorts and analysis plans.

Models in this module are also used as LLM tool parameters, so they stay flat and avoid
schema features that Gemini function declarations handle poorly (open dicts, unions of
objects, recursion). Range checks live in each source's validate_cohort, not in the schema.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

SourceId = Literal["bangumi", "imdb"]
AnalysisOp = Literal[
    "cohort_compare",
    "rating_distribution",
    "trend",
    "top_titles",
    "score_popularity_gap",
]
SeasonName = Literal["winter", "spring", "summer", "fall"]
TrendBy = Literal["year", "decade", "season"]
RankBy = Literal["score", "votes"]

ALL_OPERATIONS: tuple[AnalysisOp, ...] = (
    "cohort_compare",
    "rating_distribution",
    "trend",
    "top_titles",
    "score_popularity_gap",
)


class ApiModel(BaseModel):
    """Base for response-only models: fields with defaults are always present in responses,
    so the generated TypeScript types mark them as required."""

    model_config = ConfigDict(json_schema_serialization_defaults_required=True)


class SeasonRef(BaseModel):
    year: int = Field(description="Calendar year of the anime season, e.g. 2025.")
    season: SeasonName

    @property
    def label(self) -> str:
        return f"{self.year}-{self.season}"


class CohortSpec(BaseModel):
    """A group of titles to analyse. Which fields apply depends on the source."""

    label: str | None = Field(
        default=None,
        description="Optional short display label. A canonical label is generated when omitted.",
    )
    season: SeasonRef | None = Field(
        default=None, description="Bangumi only: one anime season."
    )
    year_from: int | None = Field(
        default=None,
        description="First release year (inclusive). Bangumi: whole-year cohorts; IMDb: start year range.",
    )
    year_to: int | None = Field(default=None, description="Last release year (inclusive).")
    title_types: list[str] = Field(
        default_factory=list, description="IMDb only: title types such as movie or tvSeries."
    )
    genres: list[str] = Field(
        default_factory=list, description="IMDb only: at most one genre, e.g. Drama."
    )
    min_votes: int | None = Field(
        default=None,
        description="Minimum number of ratings per title. Uses the source default when omitted.",
    )


class AnalysisPlan(BaseModel):
    source: SourceId
    operations: list[AnalysisOp] = Field(min_length=1, max_length=3)
    cohorts: list[CohortSpec] = Field(min_length=1, max_length=4)
    trend_by: TrendBy | None = None
    top_n: int = Field(default=5, ge=1, le=20)
    rank_by: RankBy = "score"


class PlanIssue(ApiModel):
    field: str
    code: str
    message: str
