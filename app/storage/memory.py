"""Run history kept in process memory (used when no database is configured, and in tests)."""

from __future__ import annotations

from collections import OrderedDict

from app.contracts.report import AnalysisRun


class InMemoryRunStore:
    def __init__(self, capacity: int = 200) -> None:
        self.capacity = capacity
        self._runs: OrderedDict[str, AnalysisRun] = OrderedDict()

    async def save(self, run: AnalysisRun) -> None:
        self._runs[run.run_id] = run
        self._runs.move_to_end(run.run_id)
        while len(self._runs) > self.capacity:
            self._runs.popitem(last=False)

    async def get(self, run_id: str) -> AnalysisRun | None:
        return self._runs.get(run_id)

    async def recent(self, limit: int = 20) -> list[AnalysisRun]:
        return list(reversed(list(self._runs.values())))[:limit]
