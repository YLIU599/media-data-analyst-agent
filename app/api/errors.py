"""One error shape for every failure: ``{"error": {"code", "message", "retryable", "issues"}}``."""

from __future__ import annotations

import logging

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from app.contracts.common import PlanIssue
from app.contracts.report import ErrorInfo
from app.core.errors import AppError

logger = logging.getLogger(__name__)


class ErrorBody(BaseModel):
    error: ErrorInfo


ERROR_RESPONSES = {
    code: {"model": ErrorBody}
    for code in (404, 422, 429, 502, 503, 504)
}


def _body(code: str, message: str, *, retryable: bool = False, issues: list[PlanIssue] | None = None) -> dict:
    return ErrorBody(error=ErrorInfo(code=code, message=message, retryable=retryable, issues=issues or [])).model_dump()


def install_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(AppError)
    async def _app_error(request: Request, exc: AppError) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            content=_body(exc.code, exc.message, retryable=exc.retryable, issues=exc.issues),
        )

    @app.exception_handler(RequestValidationError)
    async def _validation(request: Request, exc: RequestValidationError) -> JSONResponse:
        issues = [
            PlanIssue(field=".".join(str(p) for p in err.get("loc", [])[1:]) or "body", code=str(err.get("type", "invalid")), message=str(err.get("msg", "")))
            for err in exc.errors()
        ]
        return JSONResponse(status_code=422, content=_body("request_invalid", "The request body is not valid.", issues=issues))

    @app.exception_handler(Exception)
    async def _unexpected(request: Request, exc: Exception) -> JSONResponse:
        logger.exception("Unhandled error on %s", request.url.path)
        return JSONResponse(status_code=500, content=_body("internal", "Unexpected server error."))
