"""Async client for the Bangumi browse endpoint (GET /v0/subjects).

Changes from v1.0:

* the access token is optional; the endpoint is public, and an expired token used to turn
  every request into a 401 (that is what broke the original Cloud Run demo);
* the API-reported ``total`` is returned so callers can report coverage and truncation;
* upstream error bodies are logged, not passed through to API clients.
"""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass, field
from typing import Any

import httpx

from app.core.config import Settings
from app.core.errors import SourceUnavailable

logger = logging.getLogger(__name__)

ANIME_SUBJECT_TYPE = 2


@dataclass
class MonthPage:
    year: int
    month: int
    items: list[dict[str, Any]]
    total: int | None
    pages_fetched: int
    api_calls: list[str] = field(default_factory=list)

    @property
    def truncated(self) -> bool:
        return self.total is not None and len(self.items) < self.total


class BangumiClient:
    def __init__(self, settings: Settings, transport: httpx.AsyncBaseTransport | None = None) -> None:
        self.settings = settings
        self._transport = transport
        self._client: httpx.AsyncClient | None = None
        self._use_token = bool(settings.bangumi_token)

    async def __aenter__(self) -> BangumiClient:
        self._client = httpx.AsyncClient(
            base_url=self.settings.bangumi_base_url,
            timeout=self.settings.bangumi_timeout_seconds,
            headers={"User-Agent": self.settings.bangumi_user_agent, "Accept": "application/json"},
            transport=self._transport,
        )
        return self

    async def __aexit__(self, exc_type, exc, tb) -> None:
        if self._client is not None:
            await self._client.aclose()

    def _headers(self) -> dict[str, str]:
        if self._use_token:
            return {"Authorization": f"Bearer {self.settings.bangumi_token}"}
        return {}

    async def _get(self, path: str, params: dict[str, Any]) -> Any:
        if self._client is None:
            raise RuntimeError("BangumiClient must be used as an async context manager.")
        try:
            response = await self._client.get(path, params=params, headers=self._headers())
            if response.status_code == 401 and self._use_token:
                logger.warning("Bangumi rejected the configured token; retrying without it.")
                self._use_token = False
                response = await self._client.get(path, params=params, headers=self._headers())
        except httpx.HTTPError as exc:
            raise SourceUnavailable(f"Bangumi API request failed: {type(exc).__name__}") from exc
        if response.status_code >= 400:
            logger.warning("Bangumi API %s returned %s: %s", path, response.status_code, response.text[:300])
            raise SourceUnavailable(f"Bangumi API returned HTTP {response.status_code}.")
        return response.json()

    async def fetch_month(self, *, year: int, month: int, page_limit: int, per_page: int) -> MonthPage:
        items: list[dict[str, Any]] = []
        total: int | None = None
        pages = 0
        for page_index in range(page_limit):
            params = {
                "type": ANIME_SUBJECT_TYPE,
                "year": year,
                "month": month,
                "sort": "rank",
                "limit": per_page,
                "offset": page_index * per_page,
            }
            payload = await self._get("/v0/subjects", params)
            pages += 1
            page_items = [x for x in (payload.get("data") or []) if isinstance(x, dict)]
            if isinstance(payload.get("total"), int):
                total = payload["total"]
            items.extend(page_items)
            if len(page_items) < per_page or (total is not None and len(items) >= total):
                break
            if self.settings.bangumi_request_pause_seconds > 0:
                await asyncio.sleep(self.settings.bangumi_request_pause_seconds)
        call = (
            f"GET /v0/subjects?type=2&year={year}&month={month}&sort=rank&limit={per_page} "
            f"({pages} page{'s' if pages != 1 else ''})"
        )
        return MonthPage(year=year, month=month, items=items, total=total, pages_fetched=pages, api_calls=[call])
