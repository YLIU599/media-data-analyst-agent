"""Turn a finished RunState into an AnalysisRun.

Status rules (all code, no model judgement):

* a finding is ``evidence_backed`` only if the numeric check is verified (or it has no
  numbers) AND the critic marked it supported or partially supported; otherwise it moves
  to ``flagged_findings`` with the reason. Without a critic, the numeric check alone
  decides and a caveat says so; a missing critic never counts as a pass;
* hypotheses are always ``exploratory``; the critic can only push them to ``flagged``;
* the summary answer is checked like a finding; if it fails, a summary built from the
  verified findings replaces it.
"""

from __future__ import annotations

from datetime import datetime, timezone

from app.agents.verifier import VerifierResult, verify_statement
from app.analysis.state import RunState
from app.contracts.report import (
    AnalysisRun,
    CriticReport,
    CriticSummary,
    ErrorInfo,
    ModelUse,
    RunStatus,
    RunUsage,
    ValidatedFinding,
    ValidatedHypothesis,
)


def check_findings(state: RunState) -> dict[str, VerifierResult]:
    evidence = state.evidence_by_id()
    extra = [float(state.top_n), float(len(state.cohorts))]
    return {
        fid: verify_statement(f.statement, f.evidence_ids, evidence, extra_allowed=extra)
        for fid, f in state.findings.items()
    }


def _validated_findings(
    state: RunState, checks: dict[str, VerifierResult], critic: CriticReport | None, order: list[str]
) -> tuple[list[ValidatedFinding], list[ValidatedFinding]]:
    reviews = {r.finding_id: r for r in (critic.finding_reviews if critic else [])}
    ordered = [fid for fid in order if fid in state.findings] + [fid for fid in state.findings if fid not in order]
    backed, flagged = [], []
    for fid in ordered:
        draft = state.findings[fid]
        check = checks[fid]
        review = reviews.get(fid)
        numeric_ok = check.status in ("verified", "no_numbers")
        if critic is None:
            critic_ok = True
        else:
            critic_ok = review is not None and review.support in ("supported", "partially_supported")
        finding = ValidatedFinding(
            finding_id=fid,
            statement=draft.statement,
            evidence_ids=draft.evidence_ids,
            numeric_check=check.status,  # type: ignore[arg-type]
            numeric_detail=check.detail,
            critic_support=review.support if review else None,
            critic_reason=review.reason if review else ("Not reviewed by the critic." if critic else None),
            status="evidence_backed" if numeric_ok and critic_ok else "flagged",
        )
        (backed if finding.status == "evidence_backed" else flagged).append(finding)
    return backed, flagged


def _validated_hypotheses(state: RunState, critic: CriticReport | None, selected: list[str]) -> list[ValidatedHypothesis]:
    reviews = {r.hypothesis_id: r for r in (critic.hypothesis_reviews if critic else [])}
    ids = [hid for hid in selected if hid in state.hypotheses] or list(state.hypotheses)
    out = []
    for hid in ids:
        draft = state.hypotheses[hid]
        review = reviews.get(hid)
        flagged = review is not None and review.label in ("overreach", "contradicted_by_evidence")
        out.append(
            ValidatedHypothesis(
                hypothesis_id=hid,
                statement=draft.statement,
                rationale=draft.rationale,
                supporting_finding_ids=draft.supporting_finding_ids,
                test_suggestion=draft.test_suggestion,
                confidence=draft.confidence,
                critic_label=review.label if review else None,
                critic_reason=review.reason if review else None,
                status="flagged" if flagged else "exploratory",
            )
        )
    return out


def _fallback_answer(findings: list[ValidatedFinding]) -> str:
    if not findings:
        return "No evidence-backed findings were produced for this question."
    return " ".join(f.statement for f in findings[:2])


def finalize(
    state: RunState,
    *,
    run_id: str,
    mode: str,
    status: RunStatus,
    answer: str | None,
    selected_finding_ids: list[str],
    selected_hypothesis_ids: list[str],
    caveats: list[str],
    follow_up_questions: list[str],
    checks: dict[str, VerifierResult],
    critic: CriticReport | None,
    critic_model: str | None,
    critic_ran: bool,
    error: ErrorInfo | None = None,
) -> AnalysisRun:
    findings, flagged = _validated_findings(state, checks, critic, selected_finding_ids)
    hypotheses = _validated_hypotheses(state, critic, selected_hypothesis_ids)
    caveats = list(caveats)
    for warning in state.warnings:
        if warning not in caveats:
            caveats.append(warning)
    if critic_ran and critic is None:
        caveats.append("The critic check was unavailable for this run; findings were checked for numeric accuracy only.")
    if status == "completed" and not state.evidence:
        status = "insufficient_data"

    answer_check = None
    final_answer = answer or ""
    if final_answer and status == "completed":
        evidence = state.evidence_by_id()
        cited = sorted({eid for f in findings for eid in f.evidence_ids}) or list(evidence)
        result = verify_statement(
            final_answer, cited, evidence, extra_allowed=[float(state.top_n), float(len(state.cohorts))], require_citation=False
        )
        answer_check = "mismatch" if result.status == "mismatch" else ("no_numbers" if result.status == "no_numbers" else "verified")
        if result.status == "mismatch":
            caveats.append("The generated summary contained a number not found in the evidence; it was replaced by the verified findings.")
            final_answer = _fallback_answer(findings)
            answer_check = "verified"
    if not final_answer:
        final_answer = _fallback_answer(findings)

    caps = state.caps
    return AnalysisRun(
        run_id=run_id,
        created_at=datetime.now(timezone.utc),
        mode=mode,  # type: ignore[arg-type]
        status=status,
        question=state.question,
        plan=state.plan,
        cohorts=list(state.cohorts.values()),
        source=state.source.id if state.source else None,
        backend=caps.backend if caps else None,
        data_as_of=caps.data_as_of if caps else None,
        answer=final_answer,
        answer_numeric_check=answer_check,  # type: ignore[arg-type]
        findings=findings,
        flagged_findings=flagged,
        hypotheses=hypotheses,
        caveats=caveats,
        follow_up_questions=follow_up_questions[:3],
        evidence=state.evidence,
        datasets=state.datasets,
        charts=state.charts,
        tables=state.tables,
        critic=CriticSummary(verdict=critic.verdict, summary=critic.summary,
                             model=state.usage.last_model.get("critic", critic_model)) if critic else None,
        steps=state.steps,
        usage=RunUsage(
            llm_calls=state.usage.llm_calls,
            input_tokens=state.usage.input_tokens,
            output_tokens=state.usage.output_tokens,
            total_ms=state.elapsed_ms(),
            models=state.usage.models,
            by_agent=[ModelUse(agent=agent, model=model, calls=calls, fallback=fallback)
                      for (agent, model, fallback), calls in state.usage.served.items()],
        ),
        error=error,
    )
