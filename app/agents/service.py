"""Agent-mode analysis: orchestrator with specialists as tools, then code checks and a critic.

Flow (see docs/agent-design.md):

1. The orchestrator (OpenAI Agents SDK) decides scope and calls the retrieval, EDA and
   hypothesis specialists, each exposed as a tool with a typed output.
2. Code assigns IDs to findings and hypotheses as the specialists return them.
3. If findings exist but the orchestrator skipped the hypothesis step, code runs it.
4. The numeric verifier checks every finding against its cited evidence.
5. Code (not the orchestrator) runs the critic on the draft, the evidence table and the
   verifier results; the critic labels claims but never rewrites them.
"""

from __future__ import annotations

import asyncio
import json
import logging
import time
from typing import Any

from agents import Agent, ModelSettings, RunContextWrapper, RunHooks, Runner
from agents.exceptions import AgentsException, MaxTurnsExceeded, ModelBehaviorError

from app.agents import prompts
from app.agents.models import RoutedModel, litellm_model, model_for
from app.agents.tools import EDA_TOOLS, RETRIEVAL_TOOLS
from app.analysis.assemble import check_findings, finalize
from app.analysis.state import RunState
from app.contracts.report import (
    AnalysisRun,
    CriticReport,
    EdaReport,
    FocusRequest,
    HypothesisReport,
    OrchestratorSummary,
    RetrievalReport,
    RetrievalRequest,
    StepEvent,
)
from app.core.errors import AppError, LlmUnavailable

logger = logging.getLogger(__name__)

STATUS_MAP = {
    "answered": "completed",
    "insufficient_data": "insufficient_data",
    "out_of_scope": "out_of_scope",
    "needs_clarification": "needs_clarification",
}


class RunTelemetry(RunHooks[RunState]):
    """Counts LLM calls and tokens across nested runs and records specialist steps.

    Which model served each call is recorded by RoutedModel, not here.
    """

    def __init__(self) -> None:
        self._tool_started: dict[str, float] = {}

    async def on_llm_end(self, context: RunContextWrapper[RunState], agent: Agent, response: Any) -> None:
        state = context.context
        state.usage.llm_calls += 1
        usage = getattr(response, "usage", None)
        if usage is not None:
            state.usage.input_tokens += int(getattr(usage, "input_tokens", 0) or 0)
            state.usage.output_tokens += int(getattr(usage, "output_tokens", 0) or 0)

    async def on_tool_start(self, context: RunContextWrapper[RunState], agent: Agent, tool: Any) -> None:
        if tool.name.startswith("run_"):
            self._tool_started[getattr(context, "tool_call_id", None) or tool.name] = time.perf_counter()
            specialist = tool.name.removeprefix("run_")
            context.context.step_started(specialist.replace("_", " "), specialist)

    async def on_tool_end(self, context: RunContextWrapper[RunState], agent: Agent, tool: Any, result: str) -> None:
        if not tool.name.startswith("run_"):
            return
        started = self._tool_started.pop(getattr(context, "tool_call_id", None) or tool.name, time.perf_counter())
        state = context.context
        # The hook's `agent` is the caller (the orchestrator); the specialist is named by the tool.
        specialist = tool.name.removeprefix("run_")
        state.steps.append(
            StepEvent(
                seq=len(state.steps) + 1,
                name=specialist.replace("_", " "),
                agent=specialist,
                status="ok",
                duration_ms=int((time.perf_counter() - started) * 1000),
            )
        )


# ---------------------------------------------------------------------------- extractors
def _typed(result: Any, cls: type) -> Any:
    output = result.final_output
    if not isinstance(output, cls):
        raise ModelBehaviorError(f"Expected {cls.__name__}, got {type(output).__name__}")
    return output


async def _retrieval_output(result: Any) -> str:
    state: RunState = result.context_wrapper.context
    report: RetrievalReport = _typed(result, RetrievalReport)
    state.retrieval_report = report
    state.delegations.append("retrieval")
    cohorts = []
    for label in state.cohorts:
        cached = state.cached(("stats", label))
        n_titles = cached[0].stats.n_titles if cached else None
        cohorts.append({"label": label, "n_titles": n_titles})
    return json.dumps(
        {"source": state.source.id if state.source else None, "cohorts": cohorts, "coverage_notes": report.coverage_notes},
        ensure_ascii=False,
    )


async def _eda_output(result: Any) -> str:
    state: RunState = result.context_wrapper.context
    report: EdaReport = _typed(result, EdaReport)
    state.delegations.append("eda")
    findings = []
    for draft in report.findings:
        fid = state.add_finding(draft)
        findings.append({"id": fid, "statement": draft.statement, "evidence_ids": draft.evidence_ids})
    # EDA notes go to the orchestrator, which decides the caveats; they are not copied into the
    # data warnings to avoid near-duplicate caveats.
    return json.dumps({"findings": findings, "notes": report.notes}, ensure_ascii=False)


def _add_hypotheses(state: RunState, report: HypothesisReport) -> list[dict[str, Any]]:
    added = []
    for draft in report.hypotheses:
        hid = state.add_hypothesis(draft)
        added.append({"id": hid, "statement": draft.statement, "supporting_finding_ids": draft.supporting_finding_ids})
    return added


async def _hypothesis_output(result: Any) -> str:
    state: RunState = result.context_wrapper.context
    report: HypothesisReport = _typed(result, HypothesisReport)
    state.delegations.append("hypothesis")
    return json.dumps({"hypotheses": _add_hypotheses(state, report)}, ensure_ascii=False)


def _retrieval_input(options: dict[str, Any]) -> str:
    params = options.get("params") or {}
    return f"Data request: {params.get('request', '')}\nPreferred source: {params.get('source') or 'not specified'}"


def _focus_input(options: dict[str, Any]) -> str:
    params = options.get("params") or {}
    return f"Focus: {params.get('focus', '')}"


# ---------------------------------------------------------------------------- agents
class AgentSet:
    """The five agents of one run. ``overrides`` maps an agent name to a Model (used by tests)."""

    def __init__(self, state: RunState, telemetry: RunTelemetry, overrides: dict[str, Any] | None = None) -> None:
        settings = state.settings
        overrides = overrides or {}
        # Retries with backoff on provider errors such as HTTP 429 (quota), passed through to LiteLLM.
        retrying = ModelSettings(extra_args={"num_retries": settings.llm_num_retries})

        fallback = litellm_model(settings, settings.model_fallback) if settings.model_fallback else None

        def pick(name: str, role: str) -> Any:
            primary = overrides.get(name) or model_for(settings, role)  # type: ignore[arg-type]
            return RoutedModel(name, primary, state.usage, fallback=overrides.get("fallback", fallback))
        self.retrieval = Agent[RunState](
            name="retrieval_specialist",
            instructions=prompts.retrieval_instructions,
            model=pick("retrieval_specialist", "specialist"),
            tools=RETRIEVAL_TOOLS,
            output_type=RetrievalReport,
            model_settings=retrying,
        )
        self.eda = Agent[RunState](
            name="eda_specialist",
            instructions=prompts.eda_instructions,
            model=pick("eda_specialist", "specialist"),
            tools=EDA_TOOLS,
            output_type=EdaReport,
            model_settings=retrying,
        )
        self.hypothesis = Agent[RunState](
            name="hypothesis_specialist",
            instructions=prompts.hypothesis_instructions,
            model=pick("hypothesis_specialist", "specialist"),
            output_type=HypothesisReport,
            model_settings=retrying,
        )
        self.critic = Agent[RunState](
            name="critic",
            instructions=prompts.CRITIC_RULES,
            model=pick("critic", "critic"),
            output_type=CriticReport,
            model_settings=ModelSettings(temperature=0.0, extra_args={"num_retries": settings.llm_num_retries}),
        )
        self.orchestrator = Agent[RunState](
            name="analysis_orchestrator",
            instructions=prompts.orchestrator_instructions,
            model=pick("analysis_orchestrator", "orchestrator"),
            output_type=OrchestratorSummary,
            model_settings=retrying,
            tools=[
                self.retrieval.as_tool(
                    tool_name="run_retrieval_specialist",
                    tool_description="Resolve the cohorts needed for the question and report coverage. Call first.",
                    parameters=RetrievalRequest,
                    input_builder=_retrieval_input,
                    custom_output_extractor=_retrieval_output,
                    failure_error_function=None,
                    max_turns=4,
                    hooks=telemetry,
                ),
                self.eda.as_tool(
                    tool_name="run_eda_specialist",
                    tool_description="Run analyses on the resolved cohorts; returns findings with IDs. Call second.",
                    parameters=FocusRequest,
                    input_builder=_focus_input,
                    custom_output_extractor=_eda_output,
                    failure_error_function=None,
                    max_turns=6,
                    hooks=telemetry,
                ),
                self.hypothesis.as_tool(
                    tool_name="run_hypothesis_specialist",
                    tool_description="Propose testable hypotheses for the findings; returns IDs. Call third.",
                    parameters=FocusRequest,
                    input_builder=_focus_input,
                    custom_output_extractor=_hypothesis_output,
                    failure_error_function=None,
                    max_turns=2,
                    hooks=telemetry,
                ),
            ],
        )


def _app_error(exc: BaseException) -> AppError | None:
    seen = set()
    current: BaseException | None = exc
    while current is not None and id(current) not in seen:
        if isinstance(current, AppError):
            return current
        seen.add(id(current))
        current = current.__cause__ or current.__context__
    return None


async def _run_agents(
    state: RunState, question: str, source_hint: str | None, run_id: str, overrides: dict[str, Any] | None, review: bool = True
) -> AnalysisRun:
    telemetry = RunTelemetry()
    agents = AgentSet(state, telemetry, overrides)
    prompt = question if not source_hint else f"{question}\n(The user selected the source: {source_hint})"

    settings = state.settings
    started = time.perf_counter()
    state.step_started("orchestrator", "analysis_orchestrator")
    orchestrator_budget = max(30.0, settings.agent_timeout_seconds - settings.critic_reserve_seconds)
    result = await asyncio.wait_for(
        Runner.run(agents.orchestrator, prompt, context=state, max_turns=10, hooks=telemetry), timeout=orchestrator_budget
    )
    summary: OrchestratorSummary = _typed(result, OrchestratorSummary)
    state.orchestrator_summary = summary
    state.steps.append(
        StepEvent(seq=len(state.steps) + 1, name="orchestrator", agent="analysis_orchestrator", status="ok",
                  duration_ms=int((time.perf_counter() - started) * 1000))
    )

    if summary.status == "answered" and state.findings and "hypothesis" not in state.delegations:
        with state.step("hypothesis specialist (run by code)", agent="hypothesis_specialist"):
            extra = await Runner.run(agents.hypothesis, "Propose hypotheses for the findings.", context=state, max_turns=2, hooks=telemetry)
            _add_hypotheses(state, _typed(extra, HypothesisReport))

    checks = check_findings(state)
    critic: CriticReport | None = None
    critic_ran = False
    if review and (state.findings or state.hypotheses):
        critic_ran = True
        numeric = {fid: check.status for fid, check in checks.items()}
        try:
            # Whatever time is left goes to the critic. If it runs out, the run is still returned and the
            # findings are judged on the numeric check alone, with a caveat; it never counts as a pass.
            remaining = max(10.0, settings.agent_timeout_seconds - (time.perf_counter() - started))
            with state.step("critic", agent="critic"):
                reviewed = await asyncio.wait_for(
                    Runner.run(agents.critic, prompts.critic_input(state, numeric), context=state, max_turns=2, hooks=telemetry),
                    timeout=remaining,
                )
                critic = _typed(reviewed, CriticReport)
        except Exception as exc:  # the critic is best-effort; a failure is reported, never treated as a pass
            logger.warning("Critic failed: %r", exc)

    return finalize(
        state,
        run_id=run_id,
        mode="agent",
        status=STATUS_MAP[summary.status],  # type: ignore[arg-type]
        answer=summary.answer,
        selected_finding_ids=summary.selected_finding_ids,
        selected_hypothesis_ids=summary.selected_hypothesis_ids,
        caveats=summary.caveats,
        follow_up_questions=summary.follow_up_questions,
        checks=checks,
        critic=critic,
        critic_model=state.settings.model_for("critic"),
        critic_ran=critic_ran,
    )


def _log_failure(state: RunState, run_id: str, exc: BaseException) -> None:
    """Server-side diagnostics only; clients get a typed error without internals."""
    steps = ", ".join(f"{s.name}:{s.status}:{s.duration_ms}ms" for s in state.steps) or "none"
    logger.warning("Agent run %s failed after %d ms (%d LLM calls). Steps: %s. Error: %r",
                   run_id, state.elapsed_ms(), state.usage.llm_calls, steps, exc)


async def run_agent_analysis(
    state: RunState, question: str, source_hint: str | None, run_id: str, *, model_overrides: dict[str, Any] | None = None,
    review: bool = True,
) -> AnalysisRun:
    """review=False skips the critic; only the evaluation's "no critic" configuration uses it."""
    try:
        return await _run_with_timeout(state, question, source_hint, run_id, model_overrides, review)
    except Exception as exc:
        _log_failure(state, run_id, exc.__cause__ or exc)
        raise


async def _run_with_timeout(
    state: RunState, question: str, source_hint: str | None, run_id: str, model_overrides: dict[str, Any] | None, review: bool
) -> AnalysisRun:
    try:
        return await asyncio.wait_for(
            # Stage budgets inside _run_agents normally end the run first; this is a backstop.
            _run_agents(state, question, source_hint, run_id, model_overrides, review), timeout=state.settings.agent_timeout_seconds + 20
        )
    except TimeoutError as exc:
        raise LlmUnavailable(f"The agent run exceeded {state.settings.agent_timeout_seconds:.0f}s.") from exc
    except AppError:
        raise
    except (MaxTurnsExceeded, ModelBehaviorError) as exc:
        if (app_error := _app_error(exc)) is not None:
            raise app_error from exc
        raise LlmUnavailable(f"The model did not complete the workflow ({type(exc).__name__}).") from exc
    except AgentsException as exc:
        if (app_error := _app_error(exc)) is not None:
            raise app_error from exc
        if "RateLimitError" in repr(exc):
            raise LlmUnavailable("The model provider is rate limiting requests; try again in a minute or use deterministic mode.") from exc
        raise LlmUnavailable(f"Agent workflow failed ({type(exc).__name__}).") from exc
    except Exception as exc:
        if (app_error := _app_error(exc)) is not None:
            raise app_error from exc
        logger.exception("Agent run failed")
        raise LlmUnavailable(f"The language model call failed ({type(exc).__name__}).") from exc
