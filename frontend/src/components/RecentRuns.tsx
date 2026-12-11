import type { AnalysisRun } from "../api/types";

export function RecentRuns({ runs, onOpen, currentId }: { runs: AnalysisRun[]; onOpen: (run: AnalysisRun) => void; currentId?: string }) {
  if (!runs.length) return null;
  return (
    <div className="recent">
      <h2 className="section-title">Recent runs</h2>
      <ul>
        {runs.map((r) => (
          <li key={r.run_id}>
            <button className={`link ${r.run_id === currentId ? "current" : ""}`} onClick={() => onOpen(r)}>
              <span className="badge neutral">{r.mode === "agent" ? "agent" : "plan"}</span> {r.question ?? `${r.source} plan`}
            </button>
          </li>
        ))}
      </ul>
    </div>
  );
}
