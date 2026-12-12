"""Agent outputs and the analysis run returned by the API.

Two groups of models live here:

* LLM-facing drafts (``*Draft``, ``*Report``, ``OrchestratorSummary``). Agents return these as
  typed outputs. They reference evidence and findings only by ID; IDs are assigned by code.
* API-facing results (``ValidatedFinding``, ``AnalysisRun`` ...). Their status fields are set
  by code from the numeric verifier and the critic, never by the generating agent.
"""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field, model_validator

from app.contracts.common import AnalysisPlan, ApiModel, CohortSpec, PlanIssue, SourceId
from app.contracts.evidence import ChartSpec, EvidenceItem, TableSpec
from app.contracts.sources import DatasetRef

# --------------------------------------------------------------------------------------
# LLM-facing outputs
# --------------------------------------------------------------------------------------


class RetrievalReport(BaseModel):
    cohort_labels: list[str] = Field(description="Labels of the cohorts that were resolved.")
    coverage_notes: list[str] = Field(
        description="Short notes on coverage, truncation or small samples. No interpretation."
    )


class FindingDraft(BaseModel):
    statement: str = Field(
        description="One observation. Use only numbers that appear in the cited evidence."
    )
    evidence_ids: list[str] = Field(description="IDs of the evidence items supporting it, e.g. E3.")


class EdaReport(BaseModel):
    findings: list[FindingDraft]
    notes: list[str] = Field(description="Caveats about the data, such as small samples.")


class HypothesisDraft(BaseModel):
    statement: str = Field(description="A testable explanation, phrased as a possibility.")
    rationale: str = Field(description="Why the findings make it worth testing.")
    supporting_finding_ids: list[str] = Field(description="Finding IDs such as F2.")
    test_suggestion: str = Field(description="Data or analysis that could confirm or reject it.")
    confidence: Literal["low", "medium"]


class HypothesisReport(BaseModel):
    hypotheses: list[HypothesisDraft]


class OrchestratorSummary(BaseModel):
    status: Literal["answered", "out_of_scope", "needs_clarification", "insufficient_data"]
    answer: str = Field(description="Two to four sentences. Numbers only from evidence.")
    selected_finding_ids: list[str]
    selected_hypothesis_ids: list[str]
    caveats: list[str]
    follow_up_questions: list[str]


class FindingReview(BaseModel):
    finding_id: str
    support: Literal["supported", "partially_supported", "unsupported"]
    reason: str


class HypothesisReview(BaseModel):
    hypothesis_id: str
    label: Literal["plausible_untested", "overreach", "contradicted_by_evidence"]
    reason: str


class CriticReport(BaseModel):
    verdict: Literal["pass", "revise"]
    summary: str
    finding_reviews: list[FindingReview]
    hypothesis_reviews: list[HypothesisReview]


class RetrievalRequest(BaseModel):
    """Arguments the orchestrator passes when delegating to the retrieval specialist."""

    request: str = Field(description="What data is needed to answer the user's question.")
    source: SourceId | None = Field(
        default=None, description="Preferred source if the user named one."
    )


class FocusRequest(BaseModel):
    """Arguments the orchestrator passes when delegating to the EDA or hypothesis specialist."""

    focus: str = Field(description="What the specialist should concentrate on.")


# --------------------------------------------------------------------------------------
# API-facing results
# --------------------------------------------------------------------------------------

NumericCheck = Literal["verified", "mismatch", "no_numbers", "uncited"]


class ValidatedFinding(ApiModel):
    finding_id: str
    statement: str
    evidence_ids: list[str]
    numeric_check: NumericCheck
    numeric_detail: str | None = None
    critic_support: Literal["supported", "partially_supported", "unsupported"] | None = None
    critic_reason: str | None = None
    status: Literal["evidence_backed", "flagged"]


class ValidatedHypothesis(ApiModel):
    hypothesis_id: str
    statement: str
    rationale: str
    supporting_finding_ids: list[str]
    test_suggestion: str
    confidence: Literal["low", "medium"]
    critic_label: Literal["plausible_untested", "overreach", "contradicted_by_evidence"] | None = None
    critic_reason: str | None = None
    status: Literal["exploratory", "flagged"]


class CriticSummary(ApiModel):
    verdict: Literal["pass", "revise"]
    summary: str
    model: str | None = Field(default=None, description="The model that actually produced this review.")


class StepEvent(ApiModel):
    seq: int
    name: str
    agent: str | None = None
    status: Literal["ok", "error", "skipped"]
    duration_ms: int
    detail: str | None = None


class ModelUse(ApiModel):
    agent: str = Field(description="Agent name, e.g. analysis_orchestrator, eda_specialist, critic.")
    model: str = Field(description="LiteLLM model string that served these calls.")
    calls: int
    fallback: bool = Field(
        default=False, description="True when the agent's configured model was rate limited and this fallback model served the calls."
    )


class RunUsage(ApiModel):
    llm_calls: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    total_ms: int = 0
    models: list[str] = Field(default_factory=list, description="Distinct models that served calls in this run.")
    by_agent: list[ModelUse] = Field(default_factory=list, description="Which model served each agent's calls.")


class ErrorInfo(ApiModel):
    code: str
    message: str
    retryable: bool = False
    issues: list[PlanIssue] = Field(default_factory=list)


RunStatus = Literal[
    "completed", "insufficient_data", "out_of_scope", "needs_clarification", "failed"
]


class AnalysisRun(ApiModel):
    run_id: str
    created_at: datetime
    mode: Literal["agent", "deterministic"]
    status: RunStatus
    question: str | None = None
    plan: AnalysisPlan | None = None
    cohorts: list[CohortSpec] = Field(default_factory=list, description="Cohorts the run resolved, with their labels.")
    source: SourceId | None = None
    backend: str | None = None
    data_as_of: str | None = None
    answer: str
    answer_numeric_check: Literal["verified", "mismatch", "no_numbers"] | None = None
    findings: list[ValidatedFinding] = Field(default_factory=list)
    flagged_findings: list[ValidatedFinding] = Field(default_factory=list)
    hypotheses: list[ValidatedHypothesis] = Field(default_factory=list)
    caveats: list[str] = Field(default_factory=list)
    follow_up_questions: list[str] = Field(default_factory=list)
    evidence: list[EvidenceItem] = Field(default_factory=list)
    datasets: list[DatasetRef] = Field(default_factory=list)
    charts: list[ChartSpec] = Field(default_factory=list)
    tables: list[TableSpec] = Field(default_factory=list)
    critic: CriticSummary | None = None
    steps: list[StepEvent] = Field(default_factory=list)
    usage: RunUsage = Field(default_factory=RunUsage)
    error: ErrorInfo | None = None


class ProgressEvent(ApiModel):
    """One line of the POST /api/v2/analyses/stream response (NDJSON)."""

    type: Literal["started", "step", "run", "error"]
    name: str | None = Field(default=None, description="started: the step that began.")
    agent: str | None = None
    step: StepEvent | None = Field(default=None, description="step: a step that finished, as it appears in the run.")
    run: AnalysisRun | None = Field(default=None, description="run: the finished run; always the last line on success.")
    error: ErrorInfo | None = Field(default=None, description="error: why the run failed; always the last line on failure.")
    http_status: int | None = Field(default=None, description="error: the status the non-streaming endpoint would return.")


class AnalyzeRequest(BaseModel):
    mode: Literal["agent", "deterministic"] = "agent"
    question: str | None = Field(default=None, max_length=500)
    source: SourceId | None = None
    plan: AnalysisPlan | None = None

    @model_validator(mode="after")
    def _check_mode_inputs(self) -> AnalyzeRequest:
        if self.mode == "agent" and not (self.question and self.question.strip()):
            raise ValueError("Agent mode needs a question.")
        if self.mode == "deterministic" and self.plan is None:
            raise ValueError("Deterministic mode needs a plan.")
        return self
