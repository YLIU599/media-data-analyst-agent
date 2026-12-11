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

<!-- EVAL-RESULTS -->

## What earlier runs showed and what changed

- The first run matched expected plans by cohort *label*. The model often names cohorts in its own words ("Summer 2025"), so correct plans were scored as wrong. The API now returns the resolved cohort definitions and the evaluation checks those.
- A whole-year Bangumi question timed out at 150 seconds (twelve monthly API windows plus about ten model calls). The agent timeout is now 210 seconds and Bangumi months load with four concurrent requests.
- A run executed at four parallel questions while other load ran on the same machine and model quota timed out on six questions; the numbers reported above come from a run at two parallel questions with nothing else running. Latency under concurrent load is therefore the main open limitation of agent mode; the deterministic mode returns the same analyses in seconds.

## Limitations

- 16 questions is a small set; the metrics show whether the mechanisms work, not a population accuracy.
- "Expected analyses" accepts several reasonable plans per question and does not judge answer usefulness; there is no human rating of answer quality yet.
- The critic and the generator use the same model by default; `MODEL_CRITIC` can point the critic at a different one.
