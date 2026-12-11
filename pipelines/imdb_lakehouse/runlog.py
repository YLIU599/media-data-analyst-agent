"""Run log: one row per run in imdb_ops.pipeline_runs, one row per check in imdb_ops.dq_results,
plus a JSON report (counts only, never data) for docs/evidence."""

from __future__ import annotations

import json
from datetime import date, datetime
from pathlib import Path
from typing import Any

from pyspark.sql import SparkSession
from pyspark.sql.types import BooleanType, DateType, StringType, StructField, StructType, TimestampType

from imdb_lakehouse.config import PipelineConfig
from imdb_lakehouse.quality import DqLog

RUNS_SCHEMA = StructType(
    [
        StructField("run_id", StringType()),
        StructField("snapshot_date", DateType()),
        StructField("stage", StringType()),
        StructField("status", StringType()),
        StructField("started_at", TimestampType()),
        StructField("finished_at", TimestampType()),
        StructField("metrics_json", StringType()),
        StructField("code_version", StringType()),
        StructField("engine", StringType()),
    ]
)
DQ_SCHEMA = StructType(
    [
        StructField("run_id", StringType()),
        StructField("snapshot_date", DateType()),
        StructField("check_name", StringType()),
        StructField("table_name", StringType()),
        StructField("severity", StringType()),
        StructField("passed", BooleanType()),
        StructField("observed", StringType()),
        StructField("threshold", StringType()),
        StructField("details", StringType()),
    ]
)


def ensure_schemas(spark: SparkSession, config: PipelineConfig) -> None:
    for layer in ("bronze", "silver", "gold", "ops"):
        spark.sql(f"CREATE SCHEMA IF NOT EXISTS {config.schema(layer)}")


def last_successful_snapshot(spark: SparkSession, config: PipelineConfig) -> str | None:
    table = config.table("ops", "pipeline_runs")
    try:
        # A snapshot counts as loaded once its last stage (gold, or a full run) succeeded.
        row = spark.sql(
            f"SELECT MAX(snapshot_date) AS d FROM {table} WHERE status = 'succeeded' AND stage IN ('all', 'gold')"
        ).collect()[0]
    except Exception:  # table does not exist yet
        return None
    return row["d"].isoformat() if row["d"] else None


def write_run(
    spark: SparkSession,
    config: PipelineConfig,
    *,
    status: str,
    started_at: datetime,
    finished_at: datetime,
    report: dict[str, Any],
    dq: DqLog,
) -> None:
    snapshot = date.fromisoformat(config.snapshot_date)
    run_row = [(config.run_id, snapshot, config.stage, status, started_at, finished_at,
                json.dumps(report, default=str), config.code_version, report.get("engine", {}).get("engine", ""))]
    spark.createDataFrame(run_row, RUNS_SCHEMA).write.format("delta").mode("append").saveAsTable(config.table("ops", "pipeline_runs"))
    if dq.results:
        rows = [
            (config.run_id, snapshot, r.check_name, r.table_name, r.severity, bool(r.passed), str(r.observed), str(r.threshold), r.details)
            for r in dq.results
        ]
        spark.createDataFrame(rows, DQ_SCHEMA).write.format("delta").mode("append").saveAsTable(config.table("ops", "dq_results"))


def write_report(config: PipelineConfig, report: dict[str, Any]) -> str | None:
    if not config.report_dir:
        return None
    directory = Path(config.report_dir)
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / f"run_{config.snapshot_date}_{config.run_id}.json"
    path.write_text(json.dumps(report, indent=2, default=str), encoding="utf-8")
    return str(path)
