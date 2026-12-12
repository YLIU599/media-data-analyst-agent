# Databricks notebook source
# MAGIC %md
# MAGIC # Export the gold tables as parquet
# MAGIC
# MAGIC Writes each `imdb_gold` table to a volume folder with a `_manifest.json`. Copied down with
# MAGIC `databricks fs cp -r`, the folder can be used as `IMDB_LOCAL_GOLD_DIR`, so the app's DuckDB
# MAGIC backend runs the same queries on the real gold data. The evaluation's configuration
# MAGIC comparison uses such a copy so that its many runs do not keep the SQL warehouse busy.
# MAGIC The export holds derived aggregates and titles from IMDb data; it is not committed.

# COMMAND ----------

dbutils.widgets.text("catalog", "workspace")
dbutils.widgets.text("target", "/Volumes/workspace/imdb_ops/reports/gold_export")

# COMMAND ----------

import json

catalog = dbutils.widgets.get("catalog")
target = dbutils.widgets.get("target").rstrip("/")
tables = ["title_ratings", "title_genres", "rating_summary_by_year", "rating_summary_by_year_genre"]
rows = {}
for table in tables:
    frame = spark.table(f"{catalog}.imdb_gold.{table}")
    frame.coalesce(1).write.mode("overwrite").parquet(f"{target}/{table}")
    rows[table] = frame.count()
snapshot = spark.sql(f"SELECT MAX(snapshot_date) AS d FROM {catalog}.imdb_gold.title_ratings").collect()[0]["d"]
manifest = {"synthetic": False, "source": f"{catalog}.imdb_gold", "snapshot_date": str(snapshot), "rows": rows}
dbutils.fs.put(f"{target}/_manifest.json", json.dumps(manifest, indent=2), True)
dbutils.notebook.exit(json.dumps(manifest))
