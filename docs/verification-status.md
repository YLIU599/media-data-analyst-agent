# Verification status

What has been run, where, and the evidence. Four levels are used:

- **Implemented**: code exists and is unit-tested.
- **Tested in CI**: runs on every push in GitHub Actions (open-source Spark 3.5 + Delta 3.3 for the pipeline, synthetic data).
- **Verified on Databricks**: ran on a Databricks workspace (Free Edition, serverless compute, Spark 4.2) against real IMDb snapshots.
- **Planned**: not built yet.

| Capability | Status | Evidence |
|---|---|---|
| Bronze ingest of the full IMDb snapshot (13,058,755 + 1,742,178 rows), row counts reconciled with the download manifest | Verified on Databricks, 2026-12-11 | [run report](evidence/databricks/run_2026-12-11_20261211T084933Z-dd48f0.json) |
| Silver typing, validation, quarantine and MERGE upsert (13,058,755 titles, 1,742,178 ratings inserted on first load) | Verified on Databricks, 2026-12-11 | [run report](evidence/databricks/run_2026-12-11_20261211T085116Z-101264.json), [SQL readback incl. `DESCRIBE HISTORY`](evidence/databricks/sql_readback_2026-12-11.json) |
| Idempotent re-run of the same snapshot (0 inserts, 0 updates, 0 soft deletes; fingerprint unchanged) | Verified on Databricks, 2026-12-11; tested in CI | same silver report (`idempotency`), `DESCRIBE HISTORY` version 2 |
| Incremental MERGE across two real snapshots, 2026-12-11 to 2026-12-12 (titles: 2,079 inserted, 1,422 updated, 39 soft-deleted; ratings: 284 inserted, 69,355 updated, 19 soft-deleted; counts equal `DESCRIBE HISTORY` version 3 of each table; 27 checks passed; the idempotency re-run changed nothing) | Verified on Databricks, 2026-12-12; tested in CI on synthetic snapshots | [silver report](evidence/databricks/run_2026-12-12_20261212T103720Z-63803a.json), [SQL readback](evidence/databricks/sql_readback_2026-12-12.json), [`test_merge_incremental.py`](../pipelines/tests/test_merge_incremental.py) |
| Job that downloads a new snapshot and loads it (land, bronze, silver, gold) | Verified on Databricks, 2026-12-12, started by hand: run 141283580818848, 5 tasks, 268 s. The first attempt (run 582933095052726) failed in bronze: a job parameter named `snapshot_date` overrode the date the land task passes on, so bronze got an empty string. The job parameters were renamed and a test now rejects job parameters that share a name with a task parameter. That failed attempt left no row in `imdb_ops.pipeline_runs`, because bronze stopped before it could log | [job run](evidence/databricks/job_run_2026-12-12.json), [failed run](evidence/databricks/job_run_2026-12-12_failed_parameter_override.json), [`test_bundle.py`](../pipelines/tests/test_bundle.py) |
| Schedule and failure email | Runs at 03:17 and 15:17 UTC since 2026-12-12; a scheduled run took the skip path (run 759905265651722). The failed run 582933095052726 sent an email in the minute it ended, 10:29 UTC, naming the failed task (bronze) and the run. A scheduled run that loads a new snapshot has not happened yet | `databricks.yml`, [failed run](evidence/databricks/job_run_2026-12-12_failed_parameter_override.json) |
| Gold serving tables (1,715,867 rated titles; summaries reconciled to the title table) | Verified on Databricks, 2026-12-11 | [run report](evidence/databricks/run_2026-12-11_20261211T085344Z-dffa80.json) |
| Job run record from the platform (first load: run 930692967975409, 3 tasks, all succeeded, 287 s) | Verified on Databricks, 2026-12-11 | [job run](evidence/databricks/job_run_2026-12-11.json), exported with [`export_job_run.py`](../scripts/export_job_run.py) |
| Data-quality gates (27 checks logged to `imdb_ops.dq_results`, all passed) | Verified on Databricks; failure paths tested in CI | run reports, [`test_quality_gates.py`](../pipelines/tests/test_quality_gates.py) |
| Agents querying IMDb gold tables through Databricks SQL (named, parameterised queries) | Verified against the Databricks SQL warehouse | [decade trend run](evidence/agent-runs/imdb_movie_ratings_by_decade.json), [Drama vs Comedy run](evidence/agent-runs/imdb_drama_vs_comedy_2010s.json); the live demo queries the same warehouse |
| Agent workflow on the live Bangumi API and on IMDb (Gemini 3.5 Flash for the orchestrator and specialists, DeepSeek for the critic) | Measured with the real models | [evaluation](evaluation.md) |
| Critic on a second vendor's model, recorded per agent | Verified on the live demo, 2026-12-12: `usage.by_agent` shows Gemini for the four generating agents and `deepseek/deepseek-flash` for the critic; `critic.model` is the DeepSeek model; specialist steps carry the specialist's name | [live run](evidence/agent-runs/imdb_drama_vs_comedy_2010s_deepseek_critic.json) |
| Rate-limit fallback to DeepSeek | Tested in CI with scripted models; not triggered in the 2026-12-12 evaluation (0 fallback calls) | [`test_model_routing.py`](../tests/agents/test_model_routing.py) |
| Step progress streamed to the page while a run is in progress | Seen in the browser on the live demo, 2026-12-12; tested in CI | `frontend/src/test`, [`test_api.py`](../tests/unit/test_api.py) |
| Orchestration rules (delegation order, code-assigned IDs, a failed critic is reported rather than counted as a pass) | Tested in CI with scripted models | [`test_pipeline_fake_model.py`](../tests/agents/test_pipeline_fake_model.py) |
| Numeric verifier | Tested in CI | [`test_verifier.py`](../tests/agents/test_verifier.py) |
| SQL boundary (read-only, allowlisted tables, bound parameters, literal LIMIT) | Tested in CI | [`test_query_guard.py`](../tests/contract/test_query_guard.py) |
| v1.0 Bangumi numbers reproduced | Tested in CI (golden values generated from tag `v1.0-bangumi`) | [`test_bangumi_parity.py`](../tests/golden/test_bangumi_parity.py) |
| Frontend (React + TypeScript) and API type contract | Tested in CI | `frontend/src/test`, CI frontend job |
| Cloud Run deployment of this version | Deployed 2026-12-12 (one instance at most, `maxScale=1` read back; DeepSeek key from Secret Manager); a deterministic IMDb plan and an agent run completed on the live service | [live demo](https://media-data-analyst-agent-407136000438.us-central1.run.app) |
| Run history | Kept in process memory, not in a database. Opening a run lost to a restart shows that it is no longer stored and removes it from the browser's recent runs; tested in CI | [`app.test.tsx`](../frontend/src/test/app.test.tsx) |

The three run reports from 2026-12-11 record `code_version` `e7accb6`. Commit messages were edited after those runs; the same code (identical tree) is now commit `6849b1a`.

The IMDb sample bundled in `data/sample/imdb_gold` is synthetic (generated titles and numbers) and only serves the no-credentials quickstart and CI; the app labels it `duckdb-synthetic-sample`.
