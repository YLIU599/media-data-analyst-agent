"""PROTECTED TEST: incremental MERGE semantics and idempotency.

Do not weaken, skip or delete these assertions to make CI pass. They are the evidence for
"MERGE-based incremental loads": first load inserts everything, re-running a snapshot
changes nothing, and the next snapshot produces exact insert / update / soft-delete counts.
"""

from __future__ import annotations

import pytest

pytest.importorskip("pyspark", reason="PySpark is required (pipeline CI job)")
pytest.importorskip("delta", reason="delta-spark is required (pipeline CI job)")

from imdb_lakehouse.config import PipelineConfig
from imdb_lakehouse.run import SnapshotOrderError, run
from synthetic_snapshots import EXPECTED, write_snapshot

pytestmark = pytest.mark.spark


def _config(landing, snapshot_date, **kwargs) -> PipelineConfig:
    return PipelineConfig(snapshot_date=snapshot_date, landing_root=str(landing), **kwargs)


def _assert_silver(report, version):
    for table in ("titles", "title_ratings"):
        expected = EXPECTED[version][table]
        actual = report["silver"][table]
        for key, value in expected.items():
            actual_key = {"staged": "staged_rows", "quarantined": "quarantined_rows"}.get(key, key)
            assert actual[actual_key] == value, f"{version} {table} {key}: {actual[actual_key]} != {value}"


def test_first_load_rerun_and_incremental_snapshot(clean_lakehouse, tmp_path):
    spark = clean_lakehouse
    landing = tmp_path / "landing"
    write_snapshot(landing, "2026-01-01", "v1")
    write_snapshot(landing, "2026-01-02", "v2")

    # First snapshot: everything is inserted.
    first = run(_config(landing, "2026-01-01", report_dir=str(tmp_path / "reports")), spark=spark)
    assert first["status"] == "succeeded"
    _assert_silver(first, "v1")
    assert first["gold"]["tables"]["title_ratings"] == EXPECTED["v1"]["gold_titles"]
    print("MERGE operationMetrics (first load):", first["silver"]["titles"]["merge_metrics"])

    # Same snapshot again, with the explicit idempotency check: nothing changes.
    again = run(_config(landing, "2026-01-01", verify_idempotent=True), spark=spark)
    assert again["status"] == "succeeded"
    for table in ("titles", "title_ratings"):
        assert again["silver"][table]["inserted"] == 0
        assert again["silver"][table]["updated"] == 0
        assert again["silver"][table]["soft_deleted"] == 0
        assert again["idempotency"][table]["checksum_stable"] is True
    bronze_rows = spark.sql("SELECT COUNT(*) AS n FROM imdb_bronze.title_basics_raw").collect()[0]["n"]
    assert bronze_rows == 9, "re-running a snapshot must replace its bronze partition, not append"

    # Next snapshot: exact incremental changes.
    second = run(_config(landing, "2026-01-02"), spark=spark)
    assert second["status"] == "succeeded"
    _assert_silver(second, "v2")
    assert second["gold"]["tables"]["title_ratings"] == EXPECTED["v2"]["gold_titles"]
    print("MERGE operationMetrics (incremental):", second["silver"]["title_ratings"]["merge_metrics"])

    titles = {r["tconst"]: r for r in spark.sql("SELECT * FROM imdb_silver.titles").collect()}
    assert titles["tt9000003"]["is_active"] is False
    assert titles["tt9000003"]["removed_snapshot"].isoformat() == "2026-01-02"
    assert titles["tt9000002"]["title_type"] == "tvMovie"
    assert titles["tt9000002"]["last_changed_snapshot"].isoformat() == "2026-01-02"
    assert titles["tt9000002"]["first_seen_snapshot"].isoformat() == "2026-01-01"
    assert titles["tt9000002"]["primary_title"] == 'The "Quoted" Picture'
    assert titles["tt9000010"]["first_seen_snapshot"].isoformat() == "2026-01-02"
    assert titles["tt9000001"]["last_changed_snapshot"].isoformat() == "2026-01-01", "unchanged rows are not rewritten"
    assert titles["tt9000007"]["start_year"] is None
    assert list(titles["tt9000002"]["genres"]) == ["Action", "Crime", "Drama"]

    rating = spark.sql("SELECT average_rating, num_votes FROM imdb_silver.title_ratings WHERE tconst = 'tt9000004'").collect()[0]
    assert (rating["average_rating"], rating["num_votes"]) == (6.6, 53500)

    gold = {r["tconst"]: r for r in spark.sql("SELECT * FROM imdb_gold.title_ratings").collect()}
    assert "tt9000006" not in gold, "adult titles are excluded from gold"
    assert "tt9000003" not in gold, "soft-deleted titles are excluded from gold"
    assert gold["tt9000010"]["votes_band_min"] == 1000
    assert gold["tt9000001"]["votes_band_min"] == 100000
    assert gold["tt9000001"]["decade"] == 1990

    quarantine = spark.sql("SELECT reason, COUNT(*) AS n FROM imdb_silver.quarantine GROUP BY reason").collect()
    assert {r["reason"]: r["n"] for r in quarantine} == {"invalid_tconst": 2, "rating_out_of_range": 2}

    runs = spark.sql("SELECT status FROM imdb_ops.pipeline_runs").collect()
    assert [r["status"] for r in runs].count("succeeded") == 3

    # Loading an older snapshot after a newer one is refused unless forced.
    with pytest.raises(SnapshotOrderError):
        run(_config(landing, "2026-01-01"), spark=spark)
