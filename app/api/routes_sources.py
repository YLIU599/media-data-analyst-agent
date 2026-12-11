from __future__ import annotations

from fastapi import APIRouter, Request

from app.api.errors import ERROR_RESPONSES
from app.contracts.sources import SourceCapabilities

router = APIRouter(prefix="/api/v2", tags=["sources"])


@router.get("/sources", response_model=list[SourceCapabilities], responses=ERROR_RESPONSES)
async def list_sources(request: Request) -> list[SourceCapabilities]:
    """Configured data sources, what each supports, and whether it is currently available."""
    return await request.app.state.registry.capabilities()
