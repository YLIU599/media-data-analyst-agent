# Design decisions

Short records of the choices that shape the system: what was chosen, why, and what was given up.

### 1. One analysis, one source; no cross-platform matching
Bangumi scores and IMDb ratings are defined differently (a plain mean of user ratings versus IMDb's weighted average) and the platforms' audiences differ in size by orders of magnitude. Comparing their numbers would be misleading, and matching titles across them is an entity-resolution project of its own. Each source declares its capabilities and metric definitions; a run is locked to one source and the orchestrator is told to explain the limitation when asked for a cross-platform comparison.

### 2. Two retrieval shapes behind one interface
Bangumi cohorts are small (a season is at most a few hundred titles), so the source fetches the whole cohort and every statistic is computed in pandas. IMDb cohorts can hold hundreds of thousands of titles, so aggregates are pushed down to SQL as additive sums and value counts, and only bounded title samples come back. `ItemsBackedSource` derives every view from items; `ImdbSource` implements each view as a query. The executor does not know the difference.

### 3. Agents as tools rather than handoffs
With handoffs, control passes to the specialist and the code cannot guarantee that later steps run. With agents as tools, the orchestrator stays in charge, and code can run the hypothesis step if the orchestrator skips it and always runs the critic afterwards. Cost: roughly ten model calls per question. The deterministic mode is the fast path and the baseline.

### 4. Arithmetic and SQL stay in code
Every number comes from an evidence item computed by code. IMDb queries come from a fixed catalogue with identifiers in code, values bound as parameters and a literal LIMIT; each statement is re-validated before it runs. Text-to-SQL was rejected: it is hard to bound in cost and access on a public demo, and hard to evaluate.

### 5. A code verifier before the critic
Checking that "5.81" is a rounding of 5.8071 is exact and free in code, while a model can get it wrong and costs a call. The critic handles what code cannot: overstatement, causal wording, missing caveats.

### 6. The critic labels findings and does not rewrite them
A rewritten claim would need another review, and costs and latency would become unpredictable. Labels are shown to the user, flagged findings are kept visible with reasons, and a critic failure is reported rather than treated as a pass.

### 7. Native typed outputs
A spike on Gemini 3.5 Flash (through LiteLLM) showed that the SDK's `output_type` works together with function tools, so every agent returns a Pydantic model directly. A "submit" tool with `StopAtTools` was the prepared fallback and was not needed.

### 7a. A second vendor's model for the critic, and as the rate-limit fallback
The public demo runs the orchestrator and the specialists on Gemini 3.5 Flash and the critic on DeepSeek (`deepseek/deepseek-flash` through LiteLLM), so the review is not done by the model that wrote the draft. A spike on 2026-12-11 checked three things. `output_type=CriticReport` works on DeepSeek directly, so neither the submit tool nor DeepSeek's JSON Output mode was needed. The critic took 20.1, 8.3 and 3.7 seconds with DeepSeek's default thinking mode on (5.7 seconds with it off), inside the 45 seconds kept for it, so thinking stays on. With every role on DeepSeek, two runs completed with tool calls and typed outputs, so DeepSeek can also serve as the fallback: a call that Gemini still rate-limits after LiteLLM's retries is sent to DeepSeek once (`MODEL_FALLBACK`). Each run records which model served each agent's calls (`usage.by_agent`, with a `fallback` flag), and `critic.model` is the model that produced the review. Without a DeepSeek key both settings are unset and every role uses `AGENT_MODEL`.

### 8. Snapshot-diff MERGE into silver, rebuild gold
IMDb only publishes full daily snapshots. Bronze keeps each snapshot as a partition (replaced, so re-runs are idempotent); silver is merged on a hash of the business columns with soft deletes, which keeps history (first seen, last changed, removed) and leaves unchanged rows untouched; gold is small and fully derived, so it is rebuilt. The MERGE runs as SQL text so the same code works on open-source Spark and on Databricks serverless (Spark Connect).

### 9. Data-quality gates before writes
Checks that can be evaluated before the merge (header, row counts, key uniqueness) stop the run before silver changes. The soft-delete branch is guarded against a truncated snapshot. New thresholds start as warnings until real runs show their normal range.

### 10. DuckDB as the local and CI backend for the same queries
The query catalogue only uses SQL that Databricks SQL and DuckDB share. Locally and in CI the app runs the same queries on a parquet copy of the gold tables (a synthetic sample in the repository), and the schema is tested against the pipeline's gold contract. A fallback to the local extract is always visible: the backend name is part of every dataset's provenance and shown in the UI.

### 11. React and TypeScript with generated API types
The interface has source-dependent forms, linked evidence, several result sections and many error states; components and static types pay off here. Pydantic models produce the OpenAPI document and `openapi-typescript` produces the frontend types, so the contract is checked end to end in CI. The build is served by FastAPI, so the deployment is still one container.

### 12. Rate limits before anything else on the public demo
An agent run costs real model calls. Per-IP and daily limits, together with a small Cloud Run max-instances setting, bound the spend; deterministic mode stays available when the agent budget is used up.
