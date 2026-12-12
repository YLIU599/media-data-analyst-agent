import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { ApiError } from "../api/client";
import type { AnalysisRun, SourceCapabilities, ValidatedFinding } from "../api/types";
import { ErrorState } from "../components/ErrorState";
import { FindingsList } from "../components/FindingsList";
import { PlanBuilder } from "../components/PlanBuilder";
import { modelLine, RunView } from "../components/RunView";
import { Running } from "../components/Running";
import { api } from "../api/client";

const finding = (overrides: Partial<ValidatedFinding> = {}): ValidatedFinding => ({
  finding_id: "F1",
  statement: "2025-spring averaged 5.81 versus 5.93 for 2025-summer.",
  evidence_ids: ["E2", "E8"],
  numeric_check: "verified",
  status: "evidence_backed",
  critic_support: "supported",
  critic_reason: "Matches.",
  numeric_detail: null,
  ...overrides,
});

const caps = (source: "bangumi" | "imdb"): SourceCapabilities => ({
  source,
  display_name: source,
  description: "",
  backend: source === "imdb" ? "duckdb-synthetic-sample" : "bangumi-api",
  available: true,
  unavailable_reason: null,
  data_as_of: "2026-01-01",
  cohort_dimensions: source === "imdb" ? ["year_range", "title_type", "genre"] : ["season", "year_range"],
  title_types: source === "imdb" ? ["movie", "tvSeries"] : [],
  genres: source === "imdb" ? ["Drama", "Comedy"] : [],
  year_min: 1900,
  year_max: 2027,
  min_votes_options: source === "imdb" ? [0, 100, 1000] : null,
  default_min_votes: source === "imdb" ? 1000 : 30,
  operations: ["cohort_compare", "rating_distribution", "trend", "top_titles", "score_popularity_gap"],
  trend_by: source === "imdb" ? ["year", "decade"] : ["season", "year"],
  metrics: [],
  max_cohorts: 4,
  max_items_per_cohort: 300,
  attribution: null,
  notes: [],
  example_questions: [],
});

describe("FindingsList", () => {
  it("selects the evidence a finding cites", () => {
    const onSelect = vi.fn();
    render(<FindingsList findings={[finding()]} onSelectEvidence={onSelect} highlighted={[]} />);
    fireEvent.click(screen.getByRole("button", { name: "E8" }));
    expect(onSelect).toHaveBeenCalledWith(["E2", "E8"]);
    expect(screen.getByText("evidence-backed")).toBeInTheDocument();
  });

  it("shows why a finding was flagged", () => {
    render(
      <FindingsList
        findings={[finding({ status: "flagged", numeric_check: "mismatch", numeric_detail: "Numbers not found in the cited evidence: 9.99" })]}
        onSelectEvidence={() => {}}
        highlighted={[]}
      />,
    );
    expect(screen.getByText("flagged")).toBeInTheDocument();
    expect(screen.getByText(/9.99/, { selector: ".reason" })).toBeInTheDocument();
  });
});

describe("ErrorState", () => {
  it("offers deterministic mode when the model is unavailable", () => {
    const onSwitch = vi.fn();
    render(<ErrorState error={new ApiError(502, { code: "llm_unavailable", message: "down", retryable: true, issues: [] })} onSwitchToPlan={onSwitch} />);
    fireEvent.click(screen.getByRole("button", { name: /deterministic mode/i }));
    expect(onSwitch).toHaveBeenCalled();
  });

  it("lists plan issues by field", () => {
    render(
      <ErrorState
        error={new ApiError(422, { code: "plan_invalid", message: "bad", retryable: false, issues: [{ field: "cohorts[0].min_votes", code: "x", message: "must be a band" }] })}
        onSwitchToPlan={() => {}}
      />,
    );
    expect(screen.getByText("cohorts[0].min_votes")).toBeInTheDocument();
    expect(screen.queryByRole("button")).toBeNull();
  });
});

describe("PlanBuilder", () => {
  it("shows season fields for Bangumi and builds a season plan", () => {
    const onSubmit = vi.fn();
    render(<PlanBuilder caps={caps("bangumi")} busy={false} onSubmit={onSubmit} />);
    expect(screen.getAllByLabelText("Season")).toHaveLength(2);
    expect(screen.queryByLabelText("Genre")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Run plan" }));
    const plan = onSubmit.mock.calls[0][0];
    expect(plan.source).toBe("bangumi");
    expect(plan.cohorts[0]).toEqual({ season: { year: 2025, season: "spring" }, min_votes: 30 });
  });

  it("shows genre and vote-band fields for IMDb", () => {
    const onSubmit = vi.fn();
    render(<PlanBuilder caps={caps("imdb")} busy={false} onSubmit={onSubmit} />);
    fireEvent.change(screen.getByLabelText("Genre"), { target: { value: "Drama" } });
    fireEvent.click(screen.getByRole("button", { name: "Run plan" }));
    const plan = onSubmit.mock.calls[0][0];
    expect(plan.cohorts[0]).toMatchObject({ year_from: 1970, year_to: 2019, genres: ["Drama"], title_types: ["movie"], min_votes: 1000 });
    expect(plan.trend_by).toBe("decade");
  });
});

describe("RunView", () => {
  it("separates findings, flagged findings and exploratory hypotheses", () => {
    const run = {
      run_id: "r1",
      created_at: "2026-12-11T00:00:00Z",
      mode: "agent",
      status: "completed",
      question: "Compare seasons",
      plan: null,
      cohorts: [{ label: "2025-spring", season: { year: 2025, season: "spring" }, title_types: [], genres: [] }],
      source: "bangumi",
      backend: "bangumi-api",
      data_as_of: "live",
      answer: "Summer scored slightly higher.",
      answer_numeric_check: "no_numbers",
      findings: [finding()],
      flagged_findings: [finding({ finding_id: "F2", status: "flagged", numeric_check: "mismatch" })],
      hypotheses: [
        {
          hypothesis_id: "H1",
          statement: "Sequels may score higher.",
          rationale: "F1.",
          supporting_finding_ids: ["F1"],
          test_suggestion: "Tag sequels.",
          confidence: "low",
          critic_label: "plausible_untested",
          critic_reason: null,
          status: "exploratory",
        },
      ],
      caveats: [],
      follow_up_questions: [],
      evidence: [{ evidence_id: "E2", op: "cohort_compare", metric: "mean_score", cohort_label: "2025-spring", subject: null, value: 5.8071, text_value: null, unit: "score", dataset_ids: [], method: "mean", flags: [] }],
      datasets: [],
      charts: [],
      tables: [],
      critic: { verdict: "pass", summary: "ok", model: "m" },
      steps: [],
      usage: {
        llm_calls: 10, input_tokens: 1, output_tokens: 1, total_ms: 1000, models: ["deepseek/deepseek-flash", "vertex_ai/gemini-3.5-flash"],
        by_agent: [
          { agent: "analysis_orchestrator", model: "vertex_ai/gemini-3.5-flash", calls: 9, fallback: false },
          { agent: "critic", model: "deepseek/deepseek-flash", calls: 1, fallback: false },
        ],
      },
      error: null,
    } as AnalysisRun;
    render(<RunView run={run} />);
    expect(screen.getByText(/deepseek\/deepseek-flash: critic/)).toBeInTheDocument();
    expect(screen.getByText("exploratory, not validated")).toBeInTheDocument();
    expect(screen.getByText(/1 flagged finding/)).toBeInTheDocument();
    fireEvent.click(screen.getAllByRole("button", { name: "E2" })[0]);
    expect(screen.getByText("5.8071").closest("tr")).toHaveClass("hl");
  });
});

describe("modelLine", () => {
  it("groups agents by the model that served them and marks fallbacks", () => {
    expect(
      modelLine([
        { agent: "analysis_orchestrator", model: "vertex_ai/gemini-3.5-flash", calls: 4, fallback: false },
        { agent: "eda_specialist", model: "vertex_ai/gemini-3.5-flash", calls: 2, fallback: false },
        { agent: "critic", model: "deepseek/deepseek-flash", calls: 1, fallback: false },
        { agent: "eda_specialist", model: "deepseek/deepseek-flash", calls: 1, fallback: true },
      ]),
    ).toBe("vertex_ai/gemini-3.5-flash: orchestrator, EDA · deepseek/deepseek-flash: critic · deepseek/deepseek-flash (fallback): EDA");
  });
});

describe("Running", () => {
  it("shows which steps finished and which one is running", () => {
    const step = { seq: 1, name: "retrieval specialist", agent: "retrieval_specialist", status: "ok" as const, duration_ms: 8200, detail: null };
    render(
      <Running
        mode="agent"
        events={[
          { type: "started", name: "orchestrator", agent: "analysis_orchestrator", step: null, run: null, error: null, http_status: null },
          { type: "started", name: "retrieval specialist", agent: "retrieval_specialist", step: null, run: null, error: null, http_status: null },
          { type: "step", name: null, agent: null, step, run: null, error: null, http_status: null },
          { type: "started", name: "eda specialist", agent: "eda_specialist", step: null, run: null, error: null, http_status: null },
        ]}
      />,
    );
    const items = screen.getAllByRole("listitem");
    expect(items.map((li) => li.className)).toEqual(["active", "done", "active"]);
    expect(items[1]).toHaveTextContent("retrieval specialist");
    expect(items[1]).toHaveTextContent("8.2s");
    expect(items[2]).toHaveTextContent("running");
  });
});

describe("api.analyzeStream", () => {
  it("passes progress lines on and resolves with the run", async () => {
    const run = { run_id: "abc" };
    const body = [
      JSON.stringify({ type: "started", name: "orchestrator", agent: "analysis_orchestrator" }),
      JSON.stringify({ type: "run", run }),
    ].join("\n") + "\n";
    vi.spyOn(globalThis, "fetch").mockResolvedValue(new Response(body, { status: 200 }));
    const seen: string[] = [];
    const result = await api.analyzeStream({ mode: "agent", question: "q" } as never, (e) => seen.push(e.type));
    expect(result).toEqual(run);
    expect(seen).toEqual(["started"]);
  });

  it("turns an error line into an ApiError with the run's status", async () => {
    const line = JSON.stringify({ type: "error", http_status: 503, error: { code: "llm_unavailable", message: "down", retryable: true, issues: [] } });
    vi.spyOn(globalThis, "fetch").mockResolvedValue(new Response(line + "\n", { status: 200 }));
    await expect(api.analyzeStream({ mode: "agent", question: "q" } as never, () => {})).rejects.toMatchObject({ status: 503 });
  });
});
