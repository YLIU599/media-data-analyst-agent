"""Pipeline logic that does not need Spark: SQL generation, metric mapping, gates, config."""

from __future__ import annotations

import pytest
from imdb_lakehouse.config import PipelineConfig
from imdb_lakehouse.contract import GOLD_SCHEMAS, VOTE_BANDS, votes_band, votes_band_sql
from imdb_lakehouse.merge import MergeSpec, counts_from_metrics, merge_sql
from imdb_lakehouse.quality import DataQualityError, DqLog, check_columns, check_equal, check_not_shrunk, check_ratio_at_most


def test_merge_sql_has_all_three_branches():
    sql = merge_sql(MergeSpec("cat.imdb_silver.titles", "cat.imdb_silver._staging_titles", "tconst", ["title_type", "genres"]),
                    "2026-12-11", "20261211T010203Z-abc123")
    assert "WHEN MATCHED AND (t.row_hash <> s.row_hash OR NOT t.is_active) THEN UPDATE" in sql
    assert "WHEN NOT MATCHED THEN INSERT" in sql
    assert "WHEN NOT MATCHED BY SOURCE AND t.is_active THEN UPDATE SET" in sql
    assert "t.removed_snapshot = DATE'2026-12-11'" in sql
    assert "DELETE" not in sql, "rows missing from a snapshot are soft-deleted, never physically deleted"


@pytest.mark.parametrize(
    "kwargs",
    [
        {"target": "t; DROP TABLE x"},
        {"key": "tconst OR 1=1"},
    ],
)
def test_merge_sql_rejects_bad_identifiers(kwargs):
    spec = {"target": "s.t", "source_view": "s.v", "key": "tconst", "business_columns": ["a"]} | kwargs
    with pytest.raises(ValueError):
        merge_sql(MergeSpec(**spec), "2026-12-11", "run-1")


def test_merge_sql_rejects_bad_date_and_run_id():
    spec = MergeSpec("s.t", "s.v", "tconst", ["a"])
    with pytest.raises(ValueError):
        merge_sql(spec, "2026-12-11' OR '1'='1", "run-1")
    with pytest.raises(ValueError):
        merge_sql(spec, "2026-12-11", "x'; DROP")


def test_counts_from_split_metrics():
    counts = counts_from_metrics(
        {"numTargetRowsInserted": "3", "numTargetRowsMatchedUpdated": "2", "numTargetRowsNotMatchedBySourceUpdated": "1",
         "numTargetRowsUpdated": "3"},
        source_rows=10,
    )
    assert (counts.inserted, counts.updated, counts.soft_deleted, counts.unchanged) == (3, 2, 1, 5)


def test_counts_from_combined_metrics():
    counts = counts_from_metrics({"numTargetRowsInserted": "0", "numTargetRowsUpdated": "4"}, source_rows=10)
    assert (counts.updated, counts.soft_deleted) == (4, 0)


def test_gate_raises_only_on_errors():
    log = DqLog()
    warn = log.add(check_ratio_at_most("quarantine_ratio", "t", 5, 10, 0.1))
    log.gate([warn])  # warnings never stop the run
    error = log.add(check_equal("rows", "t", 9, 10))
    with pytest.raises(DataQualityError):
        log.gate([warn, error])
    assert log.failed_errors == [error]


def test_column_and_shrink_checks():
    assert check_columns("t", ["a", "b"], ["a", "b"]).passed
    assert not check_columns("t", ["a", "c"], ["a", "b"]).passed
    assert check_not_shrunk("t", 5, 0, 0.9).passed  # first load
    assert not check_not_shrunk("t", 50, 100, 0.9).passed


def test_config_validation_and_names():
    config = PipelineConfig(snapshot_date="2026-12-11", landing_root="/Volumes/workspace/imdb_bronze/landing", catalog="workspace")
    assert config.table("silver", "titles") == "workspace.imdb_silver.titles"
    assert config.snapshot_dir().endswith("imdb/snapshot_date=2026-12-11")
    with pytest.raises(ValueError):
        PipelineConfig(snapshot_date="2026-13-40", landing_root="x")
    with pytest.raises(ValueError):
        PipelineConfig(snapshot_date="2026-12-11", landing_root="x", catalog="bad name")


def test_vote_bands():
    assert [votes_band(v) for v in (0, 99, 100, 999, 1000, 54321, 100000, 3_000_000)] == [0, 0, 100, 100, 1000, 10000, 100000, 100000]
    assert votes_band_sql("v").startswith("CASE WHEN v >= 100000 THEN 100000")
    assert VOTE_BANDS == sorted(VOTE_BANDS)


def test_gold_schemas_cover_serving_columns():
    columns = {c for c, _ in GOLD_SCHEMAS["title_ratings"]}
    assert {"tconst", "start_year", "title_type", "average_rating", "num_votes", "votes_band_min", "snapshot_date"} <= columns
