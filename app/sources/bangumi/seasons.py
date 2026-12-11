"""Anime season windows used for Bangumi cohorts.

Each window is three months centred on a season's main premiere month (January, April,
July, October), so a show that premieres a few weeks early or late still lands in the
right season:

    winter Y = Dec (Y-1) .. Feb Y      spring Y = Mar .. May
    summer Y = Jun .. Aug              fall Y   = Sep .. Nov

These are the windows the deployed v1.0 analyst used.
"""

from __future__ import annotations

from datetime import date

from app.contracts.common import SeasonName, SeasonRef

SEASONS: tuple[SeasonName, ...] = ("winter", "spring", "summer", "fall")


def season_to_date_bounds(season: SeasonRef) -> tuple[date, date]:
    """Half-open [start, end) date range of the season window."""
    year = season.year
    if season.season == "winter":
        return date(year - 1, 12, 1), date(year, 3, 1)
    if season.season == "spring":
        return date(year, 3, 1), date(year, 6, 1)
    if season.season == "summer":
        return date(year, 6, 1), date(year, 9, 1)
    return date(year, 9, 1), date(year, 12, 1)


def season_to_month_windows(season: SeasonRef) -> list[tuple[int, int]]:
    """(year, month) pairs to request from the Bangumi browse endpoint."""
    year = season.year
    if season.season == "winter":
        return [(year - 1, 12), (year, 1), (year, 2)]
    if season.season == "spring":
        return [(year, 3), (year, 4), (year, 5)]
    if season.season == "summer":
        return [(year, 6), (year, 7), (year, 8)]
    return [(year, 9), (year, 10), (year, 11)]


def seasons_in_years(year_from: int, year_to: int) -> list[SeasonRef]:
    return [SeasonRef(year=year, season=name) for year in range(year_from, year_to + 1) for name in SEASONS]
