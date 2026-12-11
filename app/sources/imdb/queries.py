"""Named, parameterised queries over the IMDb gold tables.

The language model never writes SQL. It can only pick a cohort (validated against the
lists below) and an analysis; this module turns that into one of a fixed set of SELECT
statements:

* identifiers (tables, columns, sort order) come from code, never from request strings;
* every value is a bound parameter (``:name``); list values expand to ``:tt0, :tt1, ...``;
* LIMIT is an integer literal rendered from a clamped int, plus one extra row to detect
  truncation;
* ``validate_rendered`` re-checks every statement before it reaches a backend.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Literal

TITLE_TYPES = [
    "movie",
    "tvSeries",
    "tvMiniSeries",
    "tvMovie",
    "tvSpecial",
    "tvShort",
    "short",
    "video",
    "videoGame",
    "tvEpisode",
    "tvPilot",
]
GENRES = [
    "Action", "Adventure", "Animation", "Biography", "Comedy", "Crime", "Documentary", "Drama",
    "Family", "Fantasy", "Film-Noir", "Game-Show", "History", "Horror", "Music", "Musical",
    "Mystery", "News", "Reality-TV", "Romance", "Sci-Fi", "Short", "Sport", "Talk-Show",
    "Thriller", "War", "Western",
]
# Lower bounds of the vote bands stored in the gold summary tables. min_votes must be one of
# these so that "votes_band_min >= :min_votes" is exactly "num_votes >= :min_votes".
VOTE_BANDS = [0, 100, 1000, 10000, 100000]

MAX_ITEMS = 2000
_IDENTIFIER = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*(\.[A-Za-z_][A-Za-z0-9_]*){0,2}$")
_FORBIDDEN = re.compile(
    r"\b(INSERT|UPDATE|DELETE|MERGE|DROP|CREATE|ALTER|TRUNCATE|GRANT|REVOKE|COPY|OPTIMIZE|VACUUM|"
    r"REFRESH|CALL|EXECUTE|EXEC|USE|SET|ATTACH|DETACH|INSTALL|LOAD|PRAGMA|EXPORT|IMPORT)\b",
    re.IGNORECASE,
)
_PLACEHOLDER = re.compile(r"(?<![:\w]):([A-Za-z_][A-Za-z0-9_]*)")
_TABLE_REF = re.compile(r"\b(?:FROM|JOIN)\s+([A-Za-z_][A-Za-z0-9_.]*)", re.IGNORECASE)


class UnsafeQueryError(ValueError):
    pass


@dataclass(frozen=True)
class GoldTables:
    prefix: str  # "workspace.imdb_gold" on Databricks, "imdb_gold" in DuckDB

    def __post_init__(self) -> None:
        if not _IDENTIFIER.match(self.prefix):
            raise UnsafeQueryError(f"Invalid table prefix: {self.prefix!r}")

    @property
    def title_ratings(self) -> str:
        return f"{self.prefix}.title_ratings"

    @property
    def title_genres(self) -> str:
        return f"{self.prefix}.title_genres"

    @property
    def by_year(self) -> str:
        return f"{self.prefix}.rating_summary_by_year"

    @property
    def by_year_genre(self) -> str:
        return f"{self.prefix}.rating_summary_by_year_genre"

    def allowed(self) -> set[str]:
        return {self.title_ratings, self.title_genres, self.by_year, self.by_year_genre}


@dataclass(frozen=True)
class CohortFilter:
    year_from: int
    year_to: int
    title_types: tuple[str, ...] = ()
    genre: str | None = None
    min_votes: int = 1000

    def __post_init__(self) -> None:
        unknown = [t for t in self.title_types if t not in TITLE_TYPES]
        if unknown:
            raise UnsafeQueryError(f"Unknown title types: {unknown}")
        if self.genre is not None and self.genre not in GENRES:
            raise UnsafeQueryError(f"Unknown genre: {self.genre!r}")
        if self.min_votes not in VOTE_BANDS:
            raise UnsafeQueryError(f"min_votes must be one of {VOTE_BANDS}")
        if self.year_from > self.year_to:
            raise UnsafeQueryError("year_from must not exceed year_to")


@dataclass(frozen=True)
class RenderedQuery:
    query_id: str
    sql: str
    params: dict[str, Any]
    tables: list[str]
    max_rows: int
    description: str = ""
    param_summary: list[str] = field(default_factory=list)


def _in_clause(column: str, values: tuple[str, ...], prefix: str, params: dict[str, Any]) -> str:
    names = []
    for index, value in enumerate(values):
        name = f"{prefix}{index}"
        params[name] = value
        names.append(f":{name}")
    return f"{column} IN ({', '.join(names)})"


def _summary_where(f: CohortFilter, params: dict[str, Any]) -> list[str]:
    params.update({"year_from": f.year_from, "year_to": f.year_to, "min_votes": f.min_votes})
    clauses = ["start_year BETWEEN :year_from AND :year_to", "votes_band_min >= :min_votes"]
    if f.title_types:
        clauses.append(_in_clause("title_type", f.title_types, "tt", params))
    if f.genre:
        params["genre"] = f.genre
        clauses.append("genre = :genre")
    return clauses


def _title_where(f: CohortFilter, params: dict[str, Any]) -> list[str]:
    params.update({"year_from": f.year_from, "year_to": f.year_to, "min_votes": f.min_votes})
    clauses = ["t.start_year BETWEEN :year_from AND :year_to", "t.num_votes >= :min_votes"]
    if f.title_types:
        clauses.append(_in_clause("t.title_type", f.title_types, "tt", params))
    return clauses


def _genre_join(tables: GoldTables, f: CohortFilter, params: dict[str, Any]) -> str:
    if not f.genre:
        return ""
    params["genre"] = f.genre
    return f" JOIN {tables.title_genres} g ON g.tconst = t.tconst AND g.genre = :genre"


def _summary_table(tables: GoldTables, f: CohortFilter) -> str:
    return tables.by_year_genre if f.genre else tables.by_year


def _summarize_params(params: dict[str, Any]) -> list[str]:
    return [f"{key}={value}" for key, value in sorted(params.items())]


def _finish(query_id: str, sql: str, params: dict[str, Any], tables: GoldTables, max_rows: int, description: str) -> RenderedQuery:
    query = RenderedQuery(
        query_id=query_id,
        sql=" ".join(sql.split()),
        params=params,
        tables=sorted({t for t in _TABLE_REF.findall(sql)}),
        max_rows=max_rows,
        description=description,
        param_summary=_summarize_params(params),
    )
    validate_rendered(query, tables.allowed())
    return query


def cohort_summary(tables: GoldTables, f: CohortFilter) -> RenderedQuery:
    params: dict[str, Any] = {}
    where = " AND ".join(_summary_where(f, params))
    sql = f"""
        SELECT SUM(n_titles) AS n_titles, SUM(sum_votes) AS sum_votes,
               SUM(sum_rating) AS sum_rating, SUM(sum_rating_x_votes) AS sum_rating_x_votes
        FROM {_summary_table(tables, f)}
        WHERE {where}
        LIMIT 2
    """
    return _finish("imdb.cohort_summary", sql, params, tables, 1, "Additive cohort totals from the gold summary table.")


def trend(tables: GoldTables, f: CohortFilter, by: Literal["year", "decade"]) -> RenderedQuery:
    column = "start_year" if by == "year" else "decade"
    params: dict[str, Any] = {}
    where = " AND ".join(_summary_where(f, params))
    sql = f"""
        SELECT {column} AS period, SUM(n_titles) AS n_titles, SUM(sum_votes) AS sum_votes,
               SUM(sum_rating) AS sum_rating, SUM(sum_rating_x_votes) AS sum_rating_x_votes
        FROM {_summary_table(tables, f)}
        WHERE {where}
        GROUP BY {column}
        ORDER BY {column}
        LIMIT 201
    """
    return _finish("imdb.trend", sql, params, tables, 200, f"Cohort totals grouped by {by}.")


def rating_value_counts(tables: GoldTables, f: CohortFilter) -> RenderedQuery:
    params: dict[str, Any] = {}
    join = _genre_join(tables, f, params)
    where = " AND ".join(_title_where(f, params))
    sql = f"""
        SELECT t.average_rating AS score, COUNT(*) AS n_titles
        FROM {tables.title_ratings} t{join}
        WHERE {where}
        GROUP BY t.average_rating
        ORDER BY t.average_rating
        LIMIT 92
    """
    return _finish("imdb.rating_value_counts", sql, params, tables, 91, "Number of titles at each rating value.")


def titles(tables: GoldTables, f: CohortFilter, order_by: Literal["score", "votes"], limit: int) -> RenderedQuery:
    limit = max(1, min(int(limit), MAX_ITEMS))
    order = (
        "t.average_rating DESC, t.num_votes DESC, t.tconst ASC"
        if order_by == "score"
        else "t.num_votes DESC, t.average_rating DESC, t.tconst ASC"
    )
    params: dict[str, Any] = {}
    join = _genre_join(tables, f, params)
    where = " AND ".join(_title_where(f, params))
    sql = f"""
        SELECT t.tconst, t.primary_title, t.original_title, t.title_type, t.start_year,
               t.average_rating, t.num_votes
        FROM {tables.title_ratings} t{join}
        WHERE {where}
        ORDER BY {order}
        LIMIT {limit + 1}
    """
    return _finish("imdb.titles", sql, params, tables, limit, f"Titles ordered by {order_by}.")


def data_freshness(tables: GoldTables) -> RenderedQuery:
    sql = f"SELECT MAX(snapshot_date) AS snapshot_date FROM {tables.title_ratings} LIMIT 1"
    return _finish("imdb.data_freshness", sql, {}, tables, 1, "Snapshot date of the gold tables.")


def validate_rendered(query: RenderedQuery, allowed_tables: set[str]) -> None:
    """Defence in depth: refuse anything that is not a single read-only statement."""
    sql = query.sql.strip()
    if not re.match(r"^(SELECT|WITH)\b", sql, re.IGNORECASE):
        raise UnsafeQueryError(f"{query.query_id}: only SELECT statements are allowed")
    if ";" in sql:
        raise UnsafeQueryError(f"{query.query_id}: multiple statements are not allowed")
    if _FORBIDDEN.search(sql):
        raise UnsafeQueryError(f"{query.query_id}: statement contains a forbidden keyword")
    if "--" in sql or "/*" in sql:
        raise UnsafeQueryError(f"{query.query_id}: comments are not allowed")
    referenced = set(_TABLE_REF.findall(sql))
    if not referenced or not referenced <= allowed_tables:
        raise UnsafeQueryError(f"{query.query_id}: references tables outside the gold allowlist: {referenced - allowed_tables}")
    placeholders = set(_PLACEHOLDER.findall(sql))
    if placeholders != set(query.params):
        raise UnsafeQueryError(
            f"{query.query_id}: placeholders {sorted(placeholders)} do not match params {sorted(query.params)}"
        )
    if not re.search(r"\bLIMIT\s+\d+\s*$", sql, re.IGNORECASE):
        raise UnsafeQueryError(f"{query.query_id}: a literal LIMIT must end the statement")
