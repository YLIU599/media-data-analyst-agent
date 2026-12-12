# IMDb lakehouse pipeline

Code: [`pipelines/imdb_lakehouse`](../pipelines/imdb_lakehouse). Job definition: [`databricks.yml`](../databricks.yml).
The same package runs on Databricks serverless compute and, in CI, on open-source Spark 3.5 with Delta Lake 3.3.

## Input

IMDb's non-commercial datasets are full daily snapshots without a change feed. The pipeline uses two files:

| File | Columns | Rows (2026-12-11 snapshot) |
|---|---|---|
| `title.basics.tsv.gz` | tconst, titleType, primaryTitle, originalTitle, isAdult, startYear, endYear, runtimeMinutes, genres | 13,058,755 |
| `title.ratings.tsv.gz` | tconst, averageRating, numVotes | 1,742,178 |

[`pipelines/imdb_lakehouse/download.py`](../pipelines/imdb_lakehouse/download.py) (used by the job's land task and by [`scripts/imdb_download.py`](../scripts/imdb_download.py)) streams both files into a landing folder `imdb/snapshot_date=YYYY-MM-DD/` and writes `_manifest.json` with each file's Last-Modified time, byte size, SHA-256, header and data-row count. On Databricks the landing folder is the Unity Catalog volume `/Volumes/<catalog>/imdb_bronze/landing`. The raw files are never committed to the repository.

Reading rules: an explicit all-string schema, tab separator, quoting disabled (titles contain bare double quotes and IMDb never quotes fields), and the literal `\N` kept in bronze so silver decides what is null.

## Tables

| Table | Grain / key | Notes |
|---|---|---|
| `imdb_bronze.title_basics_raw`, `title_ratings_raw` | source row x `_snapshot_date` | Source columns as strings plus `_source_file`, `_ingested_at`, `_run_id`. Partitioned by snapshot; the last two snapshots are kept. |
| `imdb_silver.titles` | `tconst` | `title_type`, `primary_title`, `original_title`, `is_adult`, `start_year`, `end_year`, `runtime_minutes`, `genres` (sorted array) |
| `imdb_silver.title_ratings` | `tconst` | `average_rating` (1-10), `num_votes` |
| both silver tables | | `row_hash` over the business columns, `is_active`, `first_seen_snapshot`, `last_changed_snapshot`, `removed_snapshot`, `_updated_at`, `_run_id` |
| `imdb_silver.quarantine` | rejected source row | `table_name`, `tconst`, `reason`, `raw_record` (JSON), `snapshot_date`, `run_id` |
| `imdb_gold.title_ratings` | `tconst` | Active, non-adult titles with a start year and an active rating; adds `decade`, `genres_csv`, `votes_band_min`, `snapshot_date` |
| `imdb_gold.title_genres` | (`tconst`, `genre`) | Bridge table for genre filters |
| `imdb_gold.rating_summary_by_year` | start year x title type x vote band | `n_titles`, `sum_votes`, `sum_rating`, `sum_rating_x_votes` |
| `imdb_gold.rating_summary_by_year_genre` | + genre | Same measures; a title counts once per genre |
| `imdb_ops.pipeline_runs`, `imdb_ops.dq_results` | run; run x check | Status, timings, metrics JSON, code version; every check with observed value and threshold |

Vote bands (0, 100, 1,000, 10,000, 100,000) let the app filter by "at least N votes" on the summary tables: `votes_band_min >= :min_votes` is exactly `num_votes >= :min_votes` when `min_votes` is a band boundary, which is why the API only accepts those values. Summary tables store sums rather than means so any year range can be aggregated correctly.

## Stages

1. **Bronze.** Check the file header, read the snapshot, write its partition with `replaceWhere`, and compare the partition row count with the manifest.
2. **Silver.** Normalise types (`try_cast`, so ANSI mode never fails on a dirty value), split rows that break hard rules into quarantine (malformed `tconst`, rating outside 1-10, negative votes, duplicate keys), and materialise the staged snapshot once. Gates run here; then the `MERGE` (see below). Values that fail soft rules (unparseable year, year outside 1870 to now + 10) are set to null and counted.
3. **Gold.** `CREATE OR REPLACE TABLE ... AS SELECT` for the four serving tables, then reconciliation checks.

On Databricks the job runs twice a day: a land task downloads the snapshot or skips the run when the source has not changed (see the [runbook](runbook.md#scheduled-runs)), then the three stages run as dependent tasks on serverless compute; locally and in CI, `python -m imdb_lakehouse.run --stage all` runs them in one process.

## Incremental load

```sql
MERGE INTO imdb_silver.titles AS t
USING imdb_silver._staging_titles AS s
ON t.tconst = s.tconst
WHEN MATCHED AND (t.row_hash <> s.row_hash OR NOT t.is_active) THEN UPDATE SET ..., last_changed_snapshot = s.snapshot_date
WHEN NOT MATCHED THEN INSERT (...)
WHEN NOT MATCHED BY SOURCE AND t.is_active THEN UPDATE SET is_active = false, removed_snapshot = DATE'<snapshot>'
```

- New titles are inserted, changed titles updated, titles missing from the snapshot soft-deleted (never physically deleted), and titles that come back are reactivated.
- Unchanged rows are not touched, so a re-run of the same snapshot changes nothing. `--verify-idempotent` re-runs the silver merge and requires zero inserts, updates and deletes plus an unchanged table fingerprint (`bit_xor` of row hashes and the row count).
- A snapshot older than the last successfully loaded one is refused unless `--force` is given.
- Counts come from Delta's `operationMetrics` (`numTargetRowsInserted`, `numTargetRowsMatchedUpdated`, `numTargetRowsNotMatchedBySourceUpdated`) and are reconciled against a readback of the table.

This is a snapshot-diff upsert: it detects what changed between two daily files. It is not change data capture or streaming ingestion.

## Data-quality checks

| Check | When | Severity |
|---|---|---|
| Source header equals the documented columns | before bronze write | error |
| Bronze partition rows equal manifest data rows | after bronze | error |
| Staged keys unique | before merge | error |
| Quarantine ratio at most 0.1% | before merge | warn |
| Staged rows at least 90% of currently active rows (guards the soft-delete branch against a truncated file) | before merge | warn |
| Target keys unique | after merge | error |
| Active rows equal staged rows | after merge | error |
| Inserted and soft-deleted rows (readback) equal the MERGE metrics | after merge | error |
| Ratings that match an active title at least 99% | after silver | warn |
| Gold title rows equal the silver join they are built from | after gold | error |
| Summary `SUM(n_titles)` equals gold title rows (and genre rows) | after gold | error |
| Gold ratings within 1-10 | after gold | error |
| Re-run changes nothing; fingerprint unchanged | `--verify-idempotent` | error |

Error checks before the merge stop the run before any silver or gold table changes. New thresholds start as warnings and are promoted once real runs show their normal range. If a post-merge check fails, the run is marked failed and the previous table version can be restored with `RESTORE TABLE ... TO VERSION AS OF <n>` (versions are recorded in the run report).

## Tests

- [`pipelines/tests/test_merge_incremental.py`](../pipelines/tests/test_merge_incremental.py): synthetic snapshots v1 and v2 with known inserts, updates, soft deletes, a reappearing rating, a quoted title and quarantined rows; asserts exact counts, idempotent re-runs, unchanged rows not rewritten, and the snapshot ordering guard.
- [`pipelines/tests/test_quality_gates.py`](../pipelines/tests/test_quality_gates.py): wrong header and row-count mismatch stop the run before silver exists; duplicate keys are quarantined; every check is logged.
- [`pipelines/tests/test_pure.py`](../pipelines/tests/test_pure.py): MERGE SQL generation and identifier validation, metric mapping, gates, configuration.

All test data is synthetic; no IMDb data is stored in the repository.
