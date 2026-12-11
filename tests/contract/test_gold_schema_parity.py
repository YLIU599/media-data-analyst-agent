"""The synthetic DuckDB sample has exactly the columns and types the pipeline's gold tables have."""

from __future__ import annotations

import sys

import duckdb

from tests.conftest import GOLD_SAMPLE, ROOT

sys.path.insert(0, str(ROOT / "pipelines"))
from imdb_lakehouse.contract import GOLD_SCHEMAS  # noqa: E402

DUCK = {"STRING": "VARCHAR", "INT": "INTEGER", "BIGINT": "BIGINT", "DOUBLE": "DOUBLE", "DATE": "DATE"}


def test_sample_gold_matches_pipeline_contract():
    con = duckdb.connect()
    for table, columns in GOLD_SCHEMAS.items():
        described = con.execute(f"DESCRIBE SELECT * FROM read_parquet('{(GOLD_SAMPLE / (table + '.parquet')).as_posix()}')").fetchall()
        actual = [(row[0], row[1]) for row in described]
        expected = [(name, DUCK[sql_type]) for name, sql_type in columns]
        assert actual == expected, table


def test_sample_is_marked_synthetic():
    readme = (GOLD_SAMPLE / "README.md").read_text(encoding="utf-8")
    assert "not** IMDb records" in readme
    titles = duckdb.connect().execute(
        f"SELECT COUNT(*) FROM read_parquet('{(GOLD_SAMPLE / 'title_ratings.parquet').as_posix()}') WHERE primary_title NOT LIKE 'Synthetic Title %'"
    ).fetchone()[0]
    assert titles == 0
