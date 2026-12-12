"""Per-run state: everything a run has fetched, computed and claimed, with code-assigned IDs.

The same object is the Agents SDK run context in agent mode and the scratchpad of the
deterministic executor. Agents can only *reference* datasets (D#), evidence (E#),
findings (F#) and hypotheses (H#); they never create those IDs themselves.
"""

from __future__ import annotations

import time
from collections import defaultdict
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from typing import Any

from app.contracts.common import AnalysisPlan, CohortSpec
from app.contracts.evidence import ChartSpec, EvidenceItem, TableSpec
from app.contracts.report import (
    CriticReport,
    FindingDraft,
    HypothesisDraft,
    OrchestratorSummary,
    RetrievalReport,
    StepEvent,
)
from app.contracts.sources import DatasetRef, SourceCapabilities
from app.core.config import Settings
from app.sources.base import DataSource
from app.sources.registry import SourceRegistry


@dataclass
class UsageCounter:
    llm_calls: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    # (agent, model, fallback) -> calls, recorded by the model that served each call
    served: dict[tuple[str, str, bool], int] = field(default_factory=dict)
    last_model: dict[str, str] = field(default_factory=dict)

    def record(self, agent: str, model: str, *, fallback: bool = False) -> None:
        key = (agent, model, fallback)
        self.served[key] = self.served.get(key, 0) + 1
        self.last_model[agent] = model

    @property
    def models(self) -> list[str]:
        return sorted({model for _, model, _ in self.served})


class RunState:
    def __init__(self, registry: SourceRegistry, settings: Settings, *, question: str | None = None) -> None:
        self.registry = registry
        self.settings = settings
        self.question = question
        self.started = time.perf_counter()

        self.available_sources: list[SourceCapabilities] = []
        self.source: DataSource | None = None
        self.caps: SourceCapabilities | None = None
        self.cohorts: dict[str, CohortSpec] = {}
        self.plan: AnalysisPlan | None = None
        self.top_n = 5

        self.datasets: list[DatasetRef] = []
        self.evidence: list[EvidenceItem] = []
        self.charts: list[ChartSpec] = []
        self.tables: list[TableSpec] = []
        self.findings: dict[str, FindingDraft] = {}
        self.hypotheses: dict[str, HypothesisDraft] = {}
        self.warnings: list[str] = []

        self.retrieval_report: RetrievalReport | None = None
        self.orchestrator_summary: OrchestratorSummary | None = None
        self.critic_report: CriticReport | None = None
        self.delegations: list[str] = []
        self.operations_run: list[str] = []
        self.usage = UsageCounter()
        self.steps: list[StepEvent] = []

        self._counters: dict[str, int] = defaultdict(int)
        self._cache: dict[Any, Any] = {}

    # ----------------------------------------------------------------- identifiers
    def next_id(self, prefix: str) -> str:
        self._counters[prefix] += 1
        return f"{prefix}{self._counters[prefix]}"

    # ----------------------------------------------------------------- records
    def add_dataset(self, dataset: DatasetRef) -> DatasetRef:
        self.datasets.append(dataset)
        for warning in dataset.warnings:
            if warning not in self.warnings:
                self.warnings.append(warning)
        return dataset

    def add_evidence(self, **fields: Any) -> EvidenceItem:
        item = EvidenceItem(evidence_id=self.next_id("E"), **fields)
        self.evidence.append(item)
        return item

    def evidence_by_id(self) -> dict[str, EvidenceItem]:
        return {item.evidence_id: item for item in self.evidence}

    def add_chart(self, **fields: Any) -> ChartSpec:
        chart = ChartSpec(chart_id=self.next_id("C"), **fields)
        self.charts.append(chart)
        return chart

    def add_table(self, **fields: Any) -> TableSpec:
        table = TableSpec(table_id=self.next_id("T"), **fields)
        self.tables.append(table)
        return table

    def add_finding(self, draft: FindingDraft) -> str:
        finding_id = self.next_id("F")
        self.findings[finding_id] = draft
        return finding_id

    def add_hypothesis(self, draft: HypothesisDraft) -> str:
        hypothesis_id = self.next_id("H")
        self.hypotheses[hypothesis_id] = draft
        return hypothesis_id

    # ----------------------------------------------------------------- cache
    def cached(self, key: Any) -> Any:
        return self._cache.get(key)

    def store(self, key: Any, value: Any) -> Any:
        self._cache[key] = value
        return value

    # ----------------------------------------------------------------- steps
    @contextmanager
    def step(self, name: str, agent: str | None = None, detail: str | None = None) -> Iterator[dict[str, Any]]:
        info: dict[str, Any] = {"detail": detail}
        started = time.perf_counter()
        status = "ok"
        try:
            yield info
        except Exception as exc:
            status = "error"
            info["detail"] = f"{type(exc).__name__}: {getattr(exc, 'message', str(exc))}"[:300]
            raise
        finally:
            self.steps.append(
                StepEvent(
                    seq=len(self.steps) + 1,
                    name=name,
                    agent=agent,
                    status=status,  # type: ignore[arg-type]
                    duration_ms=int((time.perf_counter() - started) * 1000),
                    detail=info.get("detail"),
                )
            )

    def elapsed_ms(self) -> int:
        return int((time.perf_counter() - self.started) * 1000)
