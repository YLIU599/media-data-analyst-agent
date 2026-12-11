import type { ValidatedFinding, ValidatedHypothesis } from "../api/types";

const NUMERIC_LABEL: Record<ValidatedFinding["numeric_check"], string> = {
  verified: "numbers verified",
  no_numbers: "no numbers",
  mismatch: "number not in evidence",
  uncited: "no valid evidence cited",
};

interface FindingProps {
  findings: ValidatedFinding[];
  onSelectEvidence: (ids: string[]) => void;
  highlighted: string[];
}

export function FindingsList({ findings, onSelectEvidence, highlighted }: FindingProps) {
  if (!findings.length) return <p className="muted">No findings.</p>;
  return (
    <ul className="findings">
      {findings.map((f) => (
        <li key={f.finding_id} className={`finding ${f.status}`}>
          <div className="finding-head">
            <span className="finding-id">{f.finding_id}</span>
            <span className={`badge ${f.status === "evidence_backed" ? "good" : "warn"}`}>{f.status === "evidence_backed" ? "evidence-backed" : "flagged"}</span>
            <span className={`badge ${f.numeric_check === "verified" || f.numeric_check === "no_numbers" ? "neutral" : "warn"}`}>{NUMERIC_LABEL[f.numeric_check]}</span>
            {f.critic_support && <span className={`badge ${f.critic_support === "unsupported" ? "warn" : "neutral"}`}>critic: {f.critic_support.replace("_", " ")}</span>}
          </div>
          <p>{f.statement}</p>
          {(f.numeric_detail || (f.critic_reason && f.critic_support !== "supported")) && (
            <p className="reason">{f.numeric_detail ?? f.critic_reason}</p>
          )}
          <div className="evidence-chips">
            {f.evidence_ids.map((id) => (
              <button
                key={id}
                className={`chip small ${highlighted.includes(id) ? "on" : ""}`}
                onClick={() => onSelectEvidence(f.evidence_ids)}
                title="Show the evidence this finding cites"
              >
                {id}
              </button>
            ))}
          </div>
        </li>
      ))}
    </ul>
  );
}

export function HypothesesList({ hypotheses }: { hypotheses: ValidatedHypothesis[] }) {
  if (!hypotheses.length) return <p className="muted">No hypotheses for this run.</p>;
  return (
    <ul className="hypotheses">
      {hypotheses.map((h) => (
        <li key={h.hypothesis_id} className={`hypothesis ${h.status}`}>
          <div className="finding-head">
            <span className="finding-id">{h.hypothesis_id}</span>
            <span className={`badge ${h.status === "flagged" ? "warn" : "info"}`}>{h.status === "flagged" ? "flagged by critic" : "exploratory, not validated"}</span>
            <span className="badge neutral">confidence: {h.confidence}</span>
            {h.critic_label && <span className="badge neutral">critic: {h.critic_label.replaceAll("_", " ")}</span>}
          </div>
          <p>{h.statement}</p>
          <p className="muted">
            Builds on {h.supporting_finding_ids.join(", ") || "no finding"}. {h.rationale}
          </p>
          <p className="test">
            <strong>How to test:</strong> {h.test_suggestion}
          </p>
          {h.critic_reason && h.status === "flagged" && <p className="reason">{h.critic_reason}</p>}
        </li>
      ))}
    </ul>
  );
}
