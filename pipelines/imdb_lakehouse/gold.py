"""Gold: serving tables for the agents, rebuilt from silver on every run.

Gold is small and fully derived, so a rebuild (CREATE OR REPLACE TABLE ... AS SELECT) is
simpler and safer than merging aggregates. Adult titles and titles without a start year
are excluded. Summary tables store additive totals (counts and sums) per start year, title
type and vote band, so the app can compute means for any year range with one small query.
"""

from __future__ import annotations

import time
from typing import Any

from pyspark.sql import SparkSession

from imdb_lakehouse.config import PipelineConfig
from imdb_lakehouse.contract import votes_band_sql
from imdb_lakehouse.quality import DqLog, DqResult, check_equal


def gold_statements(config: PipelineConfig) -> dict[str, str]:
    titles = config.table("silver", "titles")
    ratings = config.table("silver", "title_ratings")
    gold_titles = config.table("gold", "title_ratings")
    gold_genres = config.table("gold", "title_genres")
    return {
        "title_ratings": f"""
            CREATE OR REPLACE TABLE {gold_titles} USING DELTA AS
            SELECT t.tconst, t.primary_title, t.original_title, t.title_type,
                   t.start_year, t.end_year, CAST(FLOOR(t.start_year / 10) * 10 AS INT) AS decade,
                   t.runtime_minutes, array_join(t.genres, ',') AS genres_csv,
                   r.average_rating, r.num_votes,
                   CAST({votes_band_sql('r.num_votes')} AS INT) AS votes_band_min,
                   DATE'{config.snapshot_date}' AS snapshot_date
            FROM {titles} t
            JOIN {ratings} r ON r.tconst = t.tconst
            WHERE t.is_active AND r.is_active
              AND NOT coalesce(t.is_adult, false)
              AND t.start_year IS NOT NULL""",
        "title_genres": f"""
            CREATE OR REPLACE TABLE {gold_genres} USING DELTA AS
            SELECT g.tconst, g.genre
            FROM (SELECT tconst, explode(genres) AS genre FROM {titles} WHERE is_active) g
            JOIN {gold_titles} tr ON tr.tconst = g.tconst""",
        "rating_summary_by_year": f"""
            CREATE OR REPLACE TABLE {config.table('gold', 'rating_summary_by_year')} USING DELTA AS
            SELECT start_year, decade, title_type, votes_band_min,
                   COUNT(*) AS n_titles, SUM(num_votes) AS sum_votes,
                   SUM(average_rating) AS sum_rating, SUM(average_rating * num_votes) AS sum_rating_x_votes
            FROM {gold_titles}
            GROUP BY start_year, decade, title_type, votes_band_min""",
        "rating_summary_by_year_genre": f"""
            CREATE OR REPLACE TABLE {config.table('gold', 'rating_summary_by_year_genre')} USING DELTA AS
            SELECT tr.start_year, tr.decade, tr.title_type, g.genre, tr.votes_band_min,
                   COUNT(*) AS n_titles, SUM(tr.num_votes) AS sum_votes,
                   SUM(tr.average_rating) AS sum_rating, SUM(tr.average_rating * tr.num_votes) AS sum_rating_x_votes
            FROM {gold_titles} tr
            JOIN {gold_genres} g ON g.tconst = tr.tconst
            GROUP BY tr.start_year, tr.decade, tr.title_type, g.genre, tr.votes_band_min""",
    }


def _scalar(spark: SparkSession, sql: str) -> int:
    value = spark.sql(sql).collect()[0][0]
    return int(value or 0)


def build_gold(spark: SparkSession, config: PipelineConfig, dq: DqLog) -> dict[str, Any]:
    started = time.perf_counter()
    for statement in gold_statements(config).values():
        spark.sql(statement)

    titles = config.table("silver", "titles")
    ratings = config.table("silver", "title_ratings")
    gold_titles = config.table("gold", "title_ratings")
    gold_genres = config.table("gold", "title_genres")
    counts = {
        "title_ratings": _scalar(spark, f"SELECT COUNT(*) FROM {gold_titles}"),
        "title_genres": _scalar(spark, f"SELECT COUNT(*) FROM {gold_genres}"),
        "rating_summary_by_year": _scalar(spark, f"SELECT COUNT(*) FROM {config.table('gold', 'rating_summary_by_year')}"),
        "rating_summary_by_year_genre": _scalar(spark, f"SELECT COUNT(*) FROM {config.table('gold', 'rating_summary_by_year_genre')}"),
    }
    expected_titles = _scalar(
        spark,
        f"""SELECT COUNT(*) FROM {titles} t JOIN {ratings} r ON r.tconst = t.tconst
            WHERE t.is_active AND r.is_active AND NOT coalesce(t.is_adult, false) AND t.start_year IS NOT NULL""",
    )
    summary_titles = _scalar(spark, f"SELECT SUM(n_titles) FROM {config.table('gold', 'rating_summary_by_year')}")
    summary_genre_rows = _scalar(spark, f"SELECT SUM(n_titles) FROM {config.table('gold', 'rating_summary_by_year_genre')}")
    out_of_range = _scalar(spark, f"SELECT COUNT(*) FROM {gold_titles} WHERE average_rating < 1 OR average_rating > 10")
    results: list[DqResult] = [
        dq.add(check_equal("gold_titles_reconcile_silver", gold_titles, counts["title_ratings"], expected_titles,
                           details="Gold rows vs active, non-adult, dated titles with an active rating in silver.")),
        dq.add(check_equal("summary_reconciles_titles", config.table("gold", "rating_summary_by_year"), summary_titles,
                           counts["title_ratings"], details="SUM(n_titles) over the summary vs gold title rows.")),
        dq.add(check_equal("genre_summary_reconciles", config.table("gold", "rating_summary_by_year_genre"), summary_genre_rows,
                           counts["title_genres"], details="SUM(n_titles) over the genre summary vs title-genre rows.")),
        dq.add(check_equal("gold_rating_range", gold_titles, out_of_range, 0, details="Ratings outside 1-10.")),
    ]
    dq.gate(results)
    return {"tables": counts, "seconds": round(time.perf_counter() - started, 1)}
