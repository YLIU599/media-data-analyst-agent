"""Score-popularity gap: how a title's rating compares with how many people rated it.

Carried over unchanged from the original Bangumi analyst (v1.0):

    popularity = log10(votes + 1)
    gap = z(score) - z(popularity), z-scores taken over the combined frame (population std)

A positive gap marks a title rated higher than its audience size would suggest. The golden
parity test in tests/golden locks these numbers to the v1 implementation.
"""

from __future__ import annotations

from dataclasses import dataclass
from statistics import median

import numpy as np
import pandas as pd


def compute_gap_frame(frame: pd.DataFrame) -> pd.DataFrame:
    if frame.empty:
        return frame.copy()
    work = frame.copy()
    work["score"] = work["score"].astype(float)
    work["popularity_log10"] = np.log10(work["votes"].astype(float) + 1)

    score_std = float(work["score"].std(ddof=0)) if len(work) > 1 else 0.0
    pop_std = float(work["popularity_log10"].std(ddof=0)) if len(work) > 1 else 0.0

    work["score_z"] = 0.0 if score_std == 0 else (work["score"] - work["score"].mean()) / score_std
    work["popularity_z"] = (
        0.0 if pop_std == 0 else (work["popularity_log10"] - work["popularity_log10"].mean()) / pop_std
    )
    work["gap"] = work["score_z"] - work["popularity_z"]
    return work


@dataclass(frozen=True)
class GapSummary:
    cohort_label: str
    n_titles: int
    avg_gap: float
    median_gap: float
    top_positive: pd.DataFrame
    top_negative: pd.DataFrame


def summarize_gap(gap_frame: pd.DataFrame, cohort_label: str, top_n: int) -> GapSummary:
    part = gap_frame[gap_frame["cohort_label"] == cohort_label]
    if part.empty:
        empty = part.head(0)
        return GapSummary(cohort_label, 0, 0.0, 0.0, empty, empty)
    return GapSummary(
        cohort_label=cohort_label,
        n_titles=int(len(part)),
        avg_gap=round(float(part["gap"].mean()), 4),
        median_gap=round(float(median(part["gap"].tolist())), 4),
        top_positive=part.sort_values("gap", ascending=False).head(top_n),
        top_negative=part.sort_values("gap", ascending=True).head(top_n),
    )


def largest_abs_gap(gap_frame: pd.DataFrame) -> pd.Series | None:
    if gap_frame.empty:
        return None
    return gap_frame.loc[gap_frame["gap"].abs().idxmax()]
