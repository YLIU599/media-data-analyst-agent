"""What a data source can do, where a dataset came from, and how its metrics are defined."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

from app.contracts.common import AnalysisOp, SourceId, TrendBy

CohortDimension = Literal["season", "year_range", "title_type", "genre"]


class MetricDef(BaseModel):
    role: Literal["score", "votes"]
    source_field: str
    label: str
    description: str


class SourceCapabilities(BaseModel):
    source: SourceId
    display_name: str
    description: str
    backend: str
    available: bool
    unavailable_reason: str | None = None
    data_as_of: str | None = None
    cohort_dimensions: list[CohortDimension]
    title_types: list[str] = Field(default_factory=list)
    genres: list[str] = Field(default_factory=list)
    year_min: int | None = None
    year_max: int | None = None
    min_votes_options: list[int] | None = None
    default_min_votes: int
    operations: list[AnalysisOp]
    trend_by: list[TrendBy]
    metrics: list[MetricDef]
    max_cohorts: int
    max_items_per_cohort: int
    attribution: str | None = None
    notes: list[str] = Field(default_factory=list)
    example_questions: list[str] = Field(default_factory=list)


class Provenance(BaseModel):
    source: SourceId
    backend: str
    retrieved_at: datetime
    duration_ms: int
    row_count: int
    truncated: bool = False
    cached: bool = False
    api_calls: list[str] = Field(default_factory=list)
    coverage: float | None = None
    query_id: str | None = None
    query_params: list[str] = Field(default_factory=list)
    tables: list[str] = Field(default_factory=list)
    snapshot_date: str | None = None


class DatasetRef(BaseModel):
    dataset_id: str
    cohort_label: str
    kind: Literal["items", "aggregate"]
    description: str
    n_rows: int
    provenance: Provenance
    warnings: list[str] = Field(default_factory=list)
