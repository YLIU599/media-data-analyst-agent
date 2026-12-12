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

Latest run of the 16 questions: 2026-12-12 01:44 UTC. Orchestrator and specialists on `vertex_ai/gemini-3.5-flash`, critic on `deepseek/deepseek-flash`, rate-limit fallback `deepseek/deepseek-flash` (not used in this run), IMDb from the Databricks SQL warehouse, two questions in parallel, no other load ([full results](../evals/results/20261212T014453Z_multi_critic_vertex-ai-gemini-3.5-flash.md)).

| Metric | Result |
|---|---|
| Expected run status | 13 / 16 |
| Expected analyses and cohorts | 10 / 13 |
| Findings whose numbers match their cited evidence | 44 / 47 (the other 3 were flagged and kept out of the answer) |
| Findings shown as evidence-backed | 44 / 47 |
| Injected wrong number caught by the verifier | 11 / 11 |
| Injected wrong number labelled unsupported by the critic | 11 / 11 |
| Injected causal claim labelled unsupported by the critic | 11 / 11 |
| Latency of completed runs, median / max | 66 s / 127 s |
| Model calls per run, mean | 9.1 |
| Tokens per run, mean | about 25,000 |
| Calls served by the fallback model | 0 |

The three failed questions stopped when the live Bangumi API timed out (`ReadTimeout`) while their cohorts were being resolved; no model call failed. The run before the critic moved to DeepSeek ([2026-12-11 13:32 UTC](../evals/results/20261211T133253Z_vertex-ai-gemini-3.5-flash.md), Gemini for every role) ended 14 / 16 with 51 / 55 findings verified and a median latency of 101 s; its two failures were provider rate limits. The run before that ([13:14 UTC](../evals/results/20261211T131406Z_vertex-ai-gemini-3.5-flash.md)), before provider retries and the separate critic budget were added, ended 13 / 16 with 49 / 50 findings verified.

Every injected error was caught, wrong numbers written by the model were flagged instead of shown as findings, and the out-of-scope and ambiguous questions ended without tool calls. Latency is the weak point: agent mode takes one to two minutes per question and depends on provider quota. The deterministic mode is the fast path.

## What earlier runs showed and what changed

- The first run matched expected plans by cohort *label*. The model often names cohorts in its own words ("Summer 2025"), so correct plans were scored as wrong. The API now returns the resolved cohort definitions and the evaluation checks those.
- A whole-year Bangumi question timed out at 150 seconds (twelve monthly API windows plus about ten model calls). The agent timeout is now 210 seconds and Bangumi months load with four concurrent requests.
- A run at four parallel questions, alongside other load on the same model quota, timed out on six questions; one failure surfaced as an SDK `UserError` that turned out to wrap a provider HTTP 429. Agent calls now retry with backoff through LiteLLM, failures are logged with their cause and completed steps, and the critic has its own time budget: if it runs out, the run is returned with a caveat instead of failing.
- Provider quota caused the failures of 2026-12-11. A call that Gemini still rate-limits after retries now goes to DeepSeek once; no call needed it in the 2026-12-12 run. That run's failures came from the Bangumi API instead.

## Limitations

- 16 questions is a small set; the metrics show whether the mechanisms work, not a population accuracy.
- "Expected analyses" accepts several reasonable plans per question and does not judge answer usefulness; there is no human rating of answer quality yet.
- The critic runs on DeepSeek and the generator on Gemini in the public demo and in the evaluation runs from 2026-12-12 on; earlier runs used Gemini for both. Each result file lists the model of every role.
