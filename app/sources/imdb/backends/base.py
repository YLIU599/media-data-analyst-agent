from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Any

import pandas as pd

from app.sources.imdb.queries import RenderedQuery


@dataclass
class QueryResult:
    columns: list[str]
    rows: list[tuple[Any, ...]]
    duration_ms: int
    truncated: bool

    def to_frame(self) -> pd.DataFrame:
        return pd.DataFrame.from_records(self.rows, columns=self.columns)


class SqlBackend(ABC):
    """Executes rendered, validated queries. Backends never accept raw SQL from callers."""

    name: str
    table_prefix: str

    @abstractmethod
    async def execute(self, query: RenderedQuery, *, timeout_s: float) -> QueryResult: ...

    @abstractmethod
    async def ping(self) -> tuple[bool, str | None]:
        """(available, reason if not)."""
