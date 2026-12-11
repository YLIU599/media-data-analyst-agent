import { useState } from "react";
import type { AnalysisOp, AnalysisPlan, CohortSpec, SourceCapabilities } from "../api/types";

const OP_LABELS: Record<AnalysisOp, string> = {
  cohort_compare: "Compare cohorts",
  rating_distribution: "Score distribution",
  trend: "Trend over time",
  top_titles: "Top titles",
  score_popularity_gap: "Score vs popularity gap",
};
const SEASONS = ["winter", "spring", "summer", "fall"] as const;

type Season = (typeof SEASONS)[number];

interface CohortDraft {
  kind: "season" | "years";
  year: number;
  season: Season;
  yearFrom: number;
  yearTo: number;
  titleType: string;
  genre: string;
  minVotes: number;
}

function defaults(caps: SourceCapabilities): { ops: AnalysisOp[]; cohorts: CohortDraft[]; trendBy: string } {
  const base = { titleType: "", genre: "", minVotes: caps.default_min_votes };
  if (caps.source === "bangumi") {
    return {
      ops: ["cohort_compare", "score_popularity_gap"],
      trendBy: "season",
      cohorts: [
        { ...base, kind: "season", year: 2025, season: "spring", yearFrom: 2025, yearTo: 2025 },
        { ...base, kind: "season", year: 2025, season: "summer", yearFrom: 2025, yearTo: 2025 },
      ],
    };
  }
  return {
    ops: ["trend", "rating_distribution"],
    trendBy: "decade",
    cohorts: [{ ...base, kind: "years", year: 2000, season: "spring", yearFrom: 1970, yearTo: 2019, titleType: "movie" }],
  };
}

export function toCohortSpec(draft: CohortDraft): CohortSpec {
  if (draft.kind === "season") return { season: { year: draft.year, season: draft.season }, min_votes: draft.minVotes };
  return {
    year_from: draft.yearFrom,
    year_to: draft.yearTo,
    title_types: draft.titleType ? [draft.titleType] : [],
    genres: draft.genre ? [draft.genre] : [],
    min_votes: draft.minVotes,
  };
}

interface Props {
  caps: SourceCapabilities;
  busy: boolean;
  onSubmit: (plan: AnalysisPlan) => void;
}

export function PlanBuilder({ caps, busy, onSubmit }: Props) {
  const initial = defaults(caps);
  const [ops, setOps] = useState<AnalysisOp[]>(initial.ops);
  const [cohorts, setCohorts] = useState<CohortDraft[]>(initial.cohorts);
  const [trendBy, setTrendBy] = useState(initial.trendBy);
  const [rankBy, setRankBy] = useState<"score" | "votes">("score");
  const [topN, setTopN] = useState(5);
  const isBangumi = caps.source === "bangumi";

  const update = (index: number, patch: Partial<CohortDraft>) =>
    setCohorts((list) => list.map((c, i) => (i === index ? { ...c, ...patch } : c)));
  const toggleOp = (op: AnalysisOp) =>
    setOps((list) => (list.includes(op) ? list.filter((o) => o !== op) : list.length < 3 ? [...list, op] : list));

  const submit = () =>
    onSubmit({
      source: caps.source,
      operations: ops,
      cohorts: cohorts.map(toCohortSpec),
      trend_by: ops.includes("trend") ? (trendBy as AnalysisPlan["trend_by"]) : null,
      rank_by: rankBy,
      top_n: topN,
    });

  return (
    <form
      className="plan-builder"
      onSubmit={(e) => {
        e.preventDefault();
        submit();
      }}
    >
      <fieldset>
        <legend className="section-title">Analyses (up to three)</legend>
        <div className="op-grid">
          {caps.operations.map((op) => (
            <label key={op} className="check">
              <input type="checkbox" checked={ops.includes(op)} onChange={() => toggleOp(op)} />
              {OP_LABELS[op]}
            </label>
          ))}
        </div>
      </fieldset>

      <fieldset>
        <legend className="section-title">Cohorts</legend>
        {cohorts.map((c, i) => (
          <div className="cohort-row" key={i} data-testid="cohort-row">
            {isBangumi && (
              <select aria-label="Cohort type" value={c.kind} onChange={(e) => update(i, { kind: e.target.value as CohortDraft["kind"] })}>
                <option value="season">Season</option>
                <option value="years">Whole years</option>
              </select>
            )}
            {isBangumi && c.kind === "season" ? (
              <>
                <input aria-label="Year" type="number" value={c.year} onChange={(e) => update(i, { year: Number(e.target.value) })} />
                <select aria-label="Season" value={c.season} onChange={(e) => update(i, { season: e.target.value as Season })}>
                  {SEASONS.map((s) => (
                    <option key={s}>{s}</option>
                  ))}
                </select>
              </>
            ) : (
              <>
                <input aria-label="From year" type="number" value={c.yearFrom} onChange={(e) => update(i, { yearFrom: Number(e.target.value), kind: "years" })} />
                <input aria-label="To year" type="number" value={c.yearTo} onChange={(e) => update(i, { yearTo: Number(e.target.value), kind: "years" })} />
              </>
            )}
            {!isBangumi && (
              <>
                <select aria-label="Title type" value={c.titleType} onChange={(e) => update(i, { titleType: e.target.value })}>
                  <option value="">any type</option>
                  {caps.title_types.map((t) => (
                    <option key={t}>{t}</option>
                  ))}
                </select>
                <select aria-label="Genre" value={c.genre} onChange={(e) => update(i, { genre: e.target.value })}>
                  <option value="">any genre</option>
                  {caps.genres.map((g) => (
                    <option key={g}>{g}</option>
                  ))}
                </select>
              </>
            )}
            {caps.min_votes_options ? (
              <select aria-label="Minimum votes" value={c.minVotes} onChange={(e) => update(i, { minVotes: Number(e.target.value) })}>
                {caps.min_votes_options.map((v) => (
                  <option key={v} value={v}>
                    {v}+ votes
                  </option>
                ))}
              </select>
            ) : (
              <input aria-label="Minimum ratings" type="number" min={0} value={c.minVotes} onChange={(e) => update(i, { minVotes: Number(e.target.value) })} />
            )}
            {cohorts.length > 1 && (
              <button type="button" className="link" aria-label="Remove cohort" onClick={() => setCohorts((list) => list.filter((_, j) => j !== i))}>
                remove
              </button>
            )}
          </div>
        ))}
        {cohorts.length < caps.max_cohorts && (
          <button type="button" className="link" onClick={() => setCohorts((list) => [...list, { ...list[list.length - 1] }])}>
            + add cohort
          </button>
        )}
      </fieldset>

      <div className="plan-options">
        {ops.includes("trend") && (
          <label>
            Trend by{" "}
            <select value={trendBy} onChange={(e) => setTrendBy(e.target.value)}>
              {caps.trend_by.map((t) => (
                <option key={t}>{t}</option>
              ))}
            </select>
          </label>
        )}
        {ops.includes("top_titles") && (
          <label>
            Rank by{" "}
            <select value={rankBy} onChange={(e) => setRankBy(e.target.value as "score" | "votes")}>
              <option value="score">score</option>
              <option value="votes">votes</option>
            </select>
          </label>
        )}
        <label>
          Top N <input type="number" min={1} max={20} value={topN} onChange={(e) => setTopN(Number(e.target.value))} />
        </label>
      </div>

      <button className="primary" type="submit" disabled={busy || ops.length === 0}>
        {busy ? "Running..." : "Run plan"}
      </button>
      <p className="hint">Deterministic mode runs the same tools without a language model and returns template findings.</p>
    </form>
  );
}
