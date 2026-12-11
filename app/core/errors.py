"""Application errors with a stable code, HTTP status and retry hint.

Handlers in app.main turn these into ``{"error": {...}}`` bodies. Upstream response bodies
and stack traces are never included in what the client sees.
"""

from __future__ import annotations

from app.contracts.common import PlanIssue


class AppError(Exception):
    code = "internal"
    status_code = 500
    retryable = False

    def __init__(self, message: str, *, issues: list[PlanIssue] | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.issues = issues or []


class PlanValidationError(AppError):
    code = "plan_invalid"
    status_code = 422


class SourceUnavailable(AppError):
    code = "source_unavailable"
    status_code = 503
    retryable = True


class QueryTimeout(AppError):
    code = "query_timeout"
    status_code = 504
    retryable = True


class ResultTooLarge(AppError):
    code = "result_too_large"
    status_code = 422


class LlmUnavailable(AppError):
    code = "llm_unavailable"
    status_code = 502
    retryable = True


class RateLimited(AppError):
    code = "rate_limited"
    status_code = 429
    retryable = True


class NotFound(AppError):
    code = "not_found"
    status_code = 404
