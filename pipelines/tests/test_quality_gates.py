"""PROTECTED TEST: data-quality gates stop bad snapshots before silver or gold change.

Do not weaken, skip or delete these assertions to make CI pass.
"""

from __future__ import annotations

import gzip
import json

import pytest

pytest.importorskip("pyspark", reason="PySpark is required (pipeline CI job)")
pytest.importorskip("delta", reason="delta-spark is required (pipeline CI job)")

from imdb_lakehouse.config import PipelineConfig
from imdb_lakehouse.quality import DataQualityError
from imdb_lakehouse.run import run
from synthetic_snapshots import write_snapshot

pytestmark = pytest.mark.spark


def _config(landing, snapshot_date):
    return PipelineConfig(snapshot_date=snapshot_date, landing_root=str(landing))


def _silver_version(spark):
    return spark.sql("DESCRIBE HISTORY imdb_silver.titles LIMIT 1").collect()[0]["version"]


def test_wrong_header_stops_in_bronze(clean_lakehouse, tmp_path):
    spark = clean_lakehouse
    folder = write_snapshot(tmp_path, "2026-02-01", "v1")
    path = folder / "title.ratings.tsv.gz"
    lines = gzip.decompress(path.read_bytes()).decode().splitlines()
    lines[0] = "tconst\taverage_rating\tnumVotes"  # renamed column
    path.write_bytes(gzip.compress(("\n".join(lines) + "\n").encode()))
    with pytest.raises(DataQualityError, match="source_columns"):
        run(_config(tmp_path, "2026-02-01"), spark=spark)
    assert not spark.catalog.tableExists("imdb_silver.titles")


def test_row_count_mismatch_stops_before_silver(clean_lakehouse, tmp_path):
    spark = clean_lakehouse
    folder = write_snapshot(tmp_path, "2026-02-02", "v1")
    manifest_path = folder / "_manifest.json"
    manifest = json.loads(manifest_path.read_text())
    manifest["files"]["title.basics.tsv.gz"]["data_rows"] += 5  # pretend rows went missing in transit
    manifest_path.write_text(json.dumps(manifest))
    with pytest.raises(DataQualityError, match="bronze_rows_match_manifest"):
        run(_config(tmp_path, "2026-02-02"), spark=spark)
    assert not spark.catalog.tableExists("imdb_silver.titles")


def test_duplicate_keys_are_quarantined_not_merged(clean_lakehouse, tmp_path):
    spark = clean_lakehouse
    folder = write_snapshot(tmp_path, "2026-02-03", "v1")
    path = folder / "title.basics.tsv.gz"
    text = gzip.decompress(path.read_bytes()).decode()
    duplicate = "tt9000001\tmovie\tSynthetic Film One (dup)\tSynthetic Film One\t0\t1994\t\\N\t142\tDrama\n"
    path.write_bytes(gzip.compress((text + duplicate).encode()))
    manifest_path = folder / "_manifest.json"
    manifest = json.loads(manifest_path.read_text())
    manifest["files"]["title.basics.tsv.gz"]["data_rows"] += 1
    manifest_path.write_text(json.dumps(manifest))

    report = run(_config(tmp_path, "2026-02-03"), spark=spark)
    assert report["status"] == "succeeded"
    keys = spark.sql("SELECT COUNT(*) AS n, COUNT(DISTINCT tconst) AS d FROM imdb_silver.titles").collect()[0]
    assert keys["n"] == keys["d"] == 8
    reasons = {r["reason"] for r in spark.sql("SELECT reason FROM imdb_silver.quarantine WHERE table_name = 'titles'").collect()}
    assert reasons == {"invalid_tconst", "duplicate_key"}


def test_dq_results_are_logged(clean_lakehouse, tmp_path):
    spark = clean_lakehouse
    write_snapshot(tmp_path, "2026-02-04", "v1")
    report = run(_config(tmp_path, "2026-02-04"), spark=spark)
    names = {row["check_name"] for row in report["dq"]}
    assert {
        "source_columns",
        "bronze_rows_match_manifest",
        "staged_key_unique",
        "quarantine_ratio",
        "target_key_unique",
        "active_rows_match_snapshot",
        "merge_inserts_reconcile",
        "merge_deletes_reconcile",
        "ratings_join_coverage",
        "gold_titles_reconcile_silver",
        "summary_reconciles_titles",
        "genre_summary_reconciles",
    } <= names
    logged = spark.sql("SELECT COUNT(*) AS n FROM imdb_ops.dq_results").collect()[0]["n"]
    assert logged == len(report["dq"])
    # The synthetic snapshot has 1 of 9 ratings rejected: the quarantine ratio is recorded as a warning.
    ratio = next(r for r in report["dq"] if r["check_name"] == "quarantine_ratio" and r["table_name"].endswith("title_ratings"))
    assert ratio["severity"] == "warn" and ratio["passed"] is False
