"""PROTECTED TEST: the SQL boundary between the agents and the IMDb warehouse.

Every catalog query, rendered with representative parameters, must be a single read-only
SELECT over allowlisted gold tables, with bound parameters only and a literal LIMIT.
Do not weaken these checks to make CI pass.
"""

from __future__ import annotations

import itertools
import re

import pytest

from app.sources.imdb import queries
from app.sources.imdb.queries import CohortFilter, GoldTables, RenderedQuery, UnsafeQueryError, validate_rendered

TABLES = GoldTables("workspace.imdb_gold")
FILTERS = [
    CohortFilter(1990, 1999),
    CohortFilter(2010, 2019, title_types=("movie", "tvSeries"), genre="Drama", min_votes=10000),
    CohortFilter(1950, 2026, genre="Sci-Fi", min_votes=0),
]


def _all_queries() -> list[RenderedQuery]:
    rendered = [queries.data_freshness(TABLES)]
    for f in FILTERS:
        rendered += [
            queries.cohort_summary(TABLES, f),
            queries.trend(TABLES, f, "year"),
            queries.trend(TABLES, f, "decade"),
            queries.rating_value_counts(TABLES, f),
            queries.titles(TABLES, f, "score", 5),
            queries.titles(TABLES, f, "votes", 5000),
        ]
    return rendered


@pytest.mark.parametrize("query", _all_queries(), ids=lambda q: q.query_id)
def test_every_catalog_query_is_read_only_and_parameterised(query: RenderedQuery):
    sql = query.sql
    assert sql.upper().startswith("SELECT")
    assert ";" not in sql
    for word in ("INSERT", "UPDATE", "DELETE", "MERGE", "DROP", "CREATE", "ALTER", "GRANT", "COPY"):
        assert f" {word} " not in f" {sql.upper()} "
    assert set(query.tables) <= TABLES.allowed()
    assert "'" not in sql, "no string literals: every value is a bound parameter"
    body = re.sub(r"LIMIT \d+$", "", sql)
    for value in query.params.values():
        assert not re.search(rf"(?<![\w:]){re.escape(str(value))}(?!\w)", body), f"{value!r} must be bound, not inlined"
    validate_rendered(query, TABLES.allowed())


def test_titles_limit_is_clamped_and_literal():
    q = queries.titles(TABLES, FILTERS[0], "votes", 10**9)
    assert q.max_rows == queries.MAX_ITEMS
    assert q.sql.endswith(f"LIMIT {queries.MAX_ITEMS + 1}")


@pytest.mark.parametrize(
    "kwargs",
    [
        {"title_types": ("movie'; DROP TABLE x; --",)},
        {"genre": "Drama' OR '1'='1"},
        {"min_votes": 5},
        {"year_from": 2020, "year_to": 2010},
    ],
)
def test_unknown_filter_values_are_refused(kwargs):
    base = {"year_from": 2000, "year_to": 2010}
    with pytest.raises(UnsafeQueryError):
        CohortFilter(**(base | kwargs))


def test_table_prefix_is_validated():
    with pytest.raises(UnsafeQueryError):
        GoldTables("workspace.imdb_gold; DROP")


@pytest.mark.parametrize(
    "sql, params",
    [
        ("DELETE FROM workspace.imdb_gold.title_ratings LIMIT 1", {}),
        ("SELECT * FROM workspace.imdb_gold.title_ratings; DROP TABLE x LIMIT 1", {}),
        ("SELECT * FROM workspace.imdb_silver.titles LIMIT 1", {}),
        ("SELECT * FROM workspace.imdb_gold.title_ratings WHERE a = :a LIMIT 1", {}),
        ("SELECT * FROM workspace.imdb_gold.title_ratings -- comment\n LIMIT 1", {}),
        ("SELECT * FROM workspace.imdb_gold.title_ratings", {}),
    ],
)
def test_validator_rejects_unsafe_statements(sql, params):
    with pytest.raises(UnsafeQueryError):
        validate_rendered(RenderedQuery("x", sql, params, [], 1), TABLES.allowed())


def test_list_parameters_expand_to_individual_markers():
    q = queries.cohort_summary(TABLES, FILTERS[1])
    assert ":tt0" in q.sql and ":tt1" in q.sql
    assert q.params["tt0"] == "movie" and q.params["tt1"] == "tvSeries"
    assert list(itertools.chain(q.param_summary))  # rendered for provenance
