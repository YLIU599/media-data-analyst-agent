# Runbook

## Load an IMDb snapshot on Databricks

Prerequisites: Databricks CLI logged in (`databricks auth login --host <workspace-url>`), a catalog you can create schemas in (Free Edition: `workspace`).

```bash
# One-time setup
databricks schemas create imdb_bronze workspace
databricks schemas create imdb_silver workspace
databricks schemas create imdb_gold workspace
databricks schemas create imdb_ops workspace
databricks volumes create workspace imdb_bronze landing MANAGED
databricks volumes create workspace imdb_ops reports MANAGED

# Each snapshot
uv run python scripts/imdb_download.py --landing ../_data/imdb_landing     # prints the snapshot date
D=2026-12-11
databricks fs mkdir dbfs:/Volumes/workspace/imdb_bronze/landing/imdb/snapshot_date=$D
for f in _manifest.json title.ratings.tsv.gz title.basics.tsv.gz; do
  databricks fs cp ../_data/imdb_landing/imdb/snapshot_date=$D/$f dbfs:/Volumes/workspace/imdb_bronze/landing/imdb/snapshot_date=$D/$f --overwrite
done

databricks bundle deploy
databricks bundle run imdb_lakehouse --params snapshot_date=$D,verify_idempotent=true
```

Run reports (counts only) are written to `/Volumes/workspace/imdb_ops/reports/` and can be copied down with `databricks fs cp`. Run history and every quality check are in `workspace.imdb_ops.pipeline_runs` and `workspace.imdb_ops.dq_results`.

Without Databricks, the same pipeline runs on open-source Spark (Linux or WSL with Java 17):

```bash
uv sync --extra pipeline
PYTHONPATH=pipelines uv run python -m imdb_lakehouse.run --snapshot-date $D --landing ../_data/imdb_landing --report-dir reports
```

### When a run fails

- A check failed **before** the merge: nothing in silver or gold changed. Fix the input (re-download the snapshot) and re-run.
- A check failed **after** the merge: find the previous version in the run report (`delta_version`) or `DESCRIBE HISTORY`, then `RESTORE TABLE workspace.imdb_silver.titles TO VERSION AS OF <n>` (same for `title_ratings`) and re-run the job.
- "Snapshot is older than the last loaded snapshot": the ordering guard refuses to load older data over newer data. Use `--force` only when that is intended.

## Point the app at Databricks SQL

```bash
IMDB_BACKEND=databricks
DATABRICKS_SERVER_HOSTNAME=<workspace host without https://>
DATABRICKS_HTTP_PATH=/sql/1.0/warehouses/<warehouse id>
DATABRICKS_TOKEN=<personal access token>      # keep it in .env or Secret Manager, never in git
DATABRICKS_CATALOG=workspace
IMDB_FALLBACK_TO_LOCAL=false                  # true: serve from the local extract if the warehouse is down (shown in the UI)
```

Install the extra: `uv sync --extra databricks`. A serverless warehouse can take tens of seconds to start after idling; the first query gets a longer timeout.

Access: the app only executes catalogue queries over the gold tables (single SELECT, bound parameters, literal LIMIT, allowlisted tables). On a production workspace, run it as a service principal with `USE CATALOG`, `USE SCHEMA` and `SELECT` on `imdb_gold` only. Free Edition offers personal access tokens, so there the code-level checks are the boundary.

## Deploy to Cloud Run

```powershell
./scripts/deploy_cloudrun.ps1 -Project <gcp-project>                         # IMDb from the bundled synthetic sample
./scripts/deploy_cloudrun.ps1 -Project <gcp-project> -ImdbBackend databricks `
    -DatabricksHost <host> -DatabricksHttpPath /sql/1.0/warehouses/<id>      # IMDb from Databricks SQL
```

The Databricks token is read from Secret Manager (`databricks-token`); create it once with `gcloud secrets create databricks-token --data-file=-` and grant the Cloud Run service account `roles/secretmanager.secretAccessor`. The service runs with `--max-instances 1` and the app's rate limits enabled. The limits are counted in process memory, so a single instance makes the daily cap on agent runs a cap for the whole site; with two instances each would count its own. The counters also reset when Cloud Run recycles an idle instance; that gap is accepted. Agent mode needs Vertex AI enabled in the project; Gemini 3.x models are served from the `global` location.

Health check: `GET /health` (Cloud Run reserves paths ending in `z`, so `/healthz` never reaches the app).

## Frontend types

After changing a model in `app/contracts`:

```bash
uv run python scripts/export_openapi.py frontend/openapi.json
cd frontend && npm run gen:api
```

CI fails if either file is out of date.
