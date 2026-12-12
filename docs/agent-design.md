# Agent design

## Roles

| Agent | Tools | Output (typed) | Does not |
|---|---|---|---|
| Orchestrator | the three specialists, each exposed as a tool | `OrchestratorSummary`: status, short answer, selected finding and hypothesis IDs, caveats, follow-up questions | compute, query data, or restate numbers it was not given |
| Retrieval specialist | `resolve_cohorts(source, cohorts)` | `RetrievalReport`: cohort labels, coverage notes | interpret data |
| EDA specialist | `compare_cohorts`, `rating_distribution`, `trend`, `top_titles`, `score_popularity_gap` | `EdaReport`: findings, each citing evidence IDs | do arithmetic or explain causes |
| Hypothesis specialist | none | `HypothesisReport`: hypotheses with rationale, supporting finding IDs, a concrete test, confidence | introduce numbers or claim causation |
| Critic (run by code) | none | `CriticReport`: a label and reason per finding and per hypothesis, overall verdict | rewrite anything |

All agents use the OpenAI Agents SDK with LiteLLM models. Each role reads its model from configuration (`MODEL_ORCHESTRATOR`, `MODEL_SPECIALIST`, `MODEL_CRITIC`, falling back to `AGENT_MODEL`). The default is Gemini 3.5 Flash on Vertex AI for every role. The public demo sets `MODEL_CRITIC=deepseek/deepseek-flash`, so the critic is a different vendor's model from the one that wrote the draft, and `MODEL_FALLBACK=deepseek/deepseek-flash`, which serves a call that is still rate limited after retries. The run's `usage.by_agent` lists which model served each agent's calls and marks fallback calls; `critic.model` is the model that produced the review ([decision 7a](decisions.md#7a-a-second-vendors-model-for-the-critic-and-as-the-rate-limit-fallback)).

## Who does what: code or model

| Step | Code | Model |
|---|---|---|
| Is the question in scope; which source; which cohorts | validates the choice against the source's capabilities | proposes |
| Fetch data | Bangumi client or named SQL query; records provenance | - |
| Compute statistics | pandas or SQL; every value becomes an evidence item with an ID | - |
| Describe what the numbers show | - | EDA findings citing evidence IDs |
| Check numbers in findings and in the answer | numeric verifier | - |
| Propose explanations | - | hypotheses citing finding IDs |
| Review claims | - | critic labels |
| Decide what is shown as a finding | status rules in `assemble.py` | - |

## Data flow between agents

Specialists never receive data re-typed by another model. The SDK's `input_builder` for an agent tool has no access to the run context, so each specialist uses dynamic instructions that read from the run state: the retrieval specialist sees source capabilities, the EDA specialist sees the resolved cohorts, the hypothesis specialist and the critic see the findings and the full evidence table. The orchestrator passes only a short request or focus string.

IDs are assigned by code when a tool or a specialist returns (D for datasets, E for evidence, F for findings, H for hypotheses). Models can only cite them.

## Status rules

Implemented in [`app/analysis/assemble.py`](../app/analysis/assemble.py):

- A finding is **evidence-backed** only if the numeric check is `verified` (or the finding has no numbers) and the critic labelled it supported or partially supported. Otherwise it is **flagged** and shown separately with the reason.
- If the critic fails, findings are judged on the numeric check alone and a caveat says the critic was unavailable. A missing critic is never treated as a pass.
- Hypotheses are always **exploratory**; the critic can move one to **flagged** (overreach or contradicted by the evidence).
- If the summary answer contains a number that is not in the evidence of the selected findings, it is replaced by the verified findings and a caveat is added.
- A run without any evidence is reported as `insufficient_data`.

## Numeric verifier

[`app/agents/verifier.py`](../app/agents/verifier.py) extracts numbers (thousands separators, decimals, percentages) and accepts a number only if it is a correct rounding of a value in the evidence the statement cites, to the number of decimals shown. Numbers that appear in the cited items' labels, subjects or method text (a year, a title, the 8.0 threshold of a share) are also accepted. There is no relative tolerance: on a 1-10 scale, even 0.5% would accept a wrong second decimal. Signs are compared as absolute values; direction words are the critic's job.

## Failure behaviour

| Situation | Result |
|---|---|
| Cohort not valid for the source | the tool returns structured issues; the retrieval specialist can fix them once; otherwise the run ends as `needs_clarification` |
| Source or warehouse unavailable | HTTP 503 `source_unavailable` (retryable) |
| Query timeout | HTTP 504 `query_timeout` |
| Model error, timeout or malformed output | HTTP 502 `llm_unavailable`; the UI offers deterministic mode |
| Rate limit | HTTP 429 `rate_limited` |
| Question outside the sources | `out_of_scope`, no tools called |

## Cost and latency

A typical comparison question makes about ten model calls (orchestrator turns, two to three per specialist, one critic call). In the latest evaluation run (2026-12-12), completed questions took a median of 66 seconds, with 9.1 model calls and about 25,000 tokens per run on average ([results](evaluation.md)); most of that time is model latency. The deterministic mode runs the same tools with no model calls and returns template findings in seconds.

While a run is in progress the page lists each step as it starts and finishes. `POST /api/v2/analyses/stream` returns these progress events as NDJSON in the same response and ends with the finished run. Runs are kept in process memory, so polling with a second request could reach an instance that does not have the run.

## Tests

- [`tests/agents/test_pipeline_fake_model.py`](../tests/agents/test_pipeline_fake_model.py) drives the whole workflow with scripted models (clearly a mock) over a recorded Bangumi fixture: delegation order, ID assignment, a wrong number flagged despite critic approval, critic failure not treated as a pass, the hypothesis step run by code when skipped, answer replacement, out-of-scope handling, model outage.
- [`tests/agents/test_verifier.py`](../tests/agents/test_verifier.py) covers rounding, wrong digits, citation scope and number formats.
- Model quality is measured separately by [`evals/`](../evals), which calls the real model.
