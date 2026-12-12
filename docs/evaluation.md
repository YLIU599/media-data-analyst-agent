# Evaluation

Two kinds of checks, kept apart:

- **Tests** ([`tests/`](../tests), [`pipelines/tests/`](../pipelines/tests)) run on every push. Agent tests use scripted models, so they check orchestration and the code-side guarantees, not model quality.
- **Evaluation** ([`evals/`](../evals)) runs agent mode against the real model, the live Bangumi API and the IMDb gold tables on Databricks SQL. It is run by hand because it costs model calls; results are stored in [`evals/results/`](../evals/results) with a timestamp per run.

## Method

[`evals/cases.yaml`](../evals/cases.yaml) holds 16 questions: 7 on Bangumi, 5 on IMDb and 4 edge cases (out of scope, a cross-platform comparison, an unsupported dimension, an ambiguous question). Each case states the run status it should end in and, for analytical questions, which operations must produce evidence and which cohorts must be resolved (matched on the structured cohort definition, not on the display label the model chooses).

Every metric is computed from the returned `AnalysisRun`; nothing is self-reported by the model:

| Metric | Definition |
|---|---|
| Expected run status | The run ends as expected (`completed`, `out_of_scope`, `needs_clarification` ...). |
| Expected analyses and cohorts | The required operations produced evidence and the required cohorts were resolved. |
| Numbers verified | Share of findings whose numbers all match the evidence they cite (code verifier). |
| Evidence-backed | Share of findings that passed the numeric check and were not rejected by the critic. |
| Latency, model calls, tokens | From the run's usage record. |

**Critic probe.** For every completed run, the harness takes a verified finding and injects (a) a copy with one number changed and (b) a copy that adds a causal claim, then asks the verifier and the critic to judge them. This measures whether the checks catch the two most common failure types, not just whether good findings pass.

## Results

Latest run: 2026-12-11 13:32 UTC, `vertex_ai/gemini-3.5-flash`, IMDb from the Databricks SQL warehouse, two questions in parallel ([full results](../evals/results/20261211T133253Z_vertex-ai-gemini-3.5-flash.md)).

| Metric | Result |
|---|---|
| Expected run status | 14 / 16 |
| Expected analyses and cohorts | 11 / 13 |
| Findings whose numbers match their cited evidence | 51 / 55 (the other 4 were flagged and kept out of the answer) |
| Findings shown as evidence-backed | 51 / 55 |
| Injected wrong number caught by the verifier | 9 / 9 |
| Injected wrong number labelled unsupported by the critic | 9 / 9 |
| Injected causal claim labelled unsupported by the critic | 12 / 12 |
| Latency of completed runs, median / max | 101 s / 193 s |
| Model calls per run, mean | 9.2 |
| Tokens per run, mean | about 26,000 |

The two failed questions timed out while the model provider was returning HTTP 429 (quota exhausted): one retrieval step alone took 130 seconds of retries. The previous run of the same set ([13:14 UTC](../evals/results/20261211T131406Z_vertex-ai-gemini-3.5-flash.md)), before provider retries and the separate critic budget were added, ended 13 / 16 with 49 / 50 findings verified.

Every injected error was caught, wrong numbers written by the model were flagged instead of shown as findings, and the out-of-scope and ambiguous questions ended without tool calls. Latency is the weak point: agent mode takes one to two minutes per question and depends on provider quota. The deterministic mode is the fast path.

## What earlier runs showed and what changed

- The first run matched expected plans by cohort *label*. The model often names cohorts in its own words ("Summer 2025"), so correct plans were scored as wrong. The API now returns the resolved cohort definitions and the evaluation checks those.
- A whole-year Bangumi question timed out at 150 seconds (twelve monthly API windows plus about ten model calls). The agent timeout is now 210 seconds and Bangumi months load with four concurrent requests.
- A run at four parallel questions, alongside other load on the same model quota, timed out on six questions; one failure surfaced as an SDK `UserError` that turned out to wrap a provider HTTP 429. Agent calls now retry with backoff through LiteLLM, failures are logged with their cause and completed steps, and the critic has its own time budget: if it runs out, the run is returned with a caveat instead of failing.
- Provider quota remains the main source of latency and the remaining failures. Next steps: a higher Vertex quota, or a LiteLLM fallback model for rate-limited calls.

## Limitations

- 16 questions is a small set; the metrics show whether the mechanisms work, not a population accuracy.
- "Expected analyses" accepts several reasonable plans per question and does not judge answer usefulness; there is no human rating of answer quality yet.
- The critic runs on DeepSeek and the generator on Gemini in the public demo and in the evaluation runs from 2026-12-12 on; earlier runs used Gemini for both. Each result file lists the model of every role.
