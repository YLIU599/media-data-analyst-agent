import { useEffect, useRef } from "react";
import type { DatasetRef, EvidenceItem, StepEvent, TableSpec } from "../api/types";

function formatValue(item: EvidenceItem) {
  if (item.value === null || item.value === undefined) return item.text_value ?? "-";
  const v = item.value;
  const text = Number.isInteger(v) ? v.toLocaleString() : v.toLocaleString(undefined, { maximumFractionDigits: 4 });
  return item.unit === "%" ? `${text}%` : text;
}

export function EvidenceTable({ evidence, highlighted }: { evidence: EvidenceItem[]; highlighted: string[] }) {
  const firstRow = useRef<HTMLTableRowElement | null>(null);
  useEffect(() => {
    firstRow.current?.scrollIntoView?.({ behavior: "smooth", block: "center" });
  }, [highlighted]);
  if (!evidence.length) return <p className="muted">No evidence was computed.</p>;
  return (
    <div className="table-wrap evidence-wrap">
      <table className="evidence">
        <thead>
          <tr>
            <th>ID</th>
            <th>Metric</th>
            <th>Cohort</th>
            <th>Subject</th>
            <th className="num">Value</th>
            <th>Unit</th>
            <th>Flags</th>
          </tr>
        </thead>
        <tbody>
          {evidence.map((e) => {
            const on = highlighted.includes(e.evidence_id);
            return (
              <tr key={e.evidence_id} className={on ? "hl" : ""} ref={on && e.evidence_id === highlighted[0] ? firstRow : undefined} title={e.method}>
                <td>{e.evidence_id}</td>
                <td>{e.metric}</td>
                <td>{e.cohort_label}</td>
                <td>{e.subject}</td>
                <td className="num">{formatValue(e)}</td>
                <td>{e.unit}</td>
                <td>{e.flags.join(", ")}</td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}

export function TablesView({ tables }: { tables: TableSpec[] }) {
  return (
    <>
      {tables.map((t) => (
        <div key={t.table_id} className="data-table">
          <h3>{t.title}</h3>
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  {t.columns.map((c) => (
                    <th key={c}>{c}</th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {t.rows.map((row, i) => (
                  <tr key={i}>
                    {row.map((cell, j) => (
                      <td key={j} className={typeof cell === "number" ? "num" : ""}>
                        {typeof cell === "string" && cell.startsWith("https://") ? (
                          <a href={cell} target="_blank" rel="noreferrer">
                            open
                          </a>
                        ) : typeof cell === "number" ? (
                          cell.toLocaleString()
                        ) : (
                          cell ?? ""
                        )}
                      </td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      ))}
    </>
  );
}

export function ProvenancePanel({ datasets }: { datasets: DatasetRef[] }) {
  return (
    <ul className="provenance">
      {datasets.map((d) => {
        const p = d.provenance;
        return (
          <li key={d.dataset_id}>
            <div>
              <strong>{d.dataset_id}</strong> {d.description} <span className="badge neutral">{p.backend}</span>
              {p.cached && <span className="badge neutral">cached</span>}
              {p.truncated && <span className="badge warn">truncated</span>}
            </div>
            <div className="muted small">
              {p.row_count} rows · {p.duration_ms} ms
              {p.snapshot_date && <> · snapshot {p.snapshot_date}</>}
              {p.coverage != null && <> · coverage {(p.coverage * 100).toFixed(1)}%</>}
              {p.query_id && (
                <>
                  {" "}
                  · query <code>{p.query_id}</code> ({p.query_params.join(", ")})
                </>
              )}
            </div>
            {p.api_calls.length > 0 && (
              <details className="small">
                <summary>{p.api_calls.length} API calls</summary>
                <ul>
                  {p.api_calls.map((c) => (
                    <li key={c}>
                      <code>{c}</code>
                    </li>
                  ))}
                </ul>
              </details>
            )}
            {d.warnings.map((w) => (
              <div key={w} className="reason small">
                {w}
              </div>
            ))}
          </li>
        );
      })}
    </ul>
  );
}

export function StepsTimeline({ steps }: { steps: StepEvent[] }) {
  return (
    <ol className="steps">
      {steps.map((s) => (
        <li key={s.seq} className={s.status}>
          <span>{s.name}</span>
          {s.agent && <span className="muted small"> ({s.agent})</span>}
          {s.detail && <span className="muted small"> · {s.detail}</span>}
          <span className="muted small"> · {(s.duration_ms / 1000).toFixed(1)}s</span>
        </li>
      ))}
    </ol>
  );
}
