import type { AnalysisRun } from "../api/types";

/** Runs started in this browser. Kept in localStorage; the server never lists other people's runs. */
export interface RecentRun {
  run_id: string;
  label: string;
  mode: AnalysisRun["mode"];
}

const KEY = "mdaa.recentRuns";

export function loadRecent(): RecentRun[] {
  try {
    const parsed = JSON.parse(localStorage.getItem(KEY) ?? "[]");
    return Array.isArray(parsed) ? parsed.slice(0, 8) : [];
  } catch {
    return [];
  }
}

function save(list: RecentRun[]): RecentRun[] {
  try {
    localStorage.setItem(KEY, JSON.stringify(list));
  } catch {
    /* storage unavailable: keep in memory only */
  }
  return list;
}

export function rememberRun(run: AnalysisRun, list: RecentRun[]): RecentRun[] {
  const entry: RecentRun = { run_id: run.run_id, label: run.question ?? `${run.source ?? ""} plan`, mode: run.mode };
  return save([entry, ...list.filter((r) => r.run_id !== run.run_id)].slice(0, 8));
}

/** Drop a run the server no longer has (runs live in server memory and are lost on restart). */
export function forgetRun(runId: string, list: RecentRun[]): RecentRun[] {
  return save(list.filter((r) => r.run_id !== runId));
}

export function RecentRuns({ runs, onOpen, currentId }: { runs: RecentRun[]; onOpen: (runId: string) => void; currentId?: string }) {
  if (!runs.length) return null;
  return (
    <div className="recent">
      <h2 className="section-title">Your recent runs</h2>
      <ul>
        {runs.map((r) => (
          <li key={r.run_id}>
            <button className={`link ${r.run_id === currentId ? "current" : ""}`} onClick={() => onOpen(r.run_id)}>
              <span className="badge neutral">{r.mode === "agent" ? "agent" : "plan"}</span> {r.label}
            </button>
          </li>
        ))}
      </ul>
    </div>
  );
}
