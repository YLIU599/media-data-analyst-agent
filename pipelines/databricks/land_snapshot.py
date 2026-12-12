# Databricks notebook source
# MAGIC %md
# MAGIC # Land the IMDb snapshot
# MAGIC
# MAGIC First task of the job. Downloads the current IMDb snapshot into the landing volume, or
# MAGIC decides there is nothing new to load. It passes `action` and `snapshot_date` to the
# MAGIC later tasks as task values. Logic: `pipelines/imdb_lakehouse/land.py`.

# COMMAND ----------

dbutils.widgets.text("snapshot_date", "")
dbutils.widgets.text("catalog", "workspace")
dbutils.widgets.text("landing_root", "/Volumes/workspace/imdb_bronze/landing")
dbutils.widgets.text("code_version", "unknown")

# COMMAND ----------

import json
import os
import sys

pipelines_dir = os.path.abspath(os.path.join(os.getcwd(), ".."))
if pipelines_dir not in sys.path:
    sys.path.insert(0, pipelines_dir)

from imdb_lakehouse.land import land  # noqa: E402

result = land(
    spark,
    landing_root=dbutils.widgets.get("landing_root"),
    catalog=dbutils.widgets.get("catalog"),
    requested_date=dbutils.widgets.get("snapshot_date").strip(),
    code_version=dbutils.widgets.get("code_version"),
)
dbutils.jobs.taskValues.set(key="action", value=result["action"])
dbutils.jobs.taskValues.set(key="snapshot_date", value=result["snapshot_date"])

# COMMAND ----------

dbutils.notebook.exit(json.dumps(result, default=str))
