import { Bar, BarChart, CartesianGrid, Legend, Line, LineChart, ResponsiveContainer, Scatter, ScatterChart, Tooltip, XAxis, YAxis } from "recharts";
import type { ChartSpec } from "../api/types";

const COLORS = ["#2563eb", "#d97706", "#059669", "#7c3aed"];

function merged(chart: ChartSpec) {
  const rows = new Map<string, Record<string, number | string>>();
  for (const series of chart.series) {
    for (const p of series.points) {
      const row = rows.get(p.x) ?? { x: p.x };
      row[series.name] = p.y;
      rows.set(p.x, row);
    }
  }
  return [...rows.values()];
}

export function ChartView({ chart }: { chart: ChartSpec }) {
  const height = 240;
  let body;
  if (chart.kind === "scatter") {
    body = (
      <ScatterChart margin={{ top: 8, right: 16, bottom: 24, left: 0 }}>
        <CartesianGrid strokeDasharray="3 3" />
        <XAxis type="number" dataKey="x_value" name={chart.x_label} label={{ value: chart.x_label, position: "insideBottom", offset: -12 }} domain={["auto", "auto"]} />
        <YAxis type="number" dataKey="y" name={chart.y_label} domain={["auto", "auto"]} />
        <Tooltip
          cursor={{ strokeDasharray: "3 3" }}
          content={({ payload }) => {
            const p = payload?.[0]?.payload as { label?: string; y?: number; x?: string } | undefined;
            return p ? <div className="tooltip">{p.label}<br />score {p.y} · {chart.x_label} {p.x}</div> : null;
          }}
        />
        <Legend verticalAlign="top" />
        {chart.series.map((s, i) => (
          <Scatter key={s.name} name={s.name} data={s.points} fill={COLORS[i % COLORS.length]} fillOpacity={0.7} isAnimationActive={false} />
        ))}
      </ScatterChart>
    );
  } else if (chart.kind === "line") {
    body = (
      <LineChart data={merged(chart)} margin={{ top: 8, right: 16, bottom: 8, left: 0 }}>
        <CartesianGrid strokeDasharray="3 3" />
        <XAxis dataKey="x" />
        <YAxis domain={["auto", "auto"]} />
        <Tooltip />
        {chart.series.map((s, i) => (
          <Line key={s.name} type="linear" dataKey={s.name} stroke={COLORS[i % COLORS.length]} dot={{ r: 3 }} isAnimationActive={false} />
        ))}
      </LineChart>
    );
  } else {
    body = (
      <BarChart data={merged(chart)} margin={{ top: 8, right: 16, bottom: 8, left: 0 }}>
        <CartesianGrid strokeDasharray="3 3" />
        <XAxis dataKey="x" interval={chart.kind === "histogram" ? 1 : 0} />
        <YAxis />
        <Tooltip />
        {chart.series.map((s, i) => (
          <Bar key={s.name} dataKey={s.name} fill={COLORS[i % COLORS.length]} isAnimationActive={false} />
        ))}
      </BarChart>
    );
  }
  return (
    <figure className="chart">
      <figcaption>
        {chart.title}
        {chart.evidence_ids.length > 0 && <span className="muted"> · evidence {chart.evidence_ids.slice(0, 6).join(", ")}{chart.evidence_ids.length > 6 ? "..." : ""}</span>}
      </figcaption>
      <ResponsiveContainer width="100%" height={height}>
        {body}
      </ResponsiveContainer>
    </figure>
  );
}
