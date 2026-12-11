"""Bronze: source rows as strings, one Delta partition per snapshot.

Reading rules for the IMDb TSV files: explicit all-string schema, tab separator, quoting
disabled (titles contain bare double quotes, and IMDb does not quote fields), and the
literal ``\\N`` kept as-is so silver decides what is null. The partition for a snapshot is
replaced with ``replaceWhere``, which makes re-running a snapshot idempotent.
"""

from __future__ import annotations

import time
from typing import Any

from pyspark.sql import DataFrame, SparkSession
from pyspark.sql import functions as F
from pyspark.sql.types import StringType, StructField, StructType

from imdb_lakehouse.config import PipelineConfig
from imdb_lakehouse.contract import SOURCES
from imdb_lakehouse.landing import read_manifest, snapshot_file
from imdb_lakehouse.quality import DqLog, check_columns, check_equal


def read_source(spark: SparkSession, path: str, columns: list[str]) -> DataFrame:
    schema = StructType([StructField(c, StringType(), True) for c in columns])
    return (
        spark.read.format("csv")
        .schema(schema)
        .option("sep", "\t")
        .option("header", "true")
        .option("quote", "\u0000")
        .option("mode", "PERMISSIVE")
        .load(path)
    )


def source_header(spark: SparkSession, path: str) -> list[str]:
    first = spark.read.text(path).limit(1).collect()
    return first[0][0].split("\t") if first else []


def table_exists(spark: SparkSession, name: str) -> bool:
    try:
        return bool(spark.catalog.tableExists(name))
    except Exception:  # some catalogs raise instead of returning False
        return False


def load_bronze(spark: SparkSession, config: PipelineConfig, dq: DqLog) -> dict[str, Any]:
    manifest = read_manifest(config)
    metrics: dict[str, Any] = {}
    for source_name, spec in SOURCES.items():
        started = time.perf_counter()
        info = snapshot_file(config, manifest, spec["file"])
        target = config.table("bronze", spec["bronze_table"])

        header = source_header(spark, info.path)
        dq.gate([dq.add(check_columns(target, header, spec["columns"]))])

        frame = (
            read_source(spark, info.path, spec["columns"])
            .select("*", F.col("_metadata.file_path").alias("_source_file"))
            .withColumn("_snapshot_date", F.lit(config.snapshot_date).cast("date"))
            .withColumn("_ingested_at", F.current_timestamp())
            .withColumn("_run_id", F.lit(config.run_id))
        )
        if table_exists(spark, target):
            # Replace only this snapshot's partition. INSERT ... REPLACE WHERE behaves the same on
            # open-source Delta and on Databricks (saveAsTable + replaceWhere trips an assertion in
            # Spark's in-memory catalog when a new partition value arrives).
            # INSERT matches columns by position, so select them in the table's own order.
            columns = ", ".join(f"`{c}`" for c in spark.table(target).columns)
            frame.repartition(8).createOrReplaceTempView("_bronze_incoming")
            spark.sql(
                f"INSERT INTO {target} REPLACE WHERE _snapshot_date = DATE'{config.snapshot_date}' "
                f"SELECT {columns} FROM _bronze_incoming"
            )
        else:
            frame.repartition(8).write.format("delta").partitionBy("_snapshot_date").mode("overwrite").saveAsTable(target)

        rows = spark.sql(
            f"SELECT COUNT(*) AS n FROM {target} WHERE _snapshot_date = DATE'{config.snapshot_date}'"
        ).collect()[0]["n"]
        dq.gate([dq.add(check_equal("bronze_rows_match_manifest", target, int(rows), info.data_rows,
                                    details="Bronze partition row count vs data rows counted at download."))])

        kept = [
            r["_snapshot_date"].isoformat()
            for r in spark.sql(f"SELECT DISTINCT _snapshot_date FROM {target} ORDER BY _snapshot_date DESC").collect()
        ]
        expired = kept[config.bronze_keep_snapshots:]
        if expired:
            listed = ", ".join(f"DATE'{d}'" for d in expired)
            spark.sql(f"DELETE FROM {target} WHERE _snapshot_date IN ({listed})")

        metrics[source_name] = {
            "table": target,
            "rows": int(rows),
            "manifest_rows": info.data_rows,
            "sha256": info.sha256,
            "snapshots_retained": kept[: config.bronze_keep_snapshots],
            "seconds": round(time.perf_counter() - started, 1),
        }
    return metrics
