import { useEffect, useState } from "react";

export function Running({ mode }: { mode: string }) {
  const [seconds, setSeconds] = useState(0);
  useEffect(() => {
    const id = setInterval(() => setSeconds((s) => s + 1), 1000);
    return () => clearInterval(id);
  }, []);
  return (
    <div className="running" role="status">
      <div className="spinner" aria-hidden />
      <div>
        <strong>Running {mode === "agent" ? "the agents" : "the plan"}... {seconds}s</strong>
        {mode === "agent" ? (
          <p className="muted">Orchestrator → retrieval specialist (cohorts, data) → EDA specialist (tools, findings) → hypothesis specialist → numeric verifier → critic.</p>
        ) : (
          <p className="muted">Fetching cohorts and computing evidence.</p>
        )}
      </div>
    </div>
  );
}
