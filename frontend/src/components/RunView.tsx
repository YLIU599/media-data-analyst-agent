import { useState } from "react";
import type { AnalysisRun, ModelUse } from "../api/types";
import { ChartView } from "./ChartView";
import { EvidenceTable, ProvenancePanel, StepsTimeline, TablesView } from "./EvidencePanels";
import { FindingsList, HypothesesList } from "./FindingsList";

const STATUS_TEXT: Record<AnalysisRun["status"], string> = {
  completed: "completed",
  insufficient_data: "insufficient data",
  out_of_scope: "out of scope",
  needs_clarification: "needs clarification",
  failed: "failed",
};

const ROLE: Record<string, string> = {
  analysis_orchestrator: "orchestrator",
  retrieval_specialist: "retrieval",
  eda_specialist: "EDA",
  hypothesis_specialist: "hypothesis",
  critic: "critic",
};

/** "model (agents)" for each model that served calls, e.g. "deepseek/deepseek-flash (critic)". */
export function modelLine(byAgent: ModelUse[]): string {
  const groups = new Map<string, string[]>();
  for (const use of byAgent) {
    const key = use.fallback ? `${use.model} (fallback)` : use.model;
    const roles = groups.get(key) ?? [];
    const role = ROLE[use.agent] ?? use.agent;
    if (!roles.includes(role)) roles.push(role);
    groups.set(key, roles);
  }
  return [...groups].map(([model, roles]) => `${model}: ${roles.join(", ")}`).join(" · ");
}

export function RunView({ run }: { run: AnalysisRun }) {
  const [highlighted, setHighlighted] = useState<string[]>([]);
  return (
    <article className="run">
      <div className="run-meta">
        <span className={`badge ${run.status === "completed" ? "good" : "warn"}`}>{STATUS_TEXT[run.status]}</span>
        <span className="badge neutral">{run.mode === "agent" ? "agent mode" : "deterministic mode"}</span>
        {run.source && <span className="badge neutral">{run.source}</span>}
        {run.backend && <span className="badge neutral">{run.backend}</span>}
        {run.data_as_of && <span className="muted small">data as of {run.data_as_of}</span>}
        <span className="muted small">
          {(run.usage.total_ms / 1000).toFixed(1)}s · {run.usage.llm_calls} LLM calls
          {(run.usage.by_agent ?? []).length > 0 ? <> · {modelLine(run.usage.by_agent)}</> : run.usage.models.length > 0 && <> · {run.usage.models.join(", ")}</>}
        </span>
      </div>
      {run.question && <p className="question">“{run.question}”</p>}
      {run.cohorts.length > 0 && (
        <p className="muted small">Cohorts analysed: {run.cohorts.map((c) => c.label).filter(Boolean).join(" · ")}</p>
      )}

      <section className="card answer">
        <h2>Answer</h2>
        <p>{run.answer}</p>
        {run.answer_numeric_check && <span className="muted small">numbers in the answer: {run.answer_numeric_check.replace("_", " ")}</span>}
      </section>

      {run.caveats.length > 0 && (
        <section className="card caveats">
          <h2>Caveats</h2>
          <ul>
            {run.caveats.map((c) => (
              <li key={c}>{c}</li>
            ))}
          </ul>
        </section>
      )}

      <section className="card">
        <h2>Findings</h2>
        <FindingsList findings={run.findings} onSelectEvidence={setHighlighted} highlighted={highlighted} />
        {run.flagged_findings.length > 0 && (
          <details className="flagged">
            <summary>{run.flagged_findings.length} flagged finding(s), excluded from the answer</summary>
            <FindingsList findings={run.flagged_findings} onSelectEvidence={setHighlighted} highlighted={highlighted} />
          </details>
        )}
      </section>

      {run.mode === "agent" && (
        <section className="card">
          <h2>Hypotheses</h2>
          <HypothesesList hypotheses={run.hypotheses} />
        </section>
      )}

      {run.critic && (
        <section className="card critic">
          <h2>Critic</h2>
          <p>
            <span className={`badge ${run.critic.verdict === "pass" ? "good" : "warn"}`}>{run.critic.verdict}</span> {run.critic.summary}
          </p>
          <p className="muted small">The critic labels claims against the evidence table; it cannot guarantee correctness and never rewrites claims.</p>
        </section>
      )}

      {run.charts.length > 0 && (
        <section className="card">
          <h2>Charts</h2>
          <div className="charts">
            {run.charts.map((c) => (
              <ChartView key={c.chart_id} chart={c} />
            ))}
          </div>
        </section>
      )}

      {run.tables.length > 0 && (
        <section className="card">
          <h2>Tables</h2>
          <TablesView tables={run.tables} />
        </section>
      )}

      <section className="card">
        <h2>Evidence ({run.evidence.length})</h2>
        <p className="muted small">Every number comes from these rows. Click an ID on a finding to highlight what it cites; hover a row for the method.</p>
        <EvidenceTable evidence={run.evidence} highlighted={highlighted} />
      </section>

      <section className="card two-col">
        <div>
          <h2>Data provenance</h2>
          <ProvenancePanel datasets={run.datasets} />
        </div>
        <div>
          <h2>Steps</h2>
          <StepsTimeline steps={run.steps} />
        </div>
      </section>

      {run.follow_up_questions.length > 0 && (
        <section className="card">
          <h2>Possible follow-ups</h2>
          <ul>
            {run.follow_up_questions.map((q) => (
              <li key={q}>{q}</li>
            ))}
          </ul>
        </section>
      )}
    </article>
  );
}
