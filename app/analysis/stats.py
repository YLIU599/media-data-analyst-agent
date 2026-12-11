"""Deterministic cohort statistics shared by every source.

Item-backed sources compute these from title rows; warehouse-backed sources compute the
additive parts (counts and sums) in SQL and call ``stats_from_sums``. Quantiles are taken
from score value counts so that a median over 1.7M IMDb titles needs only ~90 rows.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import pandas as pd


@dataclass(frozen=True)
class CohortStats:
    n_titles: int
    mean_score: float | None
    weighted_mean_score: float | None
    total_votes: int
    mean_votes: float | None


def stats_from_sums(n_titles: int, sum_score: float, sum_score_x_votes: float, sum_votes: int) -> CohortStats:
    if n_titles <= 0:
        return CohortStats(0, None, None, 0, None)
    return CohortStats(
        n_titles=int(n_titles),
        mean_score=float(sum_score) / n_titles,
        weighted_mean_score=(float(sum_score_x_votes) / sum_votes) if sum_votes > 0 else None,
        total_votes=int(sum_votes),
        mean_votes=float(sum_votes) / n_titles,
    )


def stats_from_items(frame: pd.DataFrame) -> CohortStats:
    if frame.empty:
        return CohortStats(0, None, None, 0, None)
    scores = frame["score"].astype(float)
    votes = frame["votes"].astype(float)
    return stats_from_sums(
        n_titles=len(frame),
        sum_score=float(scores.sum()),
        sum_score_x_votes=float((scores * votes).sum()),
        sum_votes=int(votes.sum()),
    )


def value_counts_from_items(frame: pd.DataFrame) -> pd.DataFrame:
    if frame.empty:
        return pd.DataFrame({"score": pd.Series(dtype=float), "n_titles": pd.Series(dtype=int)})
    counts = frame.groupby(frame["score"].astype(float)).size().reset_index(name="n_titles")
    return counts.sort_values("score").reset_index(drop=True)


def quantile_from_counts(counts: pd.DataFrame, q: float) -> float | None:
    """Exact quantile of the expanded score list, with numpy's default linear interpolation."""
    if counts.empty:
        return None
    ordered = counts.sort_values("score")
    values = ordered["score"].astype(float).tolist()
    cumulative = ordered["n_titles"].astype(int).cumsum().tolist()
    total = cumulative[-1]
    if total == 0:
        return None
    position = (total - 1) * q
    lower_index, upper_index = math.floor(position), math.ceil(position)

    def value_at(index: int) -> float:
        for value, upper in zip(values, cumulative):
            if index < upper:
                return value
        return values[-1]

    lower, upper = value_at(lower_index), value_at(upper_index)
    return lower + (upper - lower) * (position - lower_index)


def share_at_least(counts: pd.DataFrame, threshold: float) -> float | None:
    """Percentage of titles with score >= threshold."""
    if counts.empty:
        return None
    total = int(counts["n_titles"].sum())
    if total == 0:
        return None
    above = int(counts.loc[counts["score"].astype(float) >= threshold, "n_titles"].sum())
    return 100.0 * above / total


def histogram_from_counts(counts: pd.DataFrame, width: float = 0.5, low: float = 1.0, high: float = 10.0) -> list[tuple[str, int]]:
    """Bucket score value counts into fixed-width bins: [1.0, 1.5), ... [9.5, 10.0]."""
    edges = []
    start = low
    while start < high - 1e-9:
        edges.append(start)
        start = round(start + width, 6)
    buckets = {edge: 0 for edge in edges}
    for score, n in zip(counts["score"].astype(float), counts["n_titles"].astype(int)):
        if score < low:
            continue
        edge = min(edges[-1], low + math.floor((score - low) / width + 1e-9) * width)
        buckets[round(edge, 6)] += n
    return [(f"{edge:.1f}", count) for edge, count in buckets.items()]


def trend_from_items(frame: pd.DataFrame, column: str) -> pd.DataFrame:
    columns = ["period", "n_titles", "mean_score", "weighted_mean_score", "total_votes"]
    if frame.empty:
        return pd.DataFrame(columns=columns)
    work = frame.copy()
    work["score"] = work["score"].astype(float)
    work["votes"] = work["votes"].astype(float)
    work["score_x_votes"] = work["score"] * work["votes"]
    grouped = work.groupby(column).agg(
        n_titles=("score", "size"),
        sum_score=("score", "sum"),
        sum_votes=("votes", "sum"),
        sum_score_x_votes=("score_x_votes", "sum"),
    )
    grouped = grouped.reset_index().rename(columns={column: "period"})
    return trend_from_sums(grouped)


def trend_from_sums(grouped: pd.DataFrame) -> pd.DataFrame:
    """grouped has columns period, n_titles, sum_score, sum_votes, sum_score_x_votes."""
    out = pd.DataFrame(
        {
            "period": grouped["period"],
            "n_titles": grouped["n_titles"].astype(int),
            "mean_score": grouped["sum_score"].astype(float) / grouped["n_titles"].astype(float),
            "weighted_mean_score": [
                (sxv / sv) if sv > 0 else None
                for sxv, sv in zip(grouped["sum_score_x_votes"].astype(float), grouped["sum_votes"].astype(float))
            ],
            "total_votes": grouped["sum_votes"].astype("int64"),
        }
    )
    return out.sort_values("period", key=lambda s: s.astype(str)).reset_index(drop=True)
