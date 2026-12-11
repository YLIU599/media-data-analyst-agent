"""Run the IMDb lakehouse pipeline for one landed snapshot.

    python -m imdb_lakehouse.run --snapshot-date 2026-12-11 --landing /path/to/landing \
        [--catalog workspace] [--stage all|bronze|silver|gold] [--verify-idempotent] \
        [--force] [--report-dir DIR] [--code-version SHA]

On Databricks the notebook pipelines/databricks/run_pipeline.py calls ``main`` with the
runtime's SparkSession. Exit status is non-zero when an error-level quality check fails.
"""

from __future__ import annotations

import argparse
import os
import time
import uuid
from dataclasses import replace
from datetime import datetime, timezone
from typing import Any

from imdb_lakehouse.bronze import load_bronze
from imdb_lakehouse.config import PipelineConfig
from imdb_lakehouse.gold import build_gold
from imdb_lakehouse.quality import DataQualityError, DqLog, check_equal
from imdb_lakehouse.runlog import ensure_schemas, last_successful_snapshot, write_report, write_run
from imdb_lakehouse.session import engine_info, get_spark
from imdb_lakehouse.silver import load_silver, silver_checksum


class SnapshotOrderError(RuntimeError):
    pass


def parse_args(argv: list[str] | None) -> PipelineConfig:
    parser = argparse.ArgumentParser(description="IMDb bronze/silver/gold pipeline")
    parser.add_argument("--snapshot-date", required=True)
    parser.add_argument("--landing", required=True)
    parser.add_argument("--catalog", default=None)
    parser.add_argument("--stage", default="all", choices=["all", "bronze", "silver", "gold"])
    parser.add_argument("--verify-idempotent", action="store_true")
    parser.add_argument("--force", action="store_true", help="Allow loading a snapshot older than the last successful one.")
    parser.add_argument("--report-dir", default=None)
    parser.add_argument("--code-version", default=os.environ.get("GIT_SHA", "unknown"))
    args = parser.parse_args(argv)
    return PipelineConfig(
        snapshot_date=args.snapshot_date,
        landing_root=args.landing,
        catalog=args.catalog or None,
        stage=args.stage,
        verify_idempotent=args.verify_idempotent,
        force=args.force,
        report_dir=args.report_dir,
        code_version=args.code_version,
    )


def run(config: PipelineConfig, spark=None) -> dict[str, Any]:
    spark = spark or get_spark()
    started_at = datetime.now(timezone.utc)
    clock = time.perf_counter()
    dq = DqLog()
    report: dict[str, Any] = {
        "run_id": config.run_id,
        "snapshot_date": config.snapshot_date,
        "stage": config.stage,
        "catalog": config.catalog,
        "code_version": config.code_version,
        "engine": engine_info(spark),
        "started_at": started_at.isoformat(),
    }
    status = "failed"
    try:
        ensure_schemas(spark, config)
        previous = last_successful_snapshot(spark, config)
        report["previous_snapshot"] = previous
        if previous and config.snapshot_date < previous and not config.force:
            raise SnapshotOrderError(
                f"Snapshot {config.snapshot_date} is older than the last loaded snapshot {previous}; use --force to override."
            )
        if config.stage in ("all", "bronze"):
            report["bronze"] = load_bronze(spark, config, dq)
        if config.stage in ("all", "silver"):
            report["silver"] = load_silver(spark, config, dq)
            if config.verify_idempotent:
                report["idempotency"] = verify_idempotent(spark, config, dq)
        if config.stage in ("all", "gold"):
            report["gold"] = build_gold(spark, config, dq)
        status = "succeeded" if not dq.failed_errors else "failed"
    except (DataQualityError, SnapshotOrderError) as exc:
        report["error"] = str(exc)
        raise
    finally:
        finished_at = datetime.now(timezone.utc)
        report["status"] = status
        report["finished_at"] = finished_at.isoformat()
        report["seconds"] = round(time.perf_counter() - clock, 1)
        report["dq"] = [r.as_row(config.run_id, config.snapshot_date) for r in dq.results]
        report["dq_summary"] = {
            "checks": len(dq.results),
            "failed_errors": len(dq.failed_errors),
            "failed_warnings": sum(1 for r in dq.results if r.severity == "warn" and not r.passed),
        }
        try:
            write_run(spark, config, status=status, started_at=started_at, finished_at=finished_at, report=report, dq=dq)
        except Exception as log_exc:  # never hide the original failure behind a logging failure
            report["runlog_error"] = str(log_exc)
        report["report_path"] = write_report(config, report)
    return report


def verify_idempotent(spark, config: PipelineConfig, dq: DqLog) -> dict[str, Any]:
    """Re-run the silver MERGE for the same snapshot and require zero changes."""
    tables = {name: config.table("silver", name) for name in ("titles", "title_ratings")}
    before = {name: silver_checksum(spark, table) for name, table in tables.items()}
    # The rerun gets its own run id so its readback checks only see rows it touched.
    rerun_config = replace(config, run_id=f"{config.run_id.rsplit('-', 1)[0]}-{uuid.uuid4().hex[:6]}")
    rerun = load_silver(spark, rerun_config, DqLog())
    after = {name: silver_checksum(spark, table) for name, table in tables.items()}

    outcome: dict[str, Any] = {"rerun_id": rerun_config.run_id}
    for name in tables:
        changes = rerun[name]["inserted"] + rerun[name]["updated"] + rerun[name]["soft_deleted"]
        dq.add(check_equal("rerun_changes_nothing", tables[name], changes, 0,
                           details="Re-running the same snapshot must insert, update and delete nothing."))
        dq.add(check_equal("rerun_checksum_stable", tables[name], after[name], before[name]))
        outcome[name] = {"inserted": rerun[name]["inserted"], "updated": rerun[name]["updated"],
                         "soft_deleted": rerun[name]["soft_deleted"], "checksum_stable": after[name] == before[name]}
    return outcome


def main(argv: list[str] | None = None, spark=None) -> dict[str, Any]:
    return run(parse_args(argv), spark=spark)


if __name__ == "__main__":
    result = main()
    print(f"status={result['status']} run_id={result['run_id']} report={result.get('report_path')}")
    raise SystemExit(0 if result["status"] == "succeeded" else 1)
