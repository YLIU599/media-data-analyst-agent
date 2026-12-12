import { useMutation, useQuery } from "@tanstack/react-query";
import { useEffect, useMemo, useState } from "react";
import { ApiError, api } from "./api/client";
import type { AnalysisRun, AnalyzeRequest, ProgressEvent, SourceId } from "./api/types";
import { ErrorState } from "./components/ErrorState";
import { PlanBuilder } from "./components/PlanBuilder";
import { QuestionBox } from "./components/QuestionBox";
import { RecentRuns, forgetRun, loadRecent, rememberRun, type RecentRun } from "./components/RecentRuns";
import { RunView } from "./components/RunView";
import { Running } from "./components/Running";
import { SourcePicker } from "./components/SourcePicker";

type Mode = "agent" | "deterministic";

export default function App() {
  const sources = useQuery({ queryKey: ["sources"], queryFn: api.sources });
  const [sourceId, setSourceId] = useState<SourceId>("bangumi");
  const [mode, setMode] = useState<Mode>("agent");
  const [run, setRun] = useState<AnalysisRun | null>(null);

  const [recent, setRecent] = useState<RecentRun[]>(() => loadRecent());
  const [progress, setProgress] = useState<ProgressEvent[]>([]);
  const [notice, setNotice] = useState<string | null>(null);
  const analyze = useMutation({
    mutationFn: (body: AnalyzeRequest) => {
      setProgress([]);
      setNotice(null);
      return api.analyzeStream(body, (event) => setProgress((events) => [...events, event]));
    },
    onSuccess: (result) => {
      openRun(result);
      setRecent((list) => rememberRun(result, list));
    },
  });
  const openById = useMutation({
    mutationFn: (runId: string) => api.get(runId),
    onSuccess: (result) => openRun(result),
    onError: (err, runId) => runMissing(err, runId),
  });

  // ?run=<id> opens a stored run, so a result can be linked to.
  const linkedRunId = useMemo(() => new URLSearchParams(window.location.search).get("run"), []);
  const linkedRun = useQuery({ queryKey: ["run", linkedRunId], queryFn: () => api.get(linkedRunId!), enabled: !!linkedRunId });
  useEffect(() => {
    if (linkedRun.data) {
      setRun(linkedRun.data);
      if (linkedRun.data.source) setSourceId(linkedRun.data.source);
    }
  }, [linkedRun.data]);
  useEffect(() => {
    if (linkedRun.error && linkedRunId) runMissing(linkedRun.error, linkedRunId);
  }, [linkedRun.error, linkedRunId]);

  function runMissing(err: unknown, runId: string) {
    if (!(err instanceof ApiError && err.status === 404)) {
      setNotice(err instanceof ApiError ? err.info.message : "Could not open that run.");
      return;
    }
    setNotice("That run is no longer stored. Runs are kept in server memory and are lost when the server restarts; it was removed from your recent runs.");
    setRecent((list) => forgetRun(runId, list));
    const url = new URL(window.location.href);
    if (url.searchParams.get("run") === runId) {
      url.searchParams.delete("run");
      window.history.replaceState(null, "", url);
    }
  }

  function openRun(result: AnalysisRun) {
    setNotice(null);
    setRun(result);
    const url = new URL(window.location.href);
    url.searchParams.set("run", result.run_id);
    window.history.replaceState(null, "", url);
  }

  const caps = useMemo(() => sources.data?.find((s) => s.source === sourceId), [sources.data, sourceId]);
  useEffect(() => {
    const available = sources.data?.filter((s) => s.available) ?? [];
    if (available.length && !available.some((s) => s.source === sourceId)) setSourceId(available[0].source);
  }, [sources.data, sourceId]);

  const error = analyze.error instanceof ApiError ? analyze.error : analyze.error ? new ApiError(0, { code: "unknown", message: String(analyze.error), retryable: false, issues: [] }) : null;

  return (
    <div className="app">
      <header className="topbar">
        <div>
          <h1>Media Data Analyst Agent</h1>
          <p className="subtitle">
            Ask questions about anime, movie and TV ratings. Code computes every number; agents plan, explain and propose hypotheses; a verifier and a
            critic check the claims.
          </p>
        </div>
        <nav className="toplinks">
          <a href="https://github.com/YLIU599/media-data-analyst-agent" target="_blank" rel="noreferrer">
            Source code
          </a>
          <a href="/docs" target="_blank" rel="noreferrer">
            API docs
          </a>
        </nav>
      </header>

      <main className="layout">
        <aside className="panel controls">
          <SourcePicker sources={sources.data ?? []} loading={sources.isLoading} error={sources.error} selected={sourceId} onSelect={setSourceId} />

          <div className="tabs" role="tablist" aria-label="Analysis mode">
            <button role="tab" aria-selected={mode === "agent"} className={mode === "agent" ? "tab active" : "tab"} onClick={() => setMode("agent")}>
              Ask (agents)
            </button>
            <button
              role="tab"
              aria-selected={mode === "deterministic"}
              className={mode === "deterministic" ? "tab active" : "tab"}
              onClick={() => setMode("deterministic")}
            >
              Build a plan (no LLM)
            </button>
          </div>

          {caps &&
            (mode === "agent" ? (
              <QuestionBox key={caps.source} caps={caps} busy={analyze.isPending} onSubmit={(question) => analyze.mutate({ mode: "agent", question, source: sourceId })} />
            ) : (
              <PlanBuilder key={caps.source} caps={caps} busy={analyze.isPending} onSubmit={(plan) => analyze.mutate({ mode: "deterministic", plan })} />
            ))}

          <RecentRuns runs={recent} onOpen={(id) => openById.mutate(id)} currentId={run?.run_id} />
        </aside>

        <section className="results" aria-live="polite">
          {notice && (
            <p className="notice" role="status">
              {notice}
            </p>
          )}
          {analyze.isPending && <Running mode={analyze.variables?.mode ?? mode} events={progress} />}
          {!analyze.isPending && error && <ErrorState error={error} onSwitchToPlan={() => setMode("deterministic")} />}
          {!analyze.isPending && !error && run && <RunView run={run} />}
          {!analyze.isPending && !error && !run && (
            <div className="empty">
              <h2>How it works</h2>
              <ol>
                <li>Pick a source. Bangumi is queried live; IMDb is served from lakehouse gold tables.</li>
                <li>Ask a question. An orchestrator agent delegates to retrieval, EDA and hypothesis specialists that call deterministic tools.</li>
                <li>Every number in a finding is checked against the evidence it cites; a critic reviews the claims. Hypotheses stay labelled as untested.</li>
              </ol>
              <p className="muted">Prefer no LLM at all? Use "Build a plan" for the same analyses with template findings.</p>
            </div>
          )}
        </section>
      </main>

      <footer className="footer">
        <span>Bangumi data from the public bgm.tv API.</span>
        <span>IMDb data: Information courtesy of IMDb (https://www.imdb.com). Used with permission. Non-commercial use.</span>
      </footer>
    </div>
  );
}
