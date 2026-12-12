from __future__ import annotations

import asyncio
import logging
from collections.abc import AsyncIterator

from fastapi import APIRouter, Request
from fastapi.responses import StreamingResponse

from app.api.errors import ERROR_RESPONSES
from app.contracts.report import AnalysisRun, AnalyzeRequest, ErrorInfo, ProgressEvent
from app.core.errors import AppError, NotFound
from app.service import analyze

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/v2", tags=["analyses"])


@router.post("/analyses", response_model=AnalysisRun, responses=ERROR_RESPONSES)
async def create_analysis(body: AnalyzeRequest, request: Request) -> AnalysisRun:
    """Run one analysis. Agent mode takes a question; deterministic mode takes a plan."""
    state = request.app.state
    state.limits.check(request, body.mode)
    run = await analyze(body, registry=state.registry, settings=state.settings)
    await state.store.save(run)
    return run


@router.post(
    "/analyses/stream",
    response_class=StreamingResponse,
    responses={
        200: {"model": ProgressEvent, "description": "NDJSON: one ProgressEvent per line, ending with a run or an error event."},
        **ERROR_RESPONSES,
    },
)
async def stream_analysis(body: AnalyzeRequest, request: Request) -> StreamingResponse:
    """Run one analysis and report each step as it starts and finishes, in the same response.

    Runs are kept in process memory, so progress is streamed here rather than polled from a
    second request that could reach another instance. Rate limits are checked before streaming.
    """
    state = request.app.state
    state.limits.check(request, body.mode)
    queue: asyncio.Queue[ProgressEvent | None] = asyncio.Queue()

    async def run() -> None:
        try:
            result = await analyze(body, registry=state.registry, settings=state.settings, on_event=queue.put_nowait)
            await state.store.save(result)
            queue.put_nowait(ProgressEvent(type="run", run=result))
        except AppError as exc:
            error = ErrorInfo(code=exc.code, message=exc.message, retryable=exc.retryable, issues=exc.issues)
            queue.put_nowait(ProgressEvent(type="error", error=error, http_status=exc.status_code))
        except Exception:
            logger.exception("Streamed analysis failed")
            error = ErrorInfo(code="internal", message="Unexpected server error.")
            queue.put_nowait(ProgressEvent(type="error", error=error, http_status=500))
        finally:
            queue.put_nowait(None)

    task = asyncio.create_task(run())

    async def lines() -> AsyncIterator[str]:
        try:
            while (event := await queue.get()) is not None:
                yield event.model_dump_json() + "\n"
        finally:
            if not task.done():  # the client went away: stop spending model calls
                task.cancel()

    return StreamingResponse(lines(), media_type="application/x-ndjson", headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@router.get("/analyses/{run_id}", response_model=AnalysisRun, responses=ERROR_RESPONSES)
async def get_analysis(run_id: str, request: Request) -> AnalysisRun:
    run = await request.app.state.store.get(run_id)
    if run is None:
        raise NotFound(f"No analysis run {run_id}.")
    return run
