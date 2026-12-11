"""Function tools for the retrieval and EDA specialists.

Every tool delegates to AnalysisExecutor and returns compact JSON with code-assigned IDs.
Plan problems come back as structured issues the model can fix; infrastructure failures
(source down, query timeout) propagate and end the run with a typed error.
"""

from __future__ import annotations

import json

from agents import RunContextWrapper, function_tool

from app.analysis.executor import AnalysisExecutor, OpResult, evidence_table
from app.analysis.state import RunState
from app.contracts.common import CohortSpec, RankBy, SourceId, TrendBy
from app.core.errors import PlanValidationError


def _issues(exc: PlanValidationError) -> str:
    return json.dumps({"ok": False, "error": exc.message, "issues": [i.model_dump() for i in exc.issues]})


def _op_payload(state: RunState, result: OpResult) -> str:
    flagged = sorted({flag for item in result.evidence for flag in item.flags})
    payload = {"evidence": evidence_table(result.evidence), "charts_total": len(state.charts)}
    if flagged:
        payload["flags_present"] = flagged
    return json.dumps(payload, ensure_ascii=False, default=str)


@function_tool(failure_error_function=None)
async def resolve_cohorts(ctx: RunContextWrapper[RunState], source: SourceId, cohorts: list[CohortSpec]) -> str:
    """Validate cohort definitions for one source and fetch their totals.

    Args:
        source: The source to use for the whole analysis.
        cohorts: One entry per group of titles to analyse.

    Returns labels, dataset IDs, title counts, coverage and warnings, or issues to fix.
    """
    try:
        outcome = await AnalysisExecutor(ctx.context).resolve_cohorts(source, cohorts)
    except PlanValidationError as exc:
        return _issues(exc)
    if not outcome.ok:
        return json.dumps({"ok": False, "issues": [i.model_dump() for i in outcome.issues]})
    return json.dumps({"ok": True, "cohorts": outcome.cohorts}, ensure_ascii=False, default=str)


@function_tool(failure_error_function=None)
async def compare_cohorts(ctx: RunContextWrapper[RunState], cohort_labels: list[str]) -> str:
    """Counts, mean, median and vote-weighted scores, ratings per title, and differences between cohorts.

    Args:
        cohort_labels: Labels of resolved cohorts; the first one is the reference for differences.
    """
    try:
        return _op_payload(ctx.context, await AnalysisExecutor(ctx.context).compare_cohorts(cohort_labels))
    except PlanValidationError as exc:
        return _issues(exc)


@function_tool(failure_error_function=None)
async def rating_distribution(ctx: RunContextWrapper[RunState], cohort_label: str) -> str:
    """Score distribution of one cohort: median, quartiles and share of titles scoring 8.0 or higher.

    Args:
        cohort_label: Label of a resolved cohort.
    """
    try:
        return _op_payload(ctx.context, await AnalysisExecutor(ctx.context).rating_distribution(cohort_label))
    except PlanValidationError as exc:
        return _issues(exc)


@function_tool(failure_error_function=None)
async def trend(ctx: RunContextWrapper[RunState], cohort_label: str, by: TrendBy) -> str:
    """Mean score and title counts of one cohort over time.

    Args:
        cohort_label: Label of a resolved cohort.
        by: Grouping: season (Bangumi), year, or decade (IMDb).
    """
    try:
        return _op_payload(ctx.context, await AnalysisExecutor(ctx.context).trend(cohort_label, by))
    except PlanValidationError as exc:
        return _issues(exc)


@function_tool(failure_error_function=None)
async def top_titles(ctx: RunContextWrapper[RunState], cohort_label: str, rank_by: RankBy, n: int) -> str:
    """Highest-ranked titles of one cohort by score or by number of ratings.

    Args:
        cohort_label: Label of a resolved cohort.
        rank_by: score or votes.
        n: Number of titles, 1-20.
    """
    try:
        return _op_payload(ctx.context, await AnalysisExecutor(ctx.context).top_titles(cohort_label, rank_by, n))
    except PlanValidationError as exc:
        return _issues(exc)


@function_tool(failure_error_function=None)
async def score_popularity_gap(ctx: RunContextWrapper[RunState], cohort_labels: list[str]) -> str:
    """Titles rated far above or below what their audience size suggests (z-score gap), per cohort.

    Args:
        cohort_labels: Labels of resolved cohorts; z-scores are computed over all of them together.
    """
    try:
        return _op_payload(ctx.context, await AnalysisExecutor(ctx.context).score_popularity_gap(cohort_labels))
    except PlanValidationError as exc:
        return _issues(exc)


RETRIEVAL_TOOLS = [resolve_cohorts]
EDA_TOOLS = [compare_cohorts, rating_distribution, trend, top_titles, score_popularity_gap]
