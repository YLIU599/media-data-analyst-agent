"""Table contract of the IMDb lakehouse, shared by the pipeline, the app and the tests.

Pure Python (no Spark import) so the API service and the schema-parity test can use it.

Layers
------
bronze  imdb_bronze.title_basics_raw / title_ratings_raw
        Source rows as strings, one partition per snapshot (_snapshot_date), plus ingestion
        metadata. Rewritten per snapshot with replaceWhere, so re-running a snapshot is a no-op.
silver  imdb_silver.titles / title_ratings  (one row per tconst)
        Typed and validated; maintained with MERGE: new keys inserted, rows whose business
        columns changed (row_hash) updated, keys missing from the snapshot soft-deleted.
        imdb_silver.quarantine keeps rejected source rows with a reason.
gold    imdb_gold.title_ratings / title_genres / rating_summary_by_year(_genre)
        Serving tables for the agents, rebuilt from silver on every run.
ops     imdb_ops.pipeline_runs / dq_results
"""

from __future__ import annotations

BASICS_FILE = "title.basics.tsv.gz"
RATINGS_FILE = "title.ratings.tsv.gz"
BASICS_COLUMNS = [
    "tconst",
    "titleType",
    "primaryTitle",
    "originalTitle",
    "isAdult",
    "startYear",
    "endYear",
    "runtimeMinutes",
    "genres",
]
RATINGS_COLUMNS = ["tconst", "averageRating", "numVotes"]

SOURCES = {
    "title_basics": {"file": BASICS_FILE, "columns": BASICS_COLUMNS, "bronze_table": "title_basics_raw"},
    "title_ratings": {"file": RATINGS_FILE, "columns": RATINGS_COLUMNS, "bronze_table": "title_ratings_raw"},
}

SCHEMA_NAMES = {"bronze": "imdb_bronze", "silver": "imdb_silver", "gold": "imdb_gold", "ops": "imdb_ops"}

# Lower bounds of the vote bands used by the gold summary tables (the app's min_votes values).
VOTE_BANDS = [0, 100, 1000, 10000, 100000]

YEAR_MIN = 1870
YEAR_MAX_AHEAD = 10  # start years later than current year + this are treated as invalid

SILVER_TITLES_BUSINESS = [
    ("title_type", "STRING"),
    ("primary_title", "STRING"),
    ("original_title", "STRING"),
    ("is_adult", "BOOLEAN"),
    ("start_year", "INT"),
    ("end_year", "INT"),
    ("runtime_minutes", "INT"),
    ("genres", "ARRAY<STRING>"),
]
SILVER_RATINGS_BUSINESS = [
    ("average_rating", "DOUBLE"),
    ("num_votes", "BIGINT"),
]
SILVER_META = [
    ("row_hash", "STRING"),
    ("is_active", "BOOLEAN"),
    ("first_seen_snapshot", "DATE"),
    ("last_changed_snapshot", "DATE"),
    ("removed_snapshot", "DATE"),
    ("_updated_at", "TIMESTAMP"),
    ("_run_id", "STRING"),
]

GOLD_SCHEMAS: dict[str, list[tuple[str, str]]] = {
    "title_ratings": [
        ("tconst", "STRING"),
        ("primary_title", "STRING"),
        ("original_title", "STRING"),
        ("title_type", "STRING"),
        ("start_year", "INT"),
        ("end_year", "INT"),
        ("decade", "INT"),
        ("runtime_minutes", "INT"),
        ("genres_csv", "STRING"),
        ("average_rating", "DOUBLE"),
        ("num_votes", "BIGINT"),
        ("votes_band_min", "INT"),
        ("snapshot_date", "DATE"),
    ],
    "title_genres": [
        ("tconst", "STRING"),
        ("genre", "STRING"),
    ],
    "rating_summary_by_year": [
        ("start_year", "INT"),
        ("decade", "INT"),
        ("title_type", "STRING"),
        ("votes_band_min", "INT"),
        ("n_titles", "BIGINT"),
        ("sum_votes", "BIGINT"),
        ("sum_rating", "DOUBLE"),
        ("sum_rating_x_votes", "DOUBLE"),
    ],
    "rating_summary_by_year_genre": [
        ("start_year", "INT"),
        ("decade", "INT"),
        ("title_type", "STRING"),
        ("genre", "STRING"),
        ("votes_band_min", "INT"),
        ("n_titles", "BIGINT"),
        ("sum_votes", "BIGINT"),
        ("sum_rating", "DOUBLE"),
        ("sum_rating_x_votes", "DOUBLE"),
    ],
}


def votes_band_sql(column: str) -> str:
    """SQL CASE expression mapping a vote count to the lower bound of its band."""
    branches = " ".join(f"WHEN {column} >= {band} THEN {band}" for band in sorted(VOTE_BANDS, reverse=True) if band > 0)
    return f"CASE {branches} ELSE 0 END"


def votes_band(value: int) -> int:
    return max(band for band in VOTE_BANDS if value >= band)
