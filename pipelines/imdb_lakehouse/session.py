"""Spark session for Databricks (provided by the runtime) or local open-source Spark + Delta."""

from __future__ import annotations

import os
import tempfile


def on_databricks() -> bool:
    return "DATABRICKS_RUNTIME_VERSION" in os.environ


def get_spark(app_name: str = "imdb-lakehouse", warehouse_dir: str | None = None):
    from pyspark.sql import SparkSession

    if on_databricks():
        return SparkSession.builder.getOrCreate()

    from delta import configure_spark_with_delta_pip

    warehouse = warehouse_dir or os.path.join(tempfile.gettempdir(), "imdb_lakehouse_warehouse")
    builder = (
        SparkSession.builder.appName(app_name)
        .master("local[2]")
        .config("spark.sql.extensions", "io.delta.sql.DeltaSparkSessionExtension")
        .config("spark.sql.catalog.spark_catalog", "org.apache.spark.sql.delta.catalog.DeltaCatalog")
        .config("spark.sql.warehouse.dir", warehouse)
        .config("spark.sql.shuffle.partitions", "4")
        .config("spark.ui.enabled", "false")
        .config("spark.sql.session.timeZone", "UTC")
        # Match Databricks serverless, which runs with ANSI mode on.
        .config("spark.sql.ansi.enabled", "true")
    )
    return configure_spark_with_delta_pip(builder).getOrCreate()


def engine_info(spark) -> dict[str, str]:
    info = {"spark_version": spark.version}
    if on_databricks():
        info["databricks_runtime"] = os.environ.get("DATABRICKS_RUNTIME_VERSION", "")
        info["engine"] = "databricks"
    else:
        info["engine"] = "open-source spark + delta (local)"
    return info
