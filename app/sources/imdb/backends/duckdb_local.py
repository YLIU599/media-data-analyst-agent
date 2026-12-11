"""DuckDB over local parquet copies of the gold tables.

Used for the no-credentials quickstart, CI, and as an explicit (never silent) fallback.
It runs the same rendered queries as the Databricks backend; only the parameter marker
syntax differs (``:name`` becomes ``$name``).
"""

from __future__ import annotations

import asyncio
import re
import time
from pathlib import Path

import duckdb

from app.core.errors import QueryTimeout, SourceUnavailable
from app.sources.imdb.backends.base import QueryResult, SqlBackend
from app.sources.imdb.queries import RenderedQuery

GOLD_TABLES = ("title_ratings", "title_genres", "rating_summary_by_year", "rating_summary_by_year_genre")
_MARKER = re.compile(r"(?<![:\w]):([A-Za-z_][A-Za-z0-9_]*)")


class DuckDbLocalBackend(SqlBackend):
    table_prefix = "imdb_gold"

    def __init__(self, gold_dir: Path, name: str = "duckdb-synthetic-sample") -> None:
        self.name = name
        self.gold_dir = Path(gold_dir)
        self._connection: duckdb.DuckDBPyConnection | None = None
        self._error: str | None = None

    def _connect(self) -> duckdb.DuckDBPyConnection:
        if self._connection is not None:
            return self._connection
        missing = [t for t in GOLD_TABLES if not self._parquet_glob(t)]
        if missing:
            self._error = f"Missing gold parquet files for: {', '.join(missing)} in {self.gold_dir}"
            raise SourceUnavailable(self._error)
        connection = duckdb.connect(":memory:")
        connection.execute("CREATE SCHEMA imdb_gold")
        for table in GOLD_TABLES:
            pattern = self._parquet_glob(table).replace("'", "''")
            connection.execute(f"CREATE VIEW imdb_gold.{table} AS SELECT * FROM read_parquet('{pattern}')")
        self._connection = connection
        return connection

    def _parquet_glob(self, table: str) -> str:
        single = self.gold_dir / f"{table}.parquet"
        if single.exists():
            return single.as_posix()
        folder = self.gold_dir / table
        if folder.is_dir() and any(folder.glob("*.parquet")):
            return (folder / "*.parquet").as_posix()
        return ""

    def _run(self, query: RenderedQuery) -> QueryResult:
        started = time.perf_counter()
        cursor = self._connect().cursor()
        try:
            sql = _MARKER.sub(lambda m: f"${m.group(1)}", query.sql)
            cursor.execute(sql, query.params)
            rows = cursor.fetchmany(query.max_rows + 1)
            columns = [d[0] for d in cursor.description]
        finally:
            cursor.close()
        truncated = len(rows) > query.max_rows
        return QueryResult(
            columns=columns,
            rows=[tuple(r) for r in rows[: query.max_rows]],
            duration_ms=int((time.perf_counter() - started) * 1000),
            truncated=truncated,
        )

    async def execute(self, query: RenderedQuery, *, timeout_s: float) -> QueryResult:
        try:
            return await asyncio.wait_for(asyncio.to_thread(self._run, query), timeout=timeout_s)
        except TimeoutError as exc:
            raise QueryTimeout(f"{query.query_id} exceeded {timeout_s:.0f}s") from exc

    async def ping(self) -> tuple[bool, str | None]:
        try:
            self._connect()
            return True, None
        except SourceUnavailable as exc:
            return False, exc.message
