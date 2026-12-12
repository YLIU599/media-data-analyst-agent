# Evaluation

Two kinds of checks, kept apart:

- **Tests** ([`tests/`](../tests), [`pipelines/tests/`](../pipelines/tests)) run on every push. Agent tests use scripted models, so they check orchestration and the code-side guarantees, not model quality.
- **Evaluation** ([`evals/`](../evals)) runs agent mode against the real model, the live Bangumi API and the IMDb gold tables on Databricks SQL. It is run by hand because it costs model calls; results are stored in [`evals/results/`](../evals/results) with a timestamp per run.

## Method

[`evals/cases.yaml`](../evals/cases.yaml) holds 40 questions. The first 16 (7 on Bangumi, 5 on IMDb and 4 edge cases: out of scope, a cross-platform comparison, an unsupported dimension, an ambiguous question) are the original set and are unchanged; 24 more (8 Bangumi, 10 IMDb, 6 edge cases such as a forecast, a causal question and an instruction inside the question) were added for the configuration comparison. Each case states the run status it should end in and, for analytical questions, which operations must produce evidence and which cohorts must be resolved (matched on the structured cohort definition, not on the display label the model chooses).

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

## Configuration comparison

The orchestrator calls its three specialists in a fixed order, so a fair question is whether the split into five agents and the critic earn their cost. [`evals/run_evals.py --config`](../evals/run_evals.py) runs the same 40 questions in three configurations with the same models, checks and concurrency, back to back:

- **Multi-agent + critic**: the app.
- **Single agent + critic**: one agent with all retrieval and analysis tools returns findings, hypotheses and the answer in one typed output ([`evals/single_agent.py`](../evals/single_agent.py), evaluation only); the same numeric verifier, critic and assembly code follow.
- **Multi-agent, no critic**: the app with the critic skipped; findings rest on the numeric verifier alone.

Answer quality is scored 1 to 5 by DeepSeek against a fixed rubric ([`evals/rubric.md`](../evals/rubric.md), [`evals/grade_answers.py`](../evals/grade_answers.py)); the grader sees the question and the user-facing output, not the configuration. No person has checked the scores; a second model re-scored 10 of the answers (see below). The table is generated by [`evals/compare.py`](../evals/compare.py) from the result files. Run on 2026-12-12 04:09 to 05:09 UTC, with IMDb from a local DuckDB copy of the gold tables exported from Databricks (snapshot 2026-12-11, row counts checked against the export), so that 120 runs did not keep the SQL warehouse busy.

<!-- comparison:start -->
| Configuration | Stopped by the Bangumi API | Expected status | Expected plan | Findings with verified numbers | Injected errors caught | Median latency | Model calls | Tokens | Answer quality (1-5, model-graded) |
|---|---|---|---|---|---|---|---|---|---|
| Multi-agent + critic (the app) | 4 | 94% (34/36) | 93% (27/29) | 94% (121/129) | 100% (56/56) | 51.3 s | 9.7 | 27291 | 4.65 (n=34, 0 failed) |
| Single agent + critic | 6 | 97% (33/34) | 100% (26/26) | 78% (108/138) | 100% (55/55) | 53.6 s | 6.6 | 43684 | 4.47 (n=34, 0 failed) |
| Multi-agent, no critic | 8 | 97% (31/32) | 100% (24/24) | 92% (117/127) | 46% (25/54) | 43.1 s | 9 | 24176 | 4.44 (n=32, 0 failed) |

Answer quality on the 28 questions that all three configurations answered: multi-agent + critic (the app) 4.64, single agent + critic 4.43, multi-agent, no critic 4.43.

40 questions per configuration, concurrency 2, IMDb backend `duckdb-gold-export-2026-12-11`. Models: orchestrator `vertex_ai/gemini-3.5-flash`, specialist `vertex_ai/gemini-3.5-flash`, critic `deepseek/deepseek-flash`, fallback `deepseek/deepseek-flash`. Expected status and plan leave out the runs the Bangumi API stopped. Injected errors: one wrong number and one causal claim per completed run, caught by the verifier or the critic. Result files: [`20261212T043202Z_multi_critic_vertex-ai-gemini-3.5-flash.json`](../evals/results/20261212T043202Z_multi_critic_vertex-ai-gemini-3.5-flash.json), [`20261212T045258Z_single_critic_vertex-ai-gemini-3.5-flash.json`](../evals/results/20261212T045258Z_single_critic_vertex-ai-gemini-3.5-flash.json), [`20261212T050907Z_multi_no_critic_vertex-ai-gemini-3.5-flash.json`](../evals/results/20261212T050907Z_multi_no_critic_vertex-ai-gemini-3.5-flash.json).
<!-- comparison:end -->

The single agent made fewer model calls but used more tokens, and 78% of its findings passed the numeric check against 94% for the multi-agent setup. Without the critic, none of the injected causal claims was caught; the verifier still caught the wrong numbers. Run status and plan accuracy were within two questions of each other. The Bangumi API timed out often during this window (4, 6 and 8 runs stopped), so the three configurations answered different subsets; the answer-quality line above compares them on the questions all three answered.

Grader check: a model from a third vendor (neither Google nor DeepSeek) scored 10 of these answers against the same rubric, without seeing the configuration or DeepSeek's score. The 10 questions were drawn at random from the 28 that all three configurations answered, with 4 answers from the app and 3 from each other configuration. The two graders gave the same score on 6 answers and were within one point on all 10 (mean absolute difference 0.4). DeepSeek scored higher on 3 of the 4 disagreements. On the app's 4 answers DeepSeek averaged 5.0 and the second grader 4.5; on the other 6 both averaged 4.5. Ten answers are too few to tell whether the app's lead in answer quality is real or partly grader leniency. Scores and reasons: [`20261212_grader_cross_check.json`](../evals/results/20261212_grader_cross_check.json).

## What earlier runs showed and what changed

- The first run matched expected plans by cohort *label*. The model often names cohorts in its own words ("Summer 2025"), so correct plans were scored as wrong. The API now returns the resolved cohort definitions and the evaluation checks those.
- A whole-year Bangumi question timed out at 150 seconds (twelve monthly API windows plus about ten model calls). The agent timeout is now 210 seconds and Bangumi months load with four concurrent requests.
- A run at four parallel questions, alongside other load on the same model quota, timed out on six questions; one failure surfaced as an SDK `UserError` that turned out to wrap a provider HTTP 429. Agent calls now retry with backoff through LiteLLM, failures are logged with their cause and completed steps, and the critic has its own time budget: if it runs out, the run is returned with a caveat instead of failing.
- Provider quota caused the failures of 2026-12-11. A call that Gemini still rate-limits after retries now goes to DeepSeek once; no call needed it in the 2026-12-12 run. That run's failures came from the Bangumi API instead.

## Limitations

- 40 questions is a small set; the metrics show whether the mechanisms work, not a population accuracy.
- "Expected analyses" accepts several reasonable plans per question and does not judge answer usefulness. Answer quality is scored by a model and has not been checked against human ratings. A second model agreed within one point on 10 answers; that shows the rubric gives similar scores across graders, not that the scores match human judgment.
- The critic runs on DeepSeek and the generator on Gemini in the public demo and in the evaluation runs from 2026-12-12 on; earlier runs used Gemini for both. Each result file lists the model of every role.
