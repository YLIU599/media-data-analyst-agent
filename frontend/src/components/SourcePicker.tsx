import type { SourceCapabilities, SourceId } from "../api/types";

interface Props {
  sources: SourceCapabilities[];
  loading: boolean;
  error: unknown;
  selected: SourceId;
  onSelect: (id: SourceId) => void;
}

export function SourcePicker({ sources, loading, error, selected, onSelect }: Props) {
  if (loading) return <p className="muted">Loading sources...</p>;
  if (error) return <p className="error-text">Could not load data sources.</p>;
  const current = sources.find((s) => s.source === selected);
  return (
    <div className="source-picker">
      <h2 className="section-title">Data source</h2>
      <div className="source-cards">
        {sources.map((s) => (
          <button
            key={s.source}
            className={`source-card ${s.source === selected ? "selected" : ""}`}
            onClick={() => onSelect(s.source)}
            disabled={!s.available}
            aria-pressed={s.source === selected}
          >
            <span className="source-name">{s.display_name}</span>
            <span className="badge neutral">{s.backend}</span>
            <span className="source-meta">{s.available ? `data as of ${s.data_as_of ?? "unknown"}` : s.unavailable_reason}</span>
          </button>
        ))}
      </div>
      {current && (
        <details className="caps">
          <summary>Metric definitions and limits</summary>
          <ul>
            {current.metrics.map((m) => (
              <li key={m.role}>
                <strong>{m.label}</strong> ({m.source_field}): {m.description}
              </li>
            ))}
            {current.notes.map((n) => (
              <li key={n} className="muted">
                {n}
              </li>
            ))}
          </ul>
        </details>
      )}
    </div>
  );
}
