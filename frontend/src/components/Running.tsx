import { useEffect, useState } from "react";
import type { ProgressEvent, StepEvent } from "../api/types";

type Item = { name: string; agent: string | null; done: StepEvent | null };

/** Steps in the order they started; a finished step is matched to the earliest open item with its name. */
export function progressItems(events: ProgressEvent[]): Item[] {
  const items: Item[] = [];
  for (const event of events) {
    if (event.type === "started" && event.name) {
      items.push({ name: event.name, agent: event.agent ?? null, done: null });
    } else if (event.type === "step" && event.step) {
      const open = items.find((item) => item.done === null && item.name === event.step!.name);
      if (open) open.done = event.step;
      else items.push({ name: event.step.name, agent: event.step.agent ?? null, done: event.step });
    }
  }
  return items;
}

export function Running({ mode, events = [] }: { mode: string; events?: ProgressEvent[] }) {
  const [seconds, setSeconds] = useState(0);
  useEffect(() => {
    const id = setInterval(() => setSeconds((s) => s + 1), 1000);
    return () => clearInterval(id);
  }, []);
  const items = progressItems(events);
  return (
    <div className="running" role="status">
      <div className="spinner" aria-hidden />
      <div>
        <strong>Running {mode === "agent" ? "the agents" : "the plan"}... {seconds}s</strong>
        {items.length === 0 ? (
          <p className="muted">{mode === "agent" ? "Starting the orchestrator." : "Fetching cohorts and computing evidence."}</p>
        ) : (
          <ol className="progress">
            {items.map((item, i) => (
              <li key={i} className={item.done ? (item.done.status === "ok" ? "done" : "failed") : "active"}>
                <span aria-hidden>{item.done ? (item.done.status === "ok" ? "✓" : "✗") : "…"}</span> {item.name}
                {item.agent && item.agent.replace(/_/g, " ") !== item.name && <span className="muted small"> ({item.agent})</span>}
                <span className="muted small"> {item.done ? `${(item.done.duration_ms / 1000).toFixed(1)}s` : "running"}</span>
              </li>
            ))}
          </ol>
        )}
      </div>
    </div>
  );
}
