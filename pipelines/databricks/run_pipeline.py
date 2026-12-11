# Databricks notebook source
# MAGIC %md
# MAGIC # IMDb lakehouse pipeline
# MAGIC
# MAGIC Runs one stage of `imdb_lakehouse` (bronze, silver or gold) for one landed snapshot.
# MAGIC The job defined in `databricks.yml` chains the three stages; all logic lives in the
# MAGIC `pipelines/imdb_lakehouse` package, which the CI suite also runs on open-source Spark + Delta.

# COMMAND ----------

dbutils.widgets.text("snapshot_date", "")
dbutils.widgets.text("catalog", "workspace")
dbutils.widgets.text("landing_root", "/Volumes/workspace/imdb_bronze/landing")
dbutils.widgets.text("report_dir", "/Volumes/workspace/imdb_ops/reports")
dbutils.widgets.dropdown("stage", "all", ["all", "bronze", "silver", "gold"])
dbutils.widgets.dropdown("verify_idempotent", "false", ["true", "false"])
dbutils.widgets.text("code_version", "unknown")

# COMMAND ----------

import json
import os
import sys

# This notebook lives in pipelines/databricks/; the package is one level up.
pipelines_dir = os.path.abspath(os.path.join(os.getcwd(), ".."))
if pipelines_dir not in sys.path:
    sys.path.insert(0, pipelines_dir)

from imdb_lakehouse.run import main  # noqa: E402

args = [
    "--snapshot-date", dbutils.widgets.get("snapshot_date"),
    "--landing", dbutils.widgets.get("landing_root"),
    "--catalog", dbutils.widgets.get("catalog"),
    "--stage", dbutils.widgets.get("stage"),
    "--report-dir", dbutils.widgets.get("report_dir"),
    "--code-version", dbutils.widgets.get("code_version"),
]
if dbutils.widgets.get("verify_idempotent") == "true":
    args.append("--verify-idempotent")

report = main(args, spark=spark)

# COMMAND ----------

summary = {key: report.get(key) for key in ("run_id", "snapshot_date", "stage", "status", "seconds", "dq_summary", "report_path", "engine")}
for layer in ("bronze", "silver", "gold", "idempotency"):
    if layer in report:
        summary[layer] = report[layer]
dbutils.notebook.exit(json.dumps(summary, default=str))
