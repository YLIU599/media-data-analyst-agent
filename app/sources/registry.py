"""Builds the configured data sources once per process."""

from __future__ import annotations

from functools import lru_cache

from app.contracts.common import PlanIssue, SourceId
from app.contracts.sources import SourceCapabilities
from app.core.config import Settings, get_settings
from app.core.errors import PlanValidationError, SourceUnavailable
from app.sources.bangumi.source import BangumiSource
from app.sources.base import DataSource
from app.sources.imdb.backends.base import SqlBackend
from app.sources.imdb.backends.duckdb_local import DuckDbLocalBackend


class SourceRegistry:
    def __init__(self, sources: dict[str, DataSource]) -> None:
        self._sources = sources

    def ids(self) -> list[str]:
        return list(self._sources)

    def get(self, source_id: SourceId | str) -> DataSource:
        source = self._sources.get(source_id)
        if source is None:
            raise PlanValidationError(
                f"Unknown or disabled source: {source_id}",
                issues=[PlanIssue(field="source", code="unknown_source", message=f"Available: {self.ids()}")],
            )
        return source

    async def capabilities(self) -> list[SourceCapabilities]:
        out = []
        for source in self._sources.values():
            try:
                out.append(await source.capabilities())
            except SourceUnavailable:
                continue
        return out


def _local_backend(settings: Settings) -> DuckDbLocalBackend:
    return DuckDbLocalBackend(settings.imdb_local_gold_dir, name=settings.imdb_local_backend_name)


def _imdb_backends(settings: Settings) -> tuple[SqlBackend, SqlBackend | None]:
    if settings.imdb_backend == "databricks":
        from app.sources.imdb.backends.databricks import DatabricksSqlBackend

        primary = DatabricksSqlBackend(
            server_hostname=settings.databricks_server_hostname or "",
            http_path=settings.databricks_http_path or "",
            access_token=settings.databricks_token,
            catalog=settings.databricks_catalog,
            schema=settings.imdb_gold_schema,
            profile=settings.databricks_profile,
        )
        return primary, (_local_backend(settings) if settings.imdb_fallback_to_local else None)
    return _local_backend(settings), None


def build_registry(settings: Settings) -> SourceRegistry:
    sources: dict[str, DataSource] = {"bangumi": BangumiSource(settings)}
    if settings.imdb_backend != "disabled":
        from app.sources.imdb.source import ImdbSource

        primary, fallback = _imdb_backends(settings)
        sources["imdb"] = ImdbSource(settings, primary, fallback)
    return SourceRegistry(sources)


@lru_cache
def get_registry() -> SourceRegistry:
    return build_registry(get_settings())
