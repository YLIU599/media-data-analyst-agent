"""Silver: typed, validated, one row per tconst, maintained by MERGE.

For each source the current bronze snapshot is normalised (``\\N`` -> NULL, try_cast
types, sorted genre arrays), hard-rule violations go to quarantine, a row hash is computed
over the business columns, and the result is merged into the silver table (merge.py).
"""

from __future__ import annotations

import time
from datetime import datetime, timezone
from typing import Any

from pyspark.sql import DataFrame, SparkSession, Window
from pyspark.sql import functions as F

from imdb_lakehouse.bronze import table_exists
from imdb_lakehouse.config import PipelineConfig
from imdb_lakehouse.contract import (
    BASICS_COLUMNS,
    RATINGS_COLUMNS,
    SILVER_META,
    SILVER_RATINGS_BUSINESS,
    SILVER_TITLES_BUSINESS,
    YEAR_MAX_AHEAD,
    YEAR_MIN,
)
from imdb_lakehouse.merge import MergeSpec, counts_from_metrics, merge_sql
from imdb_lakehouse.quality import (
    DqLog,
    DqResult,
    check_equal,
    check_not_shrunk,
    check_ratio_at_least,
    check_ratio_at_most,
)


def _null_marker(column: str):
    return F.when(F.col(column) == F.lit("\\N"), F.lit(None)).otherwise(F.col(column))


def _try_cast(column: str, sql_type: str):
    return F.expr(f"try_cast(nullif({column}, '\\\\N') AS {sql_type})")


def _row_hash(columns: list[str]):
    parts = []
    for name, sql_type in columns:
        value = F.array_join(F.col(name), ",") if sql_type.startswith("ARRAY") else F.col(name).cast("string")
        parts.append(F.coalesce(value, F.lit("<null>")))
    return F.sha2(F.concat_ws("||", *parts), 256)


def _split_valid(frame: DataFrame, problems: list[tuple[str, Any]]) -> tuple[DataFrame, DataFrame]:
    """problems: (reason, condition that marks a row as bad). First matching reason wins."""
    reason = F.lit(None).cast("string")
    for name, condition in reversed(problems):
        reason = F.when(condition, F.lit(name)).otherwise(reason)
    tagged = frame.withColumn("_reject_reason", reason)
    return tagged.where(F.col("_reject_reason").isNull()).drop("_reject_reason"), tagged.where(F.col("_reject_reason").isNotNull())


def _dedupe(frame: DataFrame) -> tuple[DataFrame, DataFrame]:
    window = Window.partitionBy("tconst").orderBy(F.col("_source_file"), F.col("_row_order"))
    ranked = frame.withColumn("_rn", F.row_number().over(window))
    return ranked.where("_rn = 1").drop("_rn"), ranked.where("_rn > 1").drop("_rn")


def _bronze_snapshot(spark: SparkSession, config: PipelineConfig, table: str) -> DataFrame:
    return (
        spark.table(config.table("bronze", table))
        .where(F.col("_snapshot_date") == F.lit(config.snapshot_date).cast("date"))
        .withColumn("_row_order", F.monotonically_increasing_id())
    )


def stage_titles(spark: SparkSession, config: PipelineConfig) -> tuple[DataFrame, DataFrame, dict[str, int]]:
    raw = _bronze_snapshot(spark, config, "title_basics_raw")
    year_max = datetime.now(timezone.utc).year + YEAR_MAX_AHEAD
    valid, rejected = _split_valid(raw, [("invalid_tconst", ~F.coalesce(F.col("tconst").rlike(r"^tt[0-9]+$"), F.lit(False)))])
    valid, duplicates = _dedupe(valid)
    start_year = _try_cast("startYear", "INT")
    end_year = _try_cast("endYear", "INT")
    runtime = _try_cast("runtimeMinutes", "INT")
    typed = valid.select(
        F.col("tconst"),
        _null_marker("titleType").alias("title_type"),
        _null_marker("primaryTitle").alias("primary_title"),
        _null_marker("originalTitle").alias("original_title"),
        (_null_marker("isAdult") == F.lit("1")).alias("is_adult"),
        F.when(start_year.between(YEAR_MIN, year_max), start_year).alias("start_year"),
        F.when(end_year.between(YEAR_MIN, year_max), end_year).alias("end_year"),
        F.when(runtime >= 0, runtime).alias("runtime_minutes"),
        F.when(F.col("genres").isNull() | (F.col("genres") == F.lit("\\N")), F.array().cast("array<string>"))
        .otherwise(F.array_sort(F.filter(F.split(F.col("genres"), ","), lambda g: g != F.lit(""))))
        .alias("genres"),
        F.col("startYear").alias("_raw_start_year"),
    )
    soft = typed.select(
        F.sum(F.when(F.col("start_year").isNull() & (F.col("_raw_start_year") != F.lit("\\N")), 1).otherwise(0)).alias("start_year_unparsed")
    ).collect()[0].asDict()
    staged = (
        typed.drop("_raw_start_year")
        .withColumn("row_hash", _row_hash(SILVER_TITLES_BUSINESS))
        .withColumn("snapshot_date", F.lit(config.snapshot_date).cast("date"))
    )
    quarantine = _quarantine_rows(rejected, duplicates, BASICS_COLUMNS, "titles", config)
    return staged, quarantine, {k: int(v or 0) for k, v in soft.items()}


def stage_ratings(spark: SparkSession, config: PipelineConfig) -> tuple[DataFrame, DataFrame, dict[str, int]]:
    raw = _bronze_snapshot(spark, config, "title_ratings_raw")
    rating = _try_cast("averageRating", "DOUBLE")
    votes = _try_cast("numVotes", "BIGINT")
    valid, rejected = _split_valid(
        raw,
        [
            ("invalid_tconst", ~F.coalesce(F.col("tconst").rlike(r"^tt[0-9]+$"), F.lit(False))),
            ("rating_out_of_range", ~F.coalesce(rating.between(1.0, 10.0), F.lit(False))),
            ("invalid_votes", ~F.coalesce(votes >= 0, F.lit(False))),
        ],
    )
    valid, duplicates = _dedupe(valid)
    staged = (
        valid.select(F.col("tconst"), rating.alias("average_rating"), votes.alias("num_votes"))
        .withColumn("row_hash", _row_hash(SILVER_RATINGS_BUSINESS))
        .withColumn("snapshot_date", F.lit(config.snapshot_date).cast("date"))
    )
    quarantine = _quarantine_rows(rejected, duplicates, RATINGS_COLUMNS, "title_ratings", config)
    return staged, quarantine, {}


def _quarantine_rows(rejected: DataFrame, duplicates: DataFrame, columns: list[str], table: str, config: PipelineConfig) -> DataFrame:
    dup = duplicates.withColumn("_reject_reason", F.lit("duplicate_key"))
    both = rejected.unionByName(dup)
    return both.select(
        F.lit(table).alias("table_name"),
        F.col("tconst"),
        F.col("_reject_reason").alias("reason"),
        F.to_json(F.struct(*[F.col(c) for c in columns])).alias("raw_record"),
        F.lit(config.snapshot_date).cast("date").alias("snapshot_date"),
        F.lit(config.run_id).alias("run_id"),
    )


def _create_silver_table(spark: SparkSession, name: str, business: list[tuple[str, str]]) -> None:
    columns = [("tconst", "STRING"), *business, *SILVER_META]
    ddl = ", ".join(f"{c} {t}" for c, t in columns)
    spark.sql(f"CREATE TABLE IF NOT EXISTS {name} ({ddl}) USING DELTA")


def _write_quarantine(spark: SparkSession, config: PipelineConfig, frame: DataFrame, table_name: str) -> int:
    target = config.table("silver", "quarantine")
    spark.sql(
        f"CREATE TABLE IF NOT EXISTS {target} (table_name STRING, tconst STRING, reason STRING, raw_record STRING, "
        f"snapshot_date DATE, run_id STRING) USING DELTA"
    )
    # Re-running a snapshot replaces its quarantine rows instead of appending duplicates.
    spark.sql(f"DELETE FROM {target} WHERE table_name = '{table_name}' AND snapshot_date = DATE'{config.snapshot_date}'")
    frame.write.format("delta").mode("append").saveAsTable(target)
    return spark.sql(
        f"SELECT COUNT(*) AS n FROM {target} WHERE table_name = '{table_name}' AND snapshot_date = DATE'{config.snapshot_date}'"
    ).collect()[0]["n"]


def _last_operation(spark: SparkSession, table: str) -> tuple[int, str, dict[str, str]]:
    row = spark.sql(f"DESCRIBE HISTORY {table} LIMIT 1").collect()[0]
    metrics = row["operationMetrics"] or {}
    return int(row["version"]), str(row["operation"]), {str(k): str(v) for k, v in dict(metrics).items()}


def merge_one(
    spark: SparkSession,
    config: PipelineConfig,
    dq: DqLog,
    *,
    name: str,
    staged: DataFrame,
    quarantine: DataFrame,
    business: list[tuple[str, str]],
    soft_counts: dict[str, int],
) -> dict[str, Any]:
    started = time.perf_counter()
    target = config.table("silver", name)
    _create_silver_table(spark, target, business)

    # Materialise the staged snapshot once, so the checks and the MERGE read identical rows
    # (serverless compute does not support cache()).
    view = config.table("silver", f"_staging_{name}")
    staged.write.format("delta").mode("overwrite").option("overwriteSchema", "true").saveAsTable(view)
    staged_rows = spark.sql(f"SELECT COUNT(*) AS n FROM {view}").collect()[0]["n"]
    distinct_keys = spark.sql(f"SELECT COUNT(DISTINCT tconst) AS n FROM {view}").collect()[0]["n"]
    quarantined = _write_quarantine(spark, config, quarantine, name)
    active_before = spark.sql(f"SELECT COUNT(*) AS n FROM {target} WHERE is_active").collect()[0]["n"]

    pre_merge: list[DqResult] = [
        dq.add(check_equal("staged_key_unique", target, int(distinct_keys), int(staged_rows))),
        dq.add(check_ratio_at_most("quarantine_ratio", target, int(quarantined), int(staged_rows + quarantined), config.quarantine_max_ratio)),
        dq.add(check_not_shrunk(target, int(staged_rows), int(active_before), config.min_staged_ratio)),
    ]
    dq.gate(pre_merge)  # nothing has been written to silver yet if this raises

    spark.sql(merge_sql(MergeSpec(target, view, "tconst", [c for c, _ in business]), config.snapshot_date, config.run_id))
    version, operation, metrics = _last_operation(spark, target)
    counts = counts_from_metrics(metrics, int(staged_rows))

    readback = spark.sql(
        f"""SELECT
              COUNT(*) AS total_rows,
              COUNT(DISTINCT tconst) AS distinct_keys,
              SUM(CASE WHEN is_active THEN 1 ELSE 0 END) AS active_rows,
              SUM(CASE WHEN first_seen_snapshot = DATE'{config.snapshot_date}' AND _run_id = '{config.run_id}' THEN 1 ELSE 0 END) AS inserted_now,
              SUM(CASE WHEN removed_snapshot = DATE'{config.snapshot_date}' AND _run_id = '{config.run_id}' THEN 1 ELSE 0 END) AS removed_now
            FROM {target}"""
    ).collect()[0].asDict()
    readback = {k: int(v or 0) for k, v in readback.items()}

    post_merge = [
        dq.add(check_equal("target_key_unique", target, readback["distinct_keys"], readback["total_rows"])),
        dq.add(check_equal("active_rows_match_snapshot", target, readback["active_rows"], int(staged_rows),
                           details="After the MERGE every staged key is active and every other key is inactive.")),
        dq.add(check_equal("merge_inserts_reconcile", target, readback["inserted_now"], counts.inserted,
                           details="Rows first seen in this run (readback) vs MERGE numTargetRowsInserted.")),
        dq.add(check_equal("merge_deletes_reconcile", target, readback["removed_now"], counts.soft_deleted,
                           details="Rows soft-deleted in this run (readback) vs MERGE not-matched-by-source updates.")),
    ]
    dq.gate(post_merge)

    return {
        "table": target,
        "staged_rows": int(staged_rows),
        "quarantined_rows": int(quarantined),
        "active_before": int(active_before),
        "inserted": counts.inserted,
        "updated": counts.updated,
        "soft_deleted": counts.soft_deleted,
        "unchanged": counts.unchanged,
        "active_after": readback["active_rows"],
        "total_rows": readback["total_rows"],
        "delta_version": version,
        "operation": operation,
        "merge_metrics": metrics,
        "soft_validation": soft_counts,
        "seconds": round(time.perf_counter() - started, 1),
    }


def load_silver(spark: SparkSession, config: PipelineConfig, dq: DqLog) -> dict[str, Any]:
    titles, titles_q, titles_soft = stage_titles(spark, config)
    ratings, ratings_q, _ = stage_ratings(spark, config)
    result = {
        "titles": merge_one(spark, config, dq, name="titles", staged=titles, quarantine=titles_q,
                            business=SILVER_TITLES_BUSINESS, soft_counts=titles_soft),
        "title_ratings": merge_one(spark, config, dq, name="title_ratings", staged=ratings, quarantine=ratings_q,
                                   business=SILVER_RATINGS_BUSINESS, soft_counts={}),
    }
    titles_table, ratings_table = config.table("silver", "titles"), config.table("silver", "title_ratings")
    coverage = spark.sql(
        f"""SELECT COUNT(*) AS ratings, SUM(CASE WHEN t.tconst IS NOT NULL THEN 1 ELSE 0 END) AS matched
            FROM {ratings_table} r LEFT JOIN {titles_table} t ON t.tconst = r.tconst AND t.is_active
            WHERE r.is_active"""
    ).collect()[0]
    dq.add(check_ratio_at_least("ratings_join_coverage", ratings_table, int(coverage["matched"] or 0),
                                int(coverage["ratings"] or 0), config.join_coverage_min))
    result["ratings_join_coverage"] = {"ratings": int(coverage["ratings"] or 0), "matched_titles": int(coverage["matched"] or 0)}
    return result


def silver_checksum(spark: SparkSession, table: str) -> int:
    """Order-independent fingerprint of (tconst, row_hash, is_active) for idempotency checks.

    XOR of per-row hashes plus the row count: independent of row order and, unlike SUM, it
    cannot overflow under ANSI mode. Keys are unique, so equal rows never cancel out.
    """
    row = spark.sql(
        f"SELECT bit_xor(xxhash64(tconst, row_hash, CAST(is_active AS STRING))) AS h, COUNT(*) AS n FROM {table}"
    ).collect()[0]
    return int(row["h"] or 0) ^ int(row["n"] or 0)


def exists(spark: SparkSession, config: PipelineConfig, name: str) -> bool:
    return table_exists(spark, config.table("silver", name))
