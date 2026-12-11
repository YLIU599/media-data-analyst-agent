"""Computed evidence, charts and tables. Every number shown to a user comes from here."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from app.contracts.common import AnalysisOp

EvidenceFlag = Literal["low_sample", "truncated_input", "top_k_sample"]


class EvidenceItem(BaseModel):
    evidence_id: str
    op: AnalysisOp
    metric: str
    cohort_label: str | None = None
    subject: str | None = None
    value: float | None = None
    text_value: str | None = None
    unit: str | None = None
    dataset_ids: list[str] = Field(default_factory=list)
    method: str
    flags: list[EvidenceFlag] = Field(default_factory=list)


class ChartPoint(BaseModel):
    x: str
    y: float
    x_value: float | None = None
    label: str | None = None


class ChartSeries(BaseModel):
    name: str
    points: list[ChartPoint]


class ChartSpec(BaseModel):
    chart_id: str
    kind: Literal["bar", "line", "histogram", "scatter"]
    title: str
    x_label: str
    y_label: str
    series: list[ChartSeries]
    evidence_ids: list[str] = Field(default_factory=list)


class TableSpec(BaseModel):
    table_id: str
    title: str
    columns: list[str]
    rows: list[list[str | float | int | None]]
    evidence_ids: list[str] = Field(default_factory=list)
