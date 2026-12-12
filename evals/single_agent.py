"""Single-agent baseline for the configuration comparison. Evals only; the app never uses it.

One agent gets the retrieval and analysis tools and returns findings, hypotheses and the answer
in one typed output. That output then goes through the same numeric verifier, the same critic
and the same assembly code as a multi-agent run, so the comparison changes only the agent
topology. The agent uses the specialist model, which is the same model the multi-agent
configuration uses for the orchestrator and specialists.
"""

from __future__ import annotations

import asyncio
import json
import time
from typing import Literal

from agents import Agent, ModelSettings, RunContextWrapper, Runner
from pydantic import BaseModel, Field

from app.agents import prompts
from app.agents.models import RoutedModel, litellm_model, model_for
from app.agents.service import STATUS_MAP, AgentSet, RunTelemetry, _typed
from app.agents.tools import EDA_TOOLS, RETRIEVAL_TOOLS
from app.analysis.assemble import check_findings, finalize
from app.analysis.state import RunState
from app.contracts.report import AnalysisRun, AnalyzeRequest, CriticReport, FindingDraft, HypothesisDraft, StepEvent
from app.core.config import Settings
from app.service import new_run_id
from app.sources.registry import SourceRegistry


class SingleAgentReport(BaseModel):
    status: Literal["answered", "out_of_scope", "needs_clarification", "insufficient_data"]
    findings: list[FindingDraft] = Field(description="Observations. They are numbered F1, F2, ... in list order.")
    hypotheses: list[HypothesisDraft] = Field(
        description="Explanations worth testing, numbered H1, H2, ... in list order; cite findings as F1, F2, ..."
    )
    answer: str = Field(description="Two to four sentences. Numbers only from the selected findings.")
    selected_finding_ids: list[str]
    selected_hypothesis_ids: list[str]
    caveats: list[str]
    follow_up_questions: list[str]


SINGLE_RULES = f"""\
You are a data analyst for media rating platforms. You work alone: you define the cohorts, run the
analyses, propose hypotheses and write the answer. Code computes every number.

Decide scope first:
- Questions about anything other than ratings, popularity, titles or groups of titles covered by the
  sources below are out of scope: return status "out_of_scope" without calling tools.
- If a question cannot be answered without a choice you cannot reasonably default (for example no
  usable time period at all), return "needs_clarification" with one specific question in
  follow_up_questions.
- One analysis uses one source. Never compare Bangumi numbers with IMDb numbers.

Otherwise work in this order, following the rules for each step below:
1. Resolve cohorts with resolve_cohorts.
2. Run the analysis tools and write findings.
3. Propose hypotheses for the findings (none if the findings are too thin).
4. Return status "answered" (or "insufficient_data" when the cohorts are empty or too small), the
   findings, the hypotheses, an answer of two to four plain sentences that uses only numbers from the
   findings you select, the selected finding and hypothesis IDs, caveats about data limitations, and
   up to three follow-up questions about the same source.

Step 1 rules:
{prompts.RETRIEVAL_RULES}
Step 2 rules:
{prompts.EDA_RULES}
Step 3 rules:
{prompts.HYPOTHESIS_RULES}"""


def single_instructions(ctx: RunContextWrapper[RunState], agent: Agent) -> str:
    state = ctx.context
    cohorts = [
        {"label": label, "spec": spec.model_dump(exclude_none=True, exclude_defaults=True)}
        for label, spec in state.cohorts.items()
    ]
    return (
        f"{SINGLE_RULES}\nSources and their capabilities:\n{prompts._sources_json(state, full=True)}\n"
        f"Resolved cohorts so far: {json.dumps(cohorts, ensure_ascii=False)}\nDefault top_n: {state.top_n}"
    )


async def run_single_agent(state: RunState, question: str, run_id: str, *, review: bool = True) -> AnalysisRun:
    settings = state.settings
    telemetry = RunTelemetry()
    critic_agent = AgentSet(state, telemetry).critic
    analyst = Agent[RunState](
        name="single_agent",
        instructions=single_instructions,
        model=RoutedModel("single_agent", model_for(settings, "specialist"), state.usage,
                          fallback=litellm_model(settings, settings.model_fallback) if settings.model_fallback else None),
        tools=RETRIEVAL_TOOLS + EDA_TOOLS,
        output_type=SingleAgentReport,
        model_settings=ModelSettings(extra_args={"num_retries": settings.llm_num_retries}),
    )
    started = time.perf_counter()
    budget = max(30.0, settings.agent_timeout_seconds - settings.critic_reserve_seconds)
    result = await asyncio.wait_for(
        Runner.run(analyst, question, context=state, max_turns=14, hooks=telemetry), timeout=budget
    )
    report: SingleAgentReport = _typed(result, SingleAgentReport)
    state.steps.append(StepEvent(seq=len(state.steps) + 1, name="single agent", agent="single_agent", status="ok",
                                 duration_ms=int((time.perf_counter() - started) * 1000)))

    finding_ids = {f"F{i}": state.add_finding(d) for i, d in enumerate(report.findings, 1)}
    hypothesis_ids = {}
    for i, draft in enumerate(report.hypotheses, 1):
        cited = [finding_ids.get(x, x) for x in draft.supporting_finding_ids]
        hypothesis_ids[f"H{i}"] = state.add_hypothesis(draft.model_copy(update={"supporting_finding_ids": cited}))

    checks = check_findings(state)
    critic: CriticReport | None = None
    critic_ran = False
    if review and (state.findings or state.hypotheses):
        critic_ran = True
        numeric = {fid: check.status for fid, check in checks.items()}
        try:
            remaining = max(10.0, settings.agent_timeout_seconds - (time.perf_counter() - started))
            with state.step("critic", agent="critic"):
                reviewed = await asyncio.wait_for(
                    Runner.run(critic_agent, prompts.critic_input(state, numeric), context=state, max_turns=2, hooks=telemetry),
                    timeout=remaining,
                )
                critic = _typed(reviewed, CriticReport)
        except Exception:  # same rule as the app: a failed critic is reported, never a pass
            critic = None

    return finalize(
        state,
        run_id=run_id,
        mode="agent",
        status=STATUS_MAP[report.status],  # type: ignore[arg-type]
        answer=report.answer,
        selected_finding_ids=[finding_ids.get(x, x) for x in report.selected_finding_ids],
        selected_hypothesis_ids=[hypothesis_ids.get(x, x) for x in report.selected_hypothesis_ids],
        caveats=report.caveats,
        follow_up_questions=report.follow_up_questions,
        checks=checks,
        critic=critic,
        critic_model=settings.model_for("critic"),
        critic_ran=critic_ran,
    )


async def analyze_single_agent(request: AnalyzeRequest, *, registry: SourceRegistry, settings: Settings,
                               review: bool = True) -> AnalysisRun:
    """Same setup as app.service.analyze in agent mode, with the single agent instead of the orchestrator."""
    state = RunState(registry, settings, question=request.question)
    available = [caps for caps in await registry.capabilities() if caps.available]
    if request.source:
        available = [caps for caps in available if caps.source == request.source] or available
    state.available_sources = available  # type: ignore[attr-defined]
    assert request.question is not None
    return await asyncio.wait_for(
        run_single_agent(state, request.question.strip(), new_run_id(), review=review), timeout=settings.agent_timeout_seconds + 20
    )
