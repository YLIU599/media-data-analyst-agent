from __future__ import annotations

from fastapi import APIRouter, Query, Request

from app.api.errors import ERROR_RESPONSES
from app.contracts.report import AnalysisRun, AnalyzeRequest
from app.core.errors import NotFound
from app.service import analyze

router = APIRouter(prefix="/api/v2", tags=["analyses"])


@router.post("/analyses", response_model=AnalysisRun, responses=ERROR_RESPONSES)
async def create_analysis(body: AnalyzeRequest, request: Request) -> AnalysisRun:
    """Run one analysis. Agent mode takes a question; deterministic mode takes a plan."""
    state = request.app.state
    state.limits.check(request, body.mode)
    run = await analyze(body, registry=state.registry, settings=state.settings)
    await state.store.save(run)
    return run


@router.get("/analyses", response_model=list[AnalysisRun], responses=ERROR_RESPONSES)
async def list_analyses(request: Request, limit: int = Query(default=10, ge=1, le=50)) -> list[AnalysisRun]:
    return await request.app.state.store.recent(limit)


@router.get("/analyses/{run_id}", response_model=AnalysisRun, responses=ERROR_RESPONSES)
async def get_analysis(run_id: str, request: Request) -> AnalysisRun:
    run = await request.app.state.store.get(run_id)
    if run is None:
        raise NotFound(f"No analysis run {run_id}.")
    return run
