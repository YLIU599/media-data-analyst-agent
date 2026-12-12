# Multi-Agent Data Analyst for Media Rating Data

Ask questions about anime, movie and TV ratings in plain English. An orchestrator agent hands the work to retrieval, EDA and hypothesis agents. The numbers come from Python and SQL, and a numeric verifier and a critic agent check each finding against that evidence before it is shown.

Two real data sources sit behind one interface:

- **Bangumi** (bgm.tv), an anime rating community, queried live through its public API.
- **IMDb**, served from a lakehouse built with PySpark and Delta Lake on Databricks (bronze, silver, gold) and queried through Databricks SQL with named, parameterised queries.

**Live demo:** https://media-data-analyst-agent-407136000438.us-central1.run.app (checked 2026-12-11; Bangumi is queried live, IMDb from the Databricks SQL warehouse. Agent runs take one to two minutes and are rate-limited; the serverless warehouse may need a few seconds to wake up.)

There are two modes. In agent mode you type a question. In deterministic mode ("Build a plan" in the UI) you pick the source, cohorts and analyses in a form, and the same tools run with no model calls, so it returns in seconds.

![Analysis view: findings with evidence IDs, exploratory hypotheses and charts](docs/images/analysis-view.png)

## Architecture

```mermaid
flowchart LR
  UI[React + TypeScript UI] -->|REST /api/v2| API[FastAPI]
  API --> ORC[Orchestrator agent]
  API --> DET[Deterministic plan mode]
  ORC -->|agent as tool| RET[Retrieval specialist]
  ORC -->|agent as tool| EDA[EDA specialist]
  ORC -->|agent as tool| HYP[Hypothesis specialist]
  RET --> EXE[Analysis executor: pandas / SQL]
  EDA --> EXE
  DET --> EXE
  EXE --> BGM[BangumiSource] --> BAPI[(Bangumi API)]
  EXE --> IMDB[ImdbSource] --> Q[Named query catalog]
  Q --> DBSQL[Databricks SQL warehouse] --> GOLD[(Delta gold tables)]
  Q -.local / CI.-> DUCK[DuckDB over a parquet extract]
  API --> VER[Numeric verifier: code] --> CRI[Critic agent]
  subgraph Lakehouse on Databricks
    LAND[Volume: daily IMDb TSV snapshot] --> BR[Bronze] --> SI[Silver: MERGE upsert] --> GOLD
  end
```

How one agent run works:

```mermaid
sequenceDiagram
  participant O as Orchestrator
  participant R as Retrieval
  participant E as EDA
  participant H as Hypothesis
  participant C as Code (executor, verifier)
  participant K as Critic
  O->>R: data needed for the question
  R->>C: resolve_cohorts(source, cohorts)
  C-->>R: datasets D1..Dn with provenance
  O->>E: what to examine
  E->>C: analysis tools
  C-->>E: evidence E1..En (code-assigned IDs)
  E-->>O: findings citing evidence IDs (code assigns F1..Fn)
  O->>H: explanations worth testing (findings injected by code)
  H-->>O: hypotheses H1..Hn
  O-->>C: answer + selected findings
  C->>C: check every number against the cited evidence
  C->>K: findings, hypotheses, evidence table, numeric check
  K-->>C: per-claim labels (never rewrites)
```

The orchestrator decides scope and delegates. Code assigns the IDs and passes data to each specialist directly, so no model copies numbers from another model's output. Code also runs the hypothesis step if the orchestrator skips it, and runs the critic on every run.

## Checks on the output

| Mechanism | What it does |
|---|---|
| Deterministic tools | Counts, means, medians, quantiles, trends and gap scores are computed in pandas or SQL and stored as evidence items with IDs. The models are told to quote these values, not to compute their own. |
| Typed outputs | Every agent returns a Pydantic model (OpenAI Agents SDK `output_type`); findings must cite evidence IDs. |
| Numeric verifier | Code extracts each number from a statement and checks it is a correct rounding of a value in the evidence that statement cites. A wrong digit moves the finding to "flagged", even if the critic approved it. |
| Critic | A separate agent on a different vendor's model (DeepSeek; the other agents use Gemini) labels each finding (supported, partially supported, unsupported) and each hypothesis (plausible, overreach, contradicted) against the evidence table. It cannot rewrite claims. If the critic fails, the run says so and findings rest on the numeric check alone. |
| Findings vs hypotheses | Observations and explanations are different fields in the response. Hypotheses are always labelled "exploratory, not validated" and come with a concrete test. |
| Provenance | Every dataset records the backend, API calls or query ID with parameters, snapshot date, coverage and truncation. |

## Data sources

| | Bangumi | IMDb |
|---|---|---|
| Access | Live public API (`/v0/subjects`), cached for 6 hours | Gold Delta tables via Databricks SQL (DuckDB over a parquet extract locally) |
| Cohorts | Anime seasons, or whole years | Start-year range, title type, genre, minimum votes |
| Score | Mean user rating, 1-10 | IMDb weighted average rating, 1-10 |
| Popularity | Number of users who rated | Number of votes |
| Retrieval shape | Whole cohort fetched, analysed in pandas | Aggregates pushed down to SQL; bounded title samples only |

The two platforms define their metrics differently, so one analysis uses one source and the system refuses cross-platform numeric comparisons. There is no entity matching between Bangumi and IMDb titles.

## IMDb lakehouse

IMDb publishes full daily snapshots of `title.basics` (about 13 million rows) and `title.ratings` (about 1.7 million rows) with no change feed. The pipeline in [`pipelines/imdb_lakehouse`](pipelines/imdb_lakehouse) turns them into serving tables:

| Layer | Tables | Grain and key | Load |
|---|---|---|---|
| Bronze | `title_basics_raw`, `title_ratings_raw` | Source row x snapshot, all strings | Partition per snapshot, replaced with `replaceWhere` (re-runs are idempotent) |
| Silver | `titles`, `title_ratings`, `quarantine` | One row per `tconst` | Typed and validated; `MERGE` upsert on a hash of the business columns |
| Gold | `title_ratings`, `title_genres`, `rating_summary_by_year(_genre)` | Title; title x genre; year x type x vote band | Rebuilt from silver each run |

IMDb has no change feed, so each load diffs the new snapshot against silver:

```sql
MERGE INTO imdb_silver.titles t USING staged s ON t.tconst = s.tconst
WHEN MATCHED AND (t.row_hash <> s.row_hash OR NOT t.is_active) THEN UPDATE ...   -- changed or returning
WHEN NOT MATCHED THEN INSERT ...                                                  -- new title
WHEN NOT MATCHED BY SOURCE AND t.is_active THEN UPDATE SET is_active = false ...   -- gone from snapshot
```

Unchanged rows are not rewritten, so re-running a snapshot inserts, updates and deletes nothing; a test asserts this on every CI run.

Data-quality gates run before and after the merge: source header, bronze row count against the download manifest, key uniqueness, quarantine ratio, a truncated-snapshot guard for the soft-delete branch, readback reconciliation of MERGE metrics, ratings-to-titles join coverage, and gold-to-silver reconciliation. Error-level failures before the merge stop the run before silver changes. Every run writes `imdb_ops.pipeline_runs`, `imdb_ops.dq_results` and a JSON report with counts only. Details: [docs/data-pipeline.md](docs/data-pipeline.md).

Models do not write SQL. [`app/sources/imdb/queries.py`](app/sources/imdb/queries.py) renders a fixed set of SELECT statements over allowlisted gold tables, with identifiers from code, values as bound parameters and a literal LIMIT; every statement is re-validated before execution and the rules are covered by tests.

## Design decisions and trade-offs

- **Agents as tools rather than handoffs.** The orchestrator keeps control, so code can make sure the hypothesis and critic steps run. This costs about ten model calls per question (one to two minutes); deterministic mode answers the same plans without a model.
- **The critic labels findings instead of rewriting them.** A rewrite would need its own review. Labels keep cost and latency predictable and show what was flagged and why.
- **Code verifier before the critic.** Checking numbers in code is exact and cheap. The critic handles what code cannot judge, such as overstatement, causal wording and missing caveats.
- **Aggregation in SQL for IMDb.** Means, medians and trends over millions of titles come from sums and value counts in SQL; only small results reach Python.
- **Databricks for the platform, not the data size.** IMDb's non-commercial files are about 13 million titles and fit on one machine; the local backend runs the same queries on DuckDB. Databricks is used for Delta MERGE with table history, job runs with a run history, and a SQL warehouse the deployed app can query.
- **Merge silver, rebuild gold.** Silver keeps history (first seen, last changed, soft deletes), so it is merged. Gold is small and fully derived, so it is rebuilt each run.
- **Generated API types.** Pydantic models produce the OpenAPI document, which produces the TypeScript types; CI fails if they drift apart.

More in [docs/decisions.md](docs/decisions.md).

## Evaluation

16 questions (7 on Bangumi, 5 on IMDb, 4 edge cases) are run in agent mode against the real models (Gemini for the orchestrator and specialists, DeepSeek for the critic), the live Bangumi API and the Databricks SQL warehouse. Latest run, 2026-12-12:

| Measure | Result |
|---|---|
| Runs that ended in the expected status | 13 / 16 (the other three stopped on Bangumi API timeouts) |
| Findings whose numbers all match the evidence they cite | 44 / 47 (the other 3 were flagged) |
| Injected wrong number caught by the verifier, and by the critic | 11 / 11 and 11 / 11 |
| Injected causal claim labelled unsupported by the critic | 11 / 11 |
| Latency of completed runs, median | 66 s |

Configuration comparison on 40 questions (2026-12-12, same models and checks, answer quality scored by DeepSeek against a fixed rubric, not checked by a person):

| Configuration | Findings with verified numbers | Injected errors caught | Model calls | Tokens | Median latency | Answer quality (1-5) |
|---|---|---|---|---|---|---|
| Multi-agent + critic (the app) | 94% | 56 / 56 | 9.7 | 27,000 | 51 s | 4.65 |
| Single agent + critic | 78% | 55 / 55 | 6.6 | 44,000 | 54 s | 4.47 |
| Multi-agent, no critic | 92% | 25 / 54 | 9.0 | 24,000 | 43 s | 4.44 |

The single agent made fewer calls but used more tokens and wrote more findings with wrong numbers; without the critic, injected causal claims went through. A second model re-scored 10 answers without seeing the configuration: it was within one point of DeepSeek on all 10, but scored the app's 4 answers 0.5 lower on average, so the answer-quality gap is uncertain.

Method, per-question results and limitations: [docs/evaluation.md](docs/evaluation.md).

## Verification status

| Capability | Status |
|---|---|
| Full IMDb snapshot through bronze, silver (MERGE) and gold on Databricks; 27 data-quality check results, all passed | Verified on Databricks (13.1M + 1.7M rows, 2026-12-11) |
| Idempotent re-run of a snapshot (no inserts, updates or deletes) | Verified on Databricks; tested in CI |
| Incremental MERGE across two snapshots (inserts, updates, soft deletes) | Verified on Databricks (2026-12-11 to 2026-12-12 snapshots: titles 2,079 / 1,422 / 39, ratings 284 / 69,355 / 19; re-run changed nothing); tested in CI |
| Scheduled job (twice a day) with an email on failure | Running since 2026-12-12; a failed run's email was received |
| Agents answering questions from IMDb gold tables via Databricks SQL | Verified (live demo and local runs) |
| Agent workflow, numeric verifier, critic, SQL boundary, v1 parity | Tested in CI; measured against the real model in [evals](docs/evaluation.md) |
| Critic on a second vendor's model (DeepSeek), shown per agent in each run | Verified on the live demo (2026-12-12) |
| Deployment | Cloud Run, one instance (2026-12-12) |

See [docs/verification-status.md](docs/verification-status.md) for evidence links.

## Code map

| To see | Open |
|---|---|
| Agent wiring, extractors, critic, typed outputs | [`app/agents/service.py`](app/agents/service.py), [`app/agents/prompts.py`](app/agents/prompts.py) |
| Numeric verifier | [`app/agents/verifier.py`](app/agents/verifier.py) |
| Analysis operations and evidence IDs | [`app/analysis/executor.py`](app/analysis/executor.py), [`app/analysis/state.py`](app/analysis/state.py) |
| Status rules for findings and hypotheses | [`app/analysis/assemble.py`](app/analysis/assemble.py) |
| Source interface, Bangumi, IMDb | [`app/sources/`](app/sources) |
| SQL boundary | [`app/sources/imdb/queries.py`](app/sources/imdb/queries.py), [`tests/contract/test_query_guard.py`](tests/contract/test_query_guard.py) |
| Lakehouse pipeline | [`pipelines/imdb_lakehouse/`](pipelines/imdb_lakehouse), [`databricks.yml`](databricks.yml) |
| API contract | [`app/contracts/`](app/contracts), [`frontend/openapi.json`](frontend/openapi.json) |
| Frontend | [`frontend/src/`](frontend/src) |

## Run locally

Requires Python 3.11 and [uv](https://docs.astral.sh/uv/). Without any credentials you get the Bangumi source and a small **synthetic** IMDb sample (labelled as such in the UI), plus deterministic mode.

```bash
uv sync --extra dev
cp .env.example .env
uv run uvicorn app.main:app --reload          # API on http://127.0.0.1:8000
cd frontend && npm ci && npm run dev           # UI on http://127.0.0.1:5173
uv run pytest                                  # backend tests
```

Agent mode needs a LiteLLM-supported model. The default is Gemini 3.5 Flash on Vertex AI (`gcloud auth application-default login`, then set `VERTEX_PROJECT`); `MODEL_CRITIC` and `MODEL_FALLBACK` can point the critic and the rate-limit fallback at another provider, such as DeepSeek with `DEEPSEEK_API_KEY`. In the public demo, agent-mode questions are sent to Google Vertex AI and to DeepSeek; deterministic mode sends nothing to a model provider. To query real IMDb data, run the pipeline on Databricks and set the `DATABRICKS_*` variables; see [docs/runbook.md](docs/runbook.md).

## Limitations

- Bangumi months are fetched in Bangumi's rank order and capped (100 titles per month by default); coverage and truncation are reported, but large months are a top-ranked subset.
- IMDb gap analysis uses the most-voted titles of a cohort (500 by default), flagged as a top-k sample.
- The critic is a model and can miss problems; the numeric verifier checks numbers, not meaning.
- IMDb snapshots are diffed day to day; changes inside a day are not visible.

## History

Version 1.0 analysed Bangumi seasons only and is kept at tag [`v1.0-bangumi`](https://github.com/YLIU599/media-data-analyst-agent/tree/v1.0-bangumi). The current version keeps its score-popularity gap analysis; a golden test checks that it reproduces the v1.0 numbers exactly.

## Data attribution

Information courtesy of IMDb (https://www.imdb.com). Used with permission. IMDb data is used for non-commercial purposes; no IMDb data files are stored in this repository. Bangumi data comes from the public [bgm.tv API](https://bangumi.github.io/api/).
