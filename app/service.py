"""Entry point for one analysis request, in either mode."""

from __future__ import annotations

import uuid
from collections.abc import Callable

from app.agents.service import run_agent_analysis
from app.analysis.assemble import check_findings, finalize
from app.analysis.executor import AnalysisExecutor
from app.analysis.state import RunState
from app.contracts.report import AnalysisRun, AnalyzeRequest, ProgressEvent
from app.core.config import Settings
from app.sources.registry import SourceRegistry

DETERMINISTIC_NOTE = (
    "Deterministic mode: findings are generated from templates over the computed evidence; no language model "
    "or critic is involved, and no hypotheses are proposed."
)


def new_run_id() -> str:
    return uuid.uuid4().hex[:16]


async def analyze(
    request: AnalyzeRequest,
    *,
    registry: SourceRegistry,
    settings: Settings,
    model_overrides: dict | None = None,
    on_event: Callable[[ProgressEvent], None] | None = None,
    review: bool = True,
) -> AnalysisRun:
    """Run one analysis. on_event receives a ProgressEvent when a step starts or finishes.

    review=False skips the critic in agent mode. The API never sets it; the evaluation's
    "multi-agent without critic" configuration does.
    """
    run_id = new_run_id()
    state = RunState(registry, settings, question=request.question, on_event=on_event)

    if request.mode == "deterministic":
        assert request.plan is not None
        templates = await AnalysisExecutor(state).execute_plan(request.plan)
        for draft in templates:
            state.add_finding(draft)
        return finalize(
            state,
            run_id=run_id,
            mode="deterministic",
            status="completed",
            answer=None,
            selected_finding_ids=list(state.findings),
            selected_hypothesis_ids=[],
            caveats=[DETERMINISTIC_NOTE],
            follow_up_questions=[],
            checks=check_findings(state),
            critic=None,
            critic_model=None,
            critic_ran=False,
        )

    available = [caps for caps in await registry.capabilities() if caps.available]
    if request.source:
        available = [caps for caps in available if caps.source == request.source] or available
    state.available_sources = available  # type: ignore[attr-defined]
    assert request.question is not None
    return await run_agent_analysis(state, request.question.strip(), request.source, run_id, model_overrides=model_overrides,
                                    review=review)
