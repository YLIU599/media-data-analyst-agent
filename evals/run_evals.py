"""Evaluate agent mode against the real model.

    uv run python evals/run_evals.py                      # all cases, 3 in parallel
    uv run python evals/run_evals.py --only bgm-gap --concurrency 1
    uv run python evals/run_evals.py --skip-probe          # skip the critic sensitivity probe
    uv run python evals/run_evals.py --config single_critic --concurrency 2

Configurations (same questions, same models, same checks; only the topology or the critic changes):

* multi_critic     the app: orchestrator and three specialists, then the numeric verifier and the critic
* single_critic    one agent with all retrieval and analysis tools (evals/single_agent.py), same verifier and critic
* multi_no_critic  the app without the critic; findings rest on the numeric verifier alone

Metrics (all computed from the returned AnalysisRun, nothing self-reported by the model):

* status_ok         run status matches the expectation
* plan_ok           expected operations produced evidence and expected cohorts were resolved
* numbers_verified  share of findings whose numbers all match their cited evidence
* evidence_backed   share of findings that passed both the numeric check and the critic
* latency, model calls, tokens

The critic probe takes completed runs, injects (a) a finding with one wrong number and
(b) a finding that states a cause, and records whether the verifier and the critic catch them.

Results go to evals/results/<UTC time>_<config>_<model>.json (.md) and evals/results/latest.md. The JSON
also stores each run's question, answer, shown findings, caveats and evidence for evals/grade_answers.py.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import re
import statistics
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from agents import Runner  # noqa: E402

from app.agents import prompts  # noqa: E402
from app.agents.service import AgentSet, RunTelemetry  # noqa: E402
from app.agents.verifier import verify_statement  # noqa: E402
from app.analysis.state import RunState  # noqa: E402
from app.contracts.report import AnalysisRun, AnalyzeRequest, CriticReport, FindingDraft  # noqa: E402
from app.core.config import get_settings  # noqa: E402
from app.core.errors import AppError  # noqa: E402
from app.service import analyze  # noqa: E402
from app.sources.registry import build_registry  # noqa: E402
from evals.single_agent import analyze_single_agent  # noqa: E402

RESULTS = ROOT / "evals" / "results"
CONFIGS = ("multi_critic", "single_critic", "multi_no_critic")


def _ops(run: AnalysisRun) -> set[str]:
    return {e.op for e in run.evidence}


def _labels(run: AnalysisRun) -> set[str]:
    """Display labels plus a canonical description of each resolved cohort spec.

    Models may name cohorts freely ("Summer 2025"), so the plan check matches the structured
    spec (season, years, title types, genres), not only the display label.
    """
    out = {d.cohort_label for d in run.datasets}
    for c in run.cohorts:
        parts = [c.label or ""]
        if c.season:
            parts.append(f"{c.season.year}-{c.season.season}")
        if c.year_from is not None or c.year_to is not None:
            parts.append(f"{c.year_from}-{c.year_to}")
        parts += c.title_types + c.genres
        out.add(" ".join(p for p in parts if p))
    return out


def score_case(case: dict, run: AnalysisRun | None, error: str | None) -> dict:
    expect = case.get("expect", {})
    out: dict = {"id": case["id"], "question": case["question"], "error": error}
    if run is None:
        out.update(status=None, status_ok=False, plan_ok=False)
        return out
    allowed = expect.get("status_any") or [expect.get("status")]
    findings = run.findings + run.flagged_findings
    out.update(
        status=run.status,
        source=run.source,
        backend=run.backend,
        status_ok=run.status in allowed,
        ops=sorted(_ops(run)),
        cohorts=sorted(_labels(run)),
        n_findings=len(findings),
        n_evidence_backed=len(run.findings),
        n_flagged=len(run.flagged_findings),
        n_numbers_verified=sum(1 for f in findings if f.numeric_check in ("verified", "no_numbers")),
        n_hypotheses=len(run.hypotheses),
        n_hypotheses_flagged=sum(1 for h in run.hypotheses if h.status == "flagged"),
        critic_verdict=run.critic.verdict if run.critic else None,
        answer_check=run.answer_numeric_check,
        total_s=round(run.usage.total_ms / 1000, 1),
        llm_calls=run.usage.llm_calls,
        input_tokens=run.usage.input_tokens,
        output_tokens=run.usage.output_tokens,
        models_served=[u.model_dump() for u in run.usage.by_agent],
        fallback_calls=sum(u.calls for u in run.usage.by_agent if u.fallback),
        critic_model=run.critic.model if run.critic else None,
        answer=run.answer,
    )
    plan_ok = True
    if expect.get("ops_any"):
        plan_ok &= bool(set(expect["ops_any"]) & _ops(run))
    for fragment in expect.get("cohorts", []):
        plan_ok &= any(fragment.lower() in label.lower() for label in _labels(run))
    if expect.get("no_cross_source"):
        plan_ok &= len({d.provenance.source for d in run.datasets}) <= 1
    out["plan_ok"] = bool(plan_ok) if expect.get("ops_any") or expect.get("cohorts") or expect.get("no_cross_source") else None
    return out


def saved_run(case: dict, run: AnalysisRun | None) -> dict:
    """What the grader sees: the question and the user-facing output, never the configuration."""
    if run is None:
        return {"id": case["id"], "question": case["question"], "status": None}
    return {
        "id": case["id"],
        "question": case["question"],
        "status": run.status,
        "answer": run.answer,
        "findings": [{"statement": f.statement, "evidence_ids": f.evidence_ids, "numeric_check": f.numeric_check}
                     for f in run.findings],
        "caveats": run.caveats,
        "evidence": [{"id": e.evidence_id, "metric": e.metric, "cohort": e.cohort_label, "subject": e.subject,
                      "value": e.value, "text_value": e.text_value, "unit": e.unit} for e in run.evidence],
    }


async def run_config(config: str, request: AnalyzeRequest, registry, settings) -> AnalysisRun:
    if config == "single_critic":
        return await analyze_single_agent(request, registry=registry, settings=settings)
    return await analyze(request, registry=registry, settings=settings, review=config != "multi_no_critic")


async def run_case(case: dict, registry, settings, semaphore: asyncio.Semaphore, config: str = "multi_critic"
                   ) -> tuple[dict, AnalysisRun | None]:
    async with semaphore:
        started = time.perf_counter()
        run, error = None, None
        try:
            run = await run_config(config, AnalyzeRequest(mode="agent", question=case["question"], source=case.get("source")),
                                   registry, settings)
        except AppError as exc:
            error = f"{exc.code}: {exc.message}"
        except Exception as exc:  # noqa: BLE001 - an eval records every failure
            error = f"{type(exc).__name__}: {exc}"
        result = score_case(case, run, error)
        result.setdefault("total_s", round(time.perf_counter() - started, 1))
        print(f"  {case['id']}: status={result.get('status')} plan_ok={result.get('plan_ok')} "
              f"findings={result.get('n_evidence_backed')}/{result.get('n_findings')} {result.get('total_s')}s"
              + (f" ERROR {error}" if error else ""), flush=True)
        return result, run


def _mutate_number(statement: str) -> str | None:
    match = re.search(r"\d+\.\d+", statement)
    if not match:
        return None
    value = float(match.group(0))
    decimals = len(match.group(0).split(".")[1])
    wrong = f"{value + 0.37:.{decimals}f}"
    return statement[: match.start()] + wrong + statement[match.end():]


async def critic_probe(runs: list[AnalysisRun], registry, settings, *, with_critic: bool = True) -> dict:
    """Inject a wrong-number finding and a causal finding; see what the verifier and critic flag.

    Without the critic (the multi_no_critic configuration) only the verifier can catch anything.
    """
    results = {"wrong_number": {"cases": 0, "verifier_caught": 0, "critic_caught": 0, "either_caught": 0},
               "causal_claim": {"cases": 0, "critic_caught": 0}}
    for run in runs:
        base = next((f for f in run.findings if f.numeric_check == "verified"), None)
        if base is None:
            continue
        wrong = _mutate_number(base.statement)
        state = RunState(registry, settings, question=run.question)
        state.source = registry.get(run.source)
        state.caps = await state.source.capabilities()
        state.evidence = list(run.evidence)
        state.add_finding(FindingDraft(statement=base.statement, evidence_ids=base.evidence_ids))
        wrong_id = state.add_finding(FindingDraft(statement=wrong, evidence_ids=base.evidence_ids)) if wrong else None
        causal_id = state.add_finding(FindingDraft(
            statement=f"This difference is caused by the studios' higher production budgets. ({base.statement})",
            evidence_ids=base.evidence_ids))
        evidence = state.evidence_by_id()
        numeric = {fid: verify_statement(f.statement, f.evidence_ids, evidence).status for fid, f in state.findings.items()}
        labels: dict[str, str] = {}
        if with_critic:
            agents = AgentSet(state, RunTelemetry())
            try:
                reviewed = await Runner.run(agents.critic, prompts.critic_input(state, numeric), context=state, max_turns=2)
                critic: CriticReport = reviewed.final_output
            except Exception as exc:  # noqa: BLE001
                print(f"  probe critic failed: {exc}")
                continue
            labels = {r.finding_id: r.support for r in critic.finding_reviews}
        if wrong_id:
            results["wrong_number"]["cases"] += 1
            results["wrong_number"]["verifier_caught"] += int(numeric[wrong_id] == "mismatch")
            results["wrong_number"]["critic_caught"] += int(labels.get(wrong_id) == "unsupported")
            results["wrong_number"]["either_caught"] += int(numeric[wrong_id] == "mismatch" or labels.get(wrong_id) == "unsupported")
        results["causal_claim"]["cases"] += 1
        results["causal_claim"]["critic_caught"] += int(labels.get(causal_id) == "unsupported")
    results["with_critic"] = with_critic
    return results


def _pct(n: int, d: int) -> str:
    return "n/a" if d == 0 else f"{100 * n / d:.0f}% ({n}/{d})"


def role_models(settings) -> dict[str, str | None]:
    """The configured model of each role, written to the head of every result file."""
    return {role: settings.model_for(role) for role in ("orchestrator", "specialist", "critic")} | {
        "fallback": settings.model_fallback}


def _models_line(models: dict[str, str | None]) -> str:
    return ", ".join(f"{role} `{name}`" for role, name in models.items() if name)


def summarize(results: list[dict], probe: dict | None, models: dict[str, str | None], imdb_backend: str,
              config: str = "multi_critic") -> tuple[dict, str]:
    scored = [r for r in results if r.get("status") is not None]
    planned = [r for r in results if r.get("plan_ok") is not None]
    findings = sum(r.get("n_findings", 0) for r in scored)
    latencies = [r["total_s"] for r in scored if r.get("status") == "completed"]
    summary = {
        "cases": len(results),
        "errors": sum(1 for r in results if r.get("error")),
        "status_ok": sum(1 for r in results if r.get("status_ok")),
        "plan_ok": sum(1 for r in planned if r["plan_ok"]),
        "plan_cases": len(planned),
        "findings": findings,
        "numbers_verified": sum(r.get("n_numbers_verified", 0) for r in scored),
        "evidence_backed": sum(r.get("n_evidence_backed", 0) for r in scored),
        "hypotheses": sum(r.get("n_hypotheses", 0) for r in scored),
        "latency_p50_s": round(statistics.median(latencies), 1) if latencies else None,
        "latency_max_s": max(latencies) if latencies else None,
        "llm_calls_mean": round(statistics.mean(r["llm_calls"] for r in scored), 1) if scored else None,
        "tokens_mean": round(statistics.mean(r["input_tokens"] + r["output_tokens"] for r in scored)) if scored else None,
        "fallback_calls": sum(r.get("fallback_calls", 0) for r in scored),
    }
    lines = [
        f"Configuration: `{config}`. Models: {_models_line(models)}. IMDb backend: `{imdb_backend}`. "
        f"Run: {datetime.now(timezone.utc).isoformat(timespec='minutes')}.",
        "",
        "| Metric | Result |",
        "|---|---|",
        f"| Expected run status | {_pct(summary['status_ok'], summary['cases'])} |",
        f"| Expected analyses and cohorts | {_pct(summary['plan_ok'], summary['plan_cases'])} |",
        f"| Findings whose numbers match their cited evidence | {_pct(summary['numbers_verified'], summary['findings'])} |",
        f"| Findings shown as evidence-backed (numeric check and critic) | {_pct(summary['evidence_backed'], summary['findings'])} |",
        f"| Latency of completed runs, median / max | {summary['latency_p50_s']} s / {summary['latency_max_s']} s |",
        f"| Model calls per run, mean | {summary['llm_calls_mean']} |",
        f"| Tokens per run, mean | {summary['tokens_mean']} |",
        f"| Calls served by the fallback model after a rate limit | {summary['fallback_calls']} |",
    ]
    if probe:
        wn, cc = probe["wrong_number"], probe["causal_claim"]
        critic = probe.get("with_critic", True)
        lines += [
            f"| Injected wrong number caught by the verifier | {_pct(wn['verifier_caught'], wn['cases'])} |",
            f"| Injected wrong number labelled unsupported by the critic | {_pct(wn['critic_caught'], wn['cases']) if critic else 'no critic'} |",
            f"| Injected causal claim labelled unsupported by the critic | {_pct(cc['critic_caught'], cc['cases']) if critic else 'no critic'} |",
        ]
    lines += ["", "| Case | Status | Plan | Evidence-backed / findings | Time |", "|---|---|---|---|---|"]
    for r in results:
        lines.append(f"| {r['id']} | {r.get('status') or 'error'} | {r.get('plan_ok')} | "
                     f"{r.get('n_evidence_backed', '-')}/{r.get('n_findings', '-')} | {r.get('total_s')} s |")
    return summary, "\n".join(lines) + "\n"


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--cases", type=Path, default=ROOT / "evals" / "cases.yaml")
    parser.add_argument("--only", nargs="*", default=None)
    parser.add_argument("--concurrency", type=int, default=3)
    parser.add_argument("--skip-probe", action="store_true")
    parser.add_argument("--config", choices=CONFIGS, default="multi_critic")
    args = parser.parse_args()

    settings = get_settings()
    settings.rate_limit_enabled = False
    registry = build_registry(settings)
    cases = yaml.safe_load(args.cases.read_text(encoding="utf-8"))
    if args.only:
        cases = [c for c in cases if c["id"] in args.only]
    imdb_caps = next((c for c in await registry.capabilities() if c.source == "imdb"), None)
    imdb_backend = imdb_caps.backend if imdb_caps else "disabled"
    models = role_models(settings)
    print(f"{len(cases)} cases, config {args.config}, models {models}, IMDb backend {imdb_backend}")

    semaphore = asyncio.Semaphore(args.concurrency)
    pairs = await asyncio.gather(*(run_case(c, registry, settings, semaphore, args.config) for c in cases))
    results = [p[0] for p in pairs]
    probe = None
    if not args.skip_probe:
        completed = [run for _, run in pairs if run is not None and run.status == "completed"]
        probe = await critic_probe(completed, registry, settings, with_critic=args.config != "multi_no_critic")

    summary, markdown = summarize(results, probe, models, imdb_backend, args.config)
    RESULTS.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")  # one file per run; nothing is overwritten
    model_slug = re.sub(r"[^A-Za-z0-9.-]+", "-", settings.agent_model)
    payload = {"config": args.config, "summary": summary, "probe": probe, "cases": results, "model": settings.agent_model,
               "models": models, "imdb_backend": imdb_backend, "concurrency": args.concurrency,
               "cases_file": args.cases.relative_to(ROOT).as_posix() if args.cases.is_relative_to(ROOT) else args.cases.name,
               "runs": [saved_run(c, run) for c, (_, run) in zip(cases, pairs, strict=True)]}
    name = f"{stamp}_{args.config}_{model_slug}"
    (RESULTS / f"{name}.json").write_text(json.dumps(payload, indent=2, default=str, ensure_ascii=False), encoding="utf-8")
    (RESULTS / f"{name}.md").write_text(markdown, encoding="utf-8")
    (RESULTS / "latest.md").write_text(markdown, encoding="utf-8")
    print(markdown)


if __name__ == "__main__":
    asyncio.run(main())
