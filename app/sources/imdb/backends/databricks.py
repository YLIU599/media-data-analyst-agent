"""Databricks SQL warehouse backend (databricks-sql-connector, native named parameters).

Read-only by construction: it only executes RenderedQuery objects that passed
``validate_rendered`` (single SELECT, allowlisted gold tables, bound parameters, literal
LIMIT). On a production workspace the service principal should also hold nothing but
SELECT on the gold schema; Free Edition only offers personal access tokens, so there the
code-level checks are the boundary.
"""

from __future__ import annotations

import asyncio
import logging
import time
from typing import Any

from app.core.errors import QueryTimeout, SourceUnavailable
from app.sources.imdb.backends.base import QueryResult, SqlBackend
from app.sources.imdb.queries import RenderedQuery

logger = logging.getLogger(__name__)


class DatabricksSqlBackend(SqlBackend):
    name = "databricks-sql"

    def __init__(
        self,
        *,
        server_hostname: str,
        http_path: str,
        access_token: str | None,
        catalog: str,
        schema: str,
        first_query_timeout_s: float = 90.0,
        profile: str | None = None,
    ) -> None:
        self._server_hostname = server_hostname.replace("https://", "").rstrip("/")
        self._http_path = http_path
        self._token = access_token
        # Without a token, authenticate with a Databricks CLI profile (OAuth, e.g. after
        # `databricks auth login`), so local runs need no long-lived personal access token.
        self._profile = profile
        self.table_prefix = f"{catalog}.{schema}"
        self._first_query_timeout_s = first_query_timeout_s
        self._warm = False

    def _connect(self, timeout_s: float) -> Any:
        try:
            from databricks import sql  # optional dependency: the "databricks" extra
        except ImportError as exc:  # pragma: no cover - depends on installed extras
            raise SourceUnavailable("databricks-sql-connector is not installed") from exc
        auth: dict[str, Any]
        if self._token:
            auth = {"access_token": self._token}
        else:
            from databricks.sdk.core import Config

            config = Config(profile=self._profile, host=f"https://{self._server_hostname}")
            auth = {"credentials_provider": lambda: config.authenticate}
        return sql.connect(
            server_hostname=self._server_hostname,
            http_path=self._http_path,
            session_configuration={"STATEMENT_TIMEOUT": str(int(timeout_s))},
            _socket_timeout=timeout_s + 15,
            **auth,
        )

    def _run(self, query: RenderedQuery, timeout_s: float) -> QueryResult:
        started = time.perf_counter()
        try:
            with self._connect(timeout_s) as connection, connection.cursor() as cursor:
                cursor.execute(query.sql, parameters=query.params)
                rows = cursor.fetchmany(query.max_rows + 1)
                columns = [d[0] for d in cursor.description]
        except SourceUnavailable:
            raise
        except Exception as exc:  # connector raises several unrelated exception types
            text = str(exc)
            logger.warning("Databricks query %s failed: %s", query.query_id, text[:500])
            if "timeout" in text.lower() or "timed out" in text.lower():
                raise QueryTimeout(f"{query.query_id} exceeded {timeout_s:.0f}s") from exc
            raise SourceUnavailable(f"Databricks SQL query failed ({type(exc).__name__}).") from exc
        truncated = len(rows) > query.max_rows
        return QueryResult(
            columns=columns,
            rows=[tuple(r) for r in rows[: query.max_rows]],
            duration_ms=int((time.perf_counter() - started) * 1000),
            truncated=truncated,
        )

    async def execute(self, query: RenderedQuery, *, timeout_s: float) -> QueryResult:
        # A serverless warehouse may need to start on the first query after idling.
        effective = timeout_s if self._warm else max(timeout_s, self._first_query_timeout_s)
        try:
            result = await asyncio.wait_for(asyncio.to_thread(self._run, query, effective), timeout=effective + 20)
        except TimeoutError as exc:
            raise QueryTimeout(f"{query.query_id} exceeded {effective:.0f}s") from exc
        self._warm = True
        return result

    async def ping(self) -> tuple[bool, str | None]:
        if not (self._server_hostname and self._http_path and (self._token or self._profile)):
            return False, "Databricks connection settings are incomplete."
        return True, None
