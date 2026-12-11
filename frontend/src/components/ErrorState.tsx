import type { ApiError } from "../api/client";

const TITLES: Record<string, string> = {
  plan_invalid: "The plan does not fit this source",
  request_invalid: "The request was not valid",
  source_unavailable: "The data source is unavailable",
  query_timeout: "The query took too long",
  llm_unavailable: "The language model did not complete the run",
  rate_limited: "Rate limit reached",
  network: "Could not reach the API",
};

export function ErrorState({ error, onSwitchToPlan }: { error: ApiError; onSwitchToPlan: () => void }) {
  const { code, message, issues, retryable } = error.info;
  return (
    <div className="error-state" role="alert">
      <h2>{TITLES[code] ?? "Something went wrong"}</h2>
      <p>{message}</p>
      {issues.length > 0 && (
        <ul className="issues">
          {issues.map((issue, i) => (
            <li key={i}>
              <code>{issue.field}</code>: {issue.message}
            </li>
          ))}
        </ul>
      )}
      {(code === "llm_unavailable" || code === "rate_limited") && (
        <button className="secondary" onClick={onSwitchToPlan}>
          Use deterministic mode instead
        </button>
      )}
      {retryable && <p className="muted">This error is temporary; trying again later may work.</p>}
      <p className="muted">Error code: {code}</p>
    </div>
  );
}
