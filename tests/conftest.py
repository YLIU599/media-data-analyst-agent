"""Shared fixtures: settings without network or credentials, a Bangumi API replay, and the app."""

from __future__ import annotations

import json
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import create_app
from app.sources.bangumi.client import BangumiClient
from app.sources.bangumi.source import BangumiSource
from app.sources.imdb.backends.duckdb_local import DuckDbLocalBackend
from app.sources.imdb.source import ImdbSource
from app.sources.registry import SourceRegistry

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "tests" / "fixtures"
GOLD_SAMPLE = ROOT / "data" / "sample" / "imdb_gold"


def bangumi_fixture() -> dict:
    return json.loads((FIXTURES / "bangumi" / "2025_spring_summer.json").read_text(encoding="utf-8"))


def bangumi_transport(fixture: dict, calls: list | None = None, fail_with: int | None = None) -> httpx.MockTransport:
    """Replays recorded /v0/subjects pages; unknown months return an empty page."""

    def handler(request: httpx.Request) -> httpx.Response:
        if calls is not None:
            calls.append(request)
        if fail_with is not None:
            return httpx.Response(fail_with, json={"title": "error"})
        params = request.url.params
        key = f"{params['year']}-{int(params['month']):02d}"
        limit, offset = int(params["limit"]), int(params["offset"])
        month = fixture["months"].get(key)
        if month is None:
            return httpx.Response(200, json={"data": [], "total": 0, "limit": limit, "offset": offset})
        items = [item for page in month["pages"] for item in page]
        return httpx.Response(
            200, json={"data": items[offset: offset + limit], "total": month["total"], "limit": limit, "offset": offset}
        )

    return httpx.MockTransport(handler)


@pytest.fixture()
def settings(tmp_path) -> Settings:
    return Settings(
        _env_file=None,
        bangumi_token="",
        bangumi_request_pause_seconds=0.0,
        imdb_backend="duckdb",
        imdb_local_gold_dir=GOLD_SAMPLE,
        rate_limit_enabled=False,
        vertex_project=None,
        database_url=f"sqlite+aiosqlite:///{(tmp_path / 'test.db').as_posix()}",
    )


@pytest.fixture()
def bangumi_calls() -> list:
    return []


@pytest.fixture()
def registry(settings, bangumi_calls) -> SourceRegistry:
    fixture = bangumi_fixture()
    bangumi = BangumiSource(settings, client_factory=lambda: BangumiClient(settings, transport=bangumi_transport(fixture, bangumi_calls)))
    imdb = ImdbSource(settings, DuckDbLocalBackend(GOLD_SAMPLE))
    return SourceRegistry({"bangumi": bangumi, "imdb": imdb})


@pytest.fixture()
def client(settings, registry) -> TestClient:
    return TestClient(create_app(settings=settings, registry=registry))
