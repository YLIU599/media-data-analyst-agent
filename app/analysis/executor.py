"""Deterministic analysis operations over a data source.

Agent tools and the deterministic mode both call this module, so every number a user sees
was computed here (or pushed down to SQL by a source) and registered as an EvidenceItem.
Each operation also returns template findings: plain sentences built only from its own
evidence, which the deterministic mode returns as its findings.
"""

from __future__ import annotations

import asyncio
import re
from dataclasses import dataclass, field
from typing import Any

import pandas as pd

from app.analysis.gap import compute_gap_frame, summarize_gap
from app.analysis.state import RunState
from app.analysis.stats import histogram_from_counts, quantile_from_counts, share_at_least
from app.contracts.common import AnalysisPlan, CohortSpec, PlanIssue, RankBy, SourceId, TrendBy
from app.contracts.evidence import ChartPoint, ChartSeries, EvidenceItem
from app.contracts.report import FindingDraft
from app.contracts.sources import Provenance, SourceCapabilities
from app.core.errors import PlanValidationError, SourceUnavailable
from app.sources.base import ItemsResult, StatsResult, TrendResult, ValueCountsResult

LOW_SAMPLE = 10
HIGH_SCORE_THRESHOLD = 8.0
MAX_TREND_EVIDENCE_GROUPS = 30
GAP_TITLES_PER_DIRECTION = 2


@dataclass
class OpResult:
    evidence: list[EvidenceItem] = field(default_factory=list)
    templates: list[FindingDraft] = field(default_factory=list)


@dataclass
class ResolveOutcome:
    ok: bool
    cohorts: list[dict[str, Any]] = field(default_factory=list)
    issues: list[PlanIssue] = field(default_factory=list)


def _r(value: float | None, digits: int = 4) -> float | None:
    return None if value is None else round(float(value), digits)


def _clean_label(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()[:60]


def _fmt_int(value: float | int | None) -> str:
    return "n/a" if value is None else f"{float(value):,.0f}"


def _fmt(value: float | None, digits: int = 2) -> str:
    return "n/a" if value is None else f"{value:.{digits}f}"


class AnalysisExecutor:
    def __init__(self, state: RunState) -> None:
        self.s = state

    # ================================================================== source and cohorts
    async def use_source(self, source_id: SourceId) -> SourceCapabilities:
        if self.s.source is not None:
            if self.s.source.id != source_id:
                raise PlanValidationError(
                    "One analysis works on one source.",
                    issues=[
                        PlanIssue(
                            field="source",
                            code="source_locked",
                            message=f"This run already uses {self.s.source.id}; ratings from different platforms are not comparable.",
                        )
                    ],
                )
            assert self.s.caps is not None
            return self.s.caps
        source = self.s.registry.get(source_id)
        caps = await source.capabilities()
        if not caps.available:
            raise SourceUnavailable(caps.unavailable_reason or f"{source_id} is unavailable.")
        self.s.source, self.s.caps = source, caps
        return caps

    def _spec(self, label: str) -> CohortSpec:
        if label not in self.s.cohorts:
            raise PlanValidationError(
                f"Unknown cohort {label!r}.",
                issues=[PlanIssue(field="cohort", code="unknown_cohort", message=f"Resolved cohorts: {list(self.s.cohorts)}")],
            )
        return self.s.cohorts[label]

    def _labels(self, labels: list[str] | None) -> list[str]:
        if not labels:
            return list(self.s.cohorts)
        return [self._spec(label).label or label for label in labels]

    def _unique_label(self, wanted: str, spec: CohortSpec) -> tuple[str, bool]:
        """Returns (label, is_new). Re-resolving an identical cohort reuses its label."""
        label = _clean_label(wanted) or "cohort"
        candidate, index = label, 2
        while candidate in self.s.cohorts:
            existing = self.s.cohorts[candidate]
            if existing.model_dump(exclude={"label"}) == spec.model_dump(exclude={"label"}):
                return candidate, False
            candidate = f"{label} ({index})"
            index += 1
        return candidate, True

    async def resolve_cohorts(self, source_id: SourceId, cohorts: list[CohortSpec]) -> ResolveOutcome:
        caps = await self.use_source(source_id)
        source = self.s.source
        assert source is not None
        issues: list[PlanIssue] = []
        if not cohorts:
            issues.append(PlanIssue(field="cohorts", code="missing", message="Give at least one cohort."))
        if len(self.s.cohorts) + len(cohorts) > caps.max_cohorts:
            issues.append(
                PlanIssue(field="cohorts", code="too_many_cohorts", message=f"At most {caps.max_cohorts} cohorts per analysis.")
            )
        for index, cohort in enumerate(cohorts):
            for issue in source.validate_cohort(cohort):
                issues.append(PlanIssue(field=f"cohorts[{index}].{issue.field}", code=issue.code, message=issue.message))
        if issues:
            return ResolveOutcome(ok=False, issues=issues)

        labels = []
        for cohort in cohorts:
            label, _ = self._unique_label(cohort.label or source.cohort_label(cohort), cohort)
            self.s.cohorts[label] = cohort.model_copy(update={"label": label})
            labels.append(label)
        fetched = await asyncio.gather(*(self._stats(label) for label in labels))  # cohorts load concurrently
        resolved = []
        for label, (stats, dataset_id) in zip(labels, fetched):
            provenance = stats.provenance
            resolved.append(
                {
                    "cohort_label": label,
                    "dataset_id": dataset_id,
                    "n_titles": stats.stats.n_titles,
                    "coverage": provenance.coverage,
                    "truncated": provenance.truncated,
                    "backend": provenance.backend,
                    "snapshot_date": provenance.snapshot_date,
                    "warnings": stats.warnings,
                }
            )
        return ResolveOutcome(ok=True, cohorts=resolved)

    # ================================================================== cached fetches
    def _register(self, label: str, kind: str, description: str, provenance: Provenance, warnings: list[str]) -> str:
        dataset = self.s.add_dataset(
            self._dataset(label=label, kind=kind, description=description, provenance=provenance, warnings=warnings)
        )
        return dataset.dataset_id

    def _dataset(self, **fields: Any):
        from app.contracts.sources import DatasetRef

        provenance: Provenance = fields["provenance"]
        return DatasetRef(
            dataset_id=self.s.next_id("D"),
            cohort_label=fields["label"],
            kind=fields["kind"],
            description=fields["description"],
            n_rows=provenance.row_count,
            provenance=provenance,
            warnings=list(fields["warnings"]),
        )

    async def _stats(self, label: str) -> tuple[StatsResult, str]:
        key = ("stats", label)
        if (hit := self.s.cached(key)) is not None:
            return hit
        with self.s.step("fetch cohort totals", detail=label):
            result = await self.s.source.cohort_stats(self._spec(label))  # type: ignore[union-attr]
        dataset_id = self._register(label, "aggregate", f"Cohort totals for {label}", result.provenance, result.warnings)
        return self.s.store(key, (result, dataset_id))

    async def _value_counts(self, label: str) -> tuple[ValueCountsResult, str]:
        key = ("value_counts", label)
        if (hit := self.s.cached(key)) is not None:
            return hit
        with self.s.step("fetch score distribution", detail=label):
            result = await self.s.source.rating_value_counts(self._spec(label))  # type: ignore[union-attr]
        dataset_id = self._register(label, "aggregate", f"Titles per score value for {label}", result.provenance, result.warnings)
        return self.s.store(key, (result, dataset_id))

    async def _trend(self, label: str, by: TrendBy) -> tuple[TrendResult, str]:
        key = ("trend", label, by)
        if (hit := self.s.cached(key)) is not None:
            return hit
        with self.s.step("fetch trend", detail=f"{label} by {by}"):
            result = await self.s.source.trend(self._spec(label), by=by)  # type: ignore[union-attr]
        dataset_id = self._register(label, "aggregate", f"{label} grouped by {by}", result.provenance, result.warnings)
        return self.s.store(key, (result, dataset_id))

    async def _items(self, label: str, order_by: RankBy, limit: int) -> tuple[ItemsResult, str]:
        key = ("items", label, order_by, limit)
        if (hit := self.s.cached(key)) is not None:
            return hit
        with self.s.step("fetch titles", detail=f"{label}, top {limit} by {order_by}"):
            result = await self.s.source.cohort_items(self._spec(label), order_by=order_by, limit=limit)  # type: ignore[union-attr]
        dataset_id = self._register(
            label, "items", f"Up to {limit} titles of {label} ordered by {order_by}", result.provenance, result.warnings
        )
        return self.s.store(key, (result, dataset_id))

    @staticmethod
    def _flags(provenance: Provenance, n_titles: int | None, *, top_k: bool = False) -> list[str]:
        flags = []
        if n_titles is not None and n_titles < LOW_SAMPLE:
            flags.append("low_sample")
        if provenance.truncated:
            flags.append("truncated_input")
        if top_k:
            flags.append("top_k_sample")
        return flags

    def _metric_label(self) -> tuple[str, str]:
        caps = self.s.caps
        score = next((m.label for m in caps.metrics if m.role == "score"), "score") if caps else "score"
        votes = next((m.label for m in caps.metrics if m.role == "votes"), "votes") if caps else "votes"
        return score, votes.lower()

    # ================================================================== operations
    async def compare_cohorts(self, labels: list[str] | None = None) -> OpResult:
        labels = self._labels(labels)
        score_label, votes_label = self._metric_label()
        out = OpResult()
        rows = []
        with self.s.step("compare cohorts", detail=", ".join(labels)):
            for label in labels:
                stats_result, stats_ds = await self._stats(label)
                counts, counts_ds = await self._value_counts(label)
                st = stats_result.stats
                median = quantile_from_counts(counts.counts, 0.5)
                flags = self._flags(stats_result.provenance, st.n_titles)
                common = {"op": "cohort_compare", "cohort_label": label, "flags": flags}
                ev = {
                    "n": self.s.add_evidence(metric="n_titles", value=st.n_titles, unit="titles", dataset_ids=[stats_ds],
                                             method="Number of titles in the cohort after filters.", **common),
                    "mean": self.s.add_evidence(metric="mean_score", value=_r(st.mean_score), unit="score", dataset_ids=[stats_ds],
                                                method=f"Unweighted mean {score_label} across titles.", **common),
                    "median": self.s.add_evidence(metric="median_score", value=_r(median), unit="score", dataset_ids=[counts_ds],
                                                  method=f"Median {score_label}, exact, from score value counts.", **common),
                    "wmean": self.s.add_evidence(metric="weighted_mean_score", value=_r(st.weighted_mean_score), unit="score",
                                                 dataset_ids=[stats_ds], method=f"Mean {score_label} weighted by each title's {votes_label}.", **common),
                    "mvotes": self.s.add_evidence(metric="mean_votes", value=_r(st.mean_votes, 2), unit=f"{votes_label} per title",
                                                  dataset_ids=[stats_ds], method=f"Mean {votes_label} per title.", **common),
                    "tvotes": self.s.add_evidence(metric="total_votes", value=st.total_votes, unit=votes_label, dataset_ids=[stats_ds],
                                                  method=f"Total {votes_label} across titles.", **common),
                }
                out.evidence.extend(ev.values())
                rows.append((label, st, median, ev))
                out.templates.append(
                    FindingDraft(
                        statement=(
                            f"{label}: {st.n_titles} titles, mean {score_label} {_fmt(st.mean_score)}, median {_fmt(median)}, "
                            f"{_fmt_int(st.mean_votes)} {votes_label} per title on average."
                        ),
                        evidence_ids=[ev["n"].evidence_id, ev["mean"].evidence_id, ev["median"].evidence_id, ev["mvotes"].evidence_id],
                    )
                )

            if len(rows) >= 2:
                base_label, base, base_median, _ = rows[0]
                for label, other, other_median, _ in rows[1:]:
                    pair = f"{base_label} vs {label}"
                    if base.mean_score is None or other.mean_score is None:
                        continue
                    diff = self.s.add_evidence(op="cohort_compare", metric="mean_score_diff", cohort_label=pair,
                                               value=_r(base.mean_score - other.mean_score), unit="score",
                                               dataset_ids=[], method=f"Mean {score_label} of {base_label} minus that of {label}.")
                    out.evidence.append(diff)
                    ids = [diff.evidence_id]
                    sentence = (
                        f"{base_label} has a {'higher' if diff.value and diff.value > 0 else 'lower' if diff.value and diff.value < 0 else 'equal'} "
                        f"mean {score_label} than {label} (difference {_fmt(abs(diff.value or 0.0))})"
                    )
                    if base_median is not None and other_median is not None:
                        mdiff = self.s.add_evidence(op="cohort_compare", metric="median_score_diff", cohort_label=pair,
                                                    value=_r(base_median - other_median), unit="score", dataset_ids=[],
                                                    method=f"Median {score_label} of {base_label} minus that of {label}.")
                        out.evidence.append(mdiff)
                    if base.mean_votes and other.mean_votes:
                        pct = self.s.add_evidence(op="cohort_compare", metric="mean_votes_pct_diff", cohort_label=pair,
                                                  value=_r((base.mean_votes - other.mean_votes) / other.mean_votes * 100, 2), unit="%",
                                                  dataset_ids=[], method=f"Relative difference in mean {votes_label} per title, {base_label} vs {label}.")
                        out.evidence.append(pct)
                        ids.append(pct.evidence_id)
                        sentence += f", and its titles average {_fmt(abs(pct.value or 0.0), 1)}% {'more' if (pct.value or 0) >= 0 else 'fewer'} {votes_label} per title."
                    else:
                        sentence += "."
                    out.templates.append(FindingDraft(statement=sentence, evidence_ids=ids))

            self.s.add_chart(
                kind="bar", title=f"Mean {score_label} by cohort", x_label="Cohort", y_label=score_label,
                series=[ChartSeries(name=f"mean {score_label}", points=[ChartPoint(x=lbl, y=float(st.mean_score or 0)) for lbl, st, _, _ in rows])],
                evidence_ids=[ev["mean"].evidence_id for *_, ev in rows],
            )
            self.s.add_chart(
                kind="bar", title=f"Mean {votes_label} per title", x_label="Cohort", y_label=f"{votes_label} per title",
                series=[ChartSeries(name=f"mean {votes_label}", points=[ChartPoint(x=lbl, y=float(st.mean_votes or 0)) for lbl, st, _, _ in rows])],
                evidence_ids=[ev["mvotes"].evidence_id for *_, ev in rows],
            )
            self.s.add_table(
                title="Cohort comparison",
                columns=["cohort", "titles", f"mean {score_label}", "median", "vote-weighted mean", f"{votes_label} per title"],
                rows=[[lbl, st.n_titles, _r(st.mean_score, 3), _r(m, 3), _r(st.weighted_mean_score, 3), _r(st.mean_votes, 1)] for lbl, st, m, _ in rows],
                evidence_ids=[e.evidence_id for *_, ev in rows for e in ev.values()],
            )
        self.s.operations_run.append("cohort_compare")
        return out

    async def rating_distribution(self, label: str) -> OpResult:
        label = self._labels([label])[0]
        score_label, _ = self._metric_label()
        out = OpResult()
        with self.s.step("score distribution", detail=label):
            counts_result, ds = await self._value_counts(label)
            counts = counts_result.counts
            n = int(counts["n_titles"].sum()) if not counts.empty else 0
            flags = self._flags(counts_result.provenance, n)
            common = {"op": "rating_distribution", "cohort_label": label, "dataset_ids": [ds], "flags": flags}
            median = self.s.add_evidence(metric="median_score", value=_r(quantile_from_counts(counts, 0.5)), unit="score",
                                         method=f"Median {score_label}.", **common)
            p25 = self.s.add_evidence(metric="p25_score", value=_r(quantile_from_counts(counts, 0.25)), unit="score",
                                      method=f"25th percentile of {score_label}.", **common)
            p75 = self.s.add_evidence(metric="p75_score", value=_r(quantile_from_counts(counts, 0.75)), unit="score",
                                      method=f"75th percentile of {score_label}.", **common)
            share = self.s.add_evidence(metric="share_score_ge_8", value=_r(share_at_least(counts, HIGH_SCORE_THRESHOLD), 2), unit="%",
                                        method=f"Share of titles with {score_label} >= {HIGH_SCORE_THRESHOLD:.1f}.", **common)
            count = self.s.add_evidence(metric="n_titles", value=n, unit="titles", method="Titles in the distribution.", **common)
            out.evidence.extend([median, p25, p75, share, count])
            out.templates.append(
                FindingDraft(
                    statement=(
                        f"In {label}, the median {score_label} is {_fmt(median.value)} and the middle half of titles score between "
                        f"{_fmt(p25.value)} and {_fmt(p75.value)}; {_fmt(share.value, 1)}% of the {n} titles score "
                        f"{HIGH_SCORE_THRESHOLD:.1f} or higher."
                    ),
                    evidence_ids=[median.evidence_id, p25.evidence_id, p75.evidence_id, share.evidence_id, count.evidence_id],
                )
            )
            bins = histogram_from_counts(counts)
            self.s.add_chart(
                kind="histogram", title=f"{score_label} distribution: {label}", x_label=score_label, y_label="titles",
                series=[ChartSeries(name=label, points=[ChartPoint(x=edge, y=float(c)) for edge, c in bins])],
                evidence_ids=[median.evidence_id, share.evidence_id],
            )
        self.s.operations_run.append("rating_distribution")
        return out

    async def trend(self, label: str, by: TrendBy) -> OpResult:
        label = self._labels([label])[0]
        score_label, _ = self._metric_label()
        out = OpResult()
        with self.s.step("trend", detail=f"{label} by {by}"):
            trend_result, ds = await self._trend(label, by)
            frame = trend_result.frame
            if frame.empty:
                return out
            frame = frame.reset_index(drop=True)
            periods = [str(p) for p in frame["period"]]
            means = [float(m) for m in frame["mean_score"]]
            keep = set(range(len(frame)))
            if len(frame) > MAX_TREND_EVIDENCE_GROUPS:
                keep = {0, len(frame) - 1, int(pd.Series(means).idxmax()), int(pd.Series(means).idxmin())}
            per_period: dict[int, EvidenceItem] = {}
            for index in sorted(keep):
                row = frame.iloc[index]
                flags = self._flags(trend_result.provenance, int(row["n_titles"]))
                per_period[index] = self.s.add_evidence(
                    op="trend", metric="mean_score", cohort_label=label, subject=periods[index], value=_r(row["mean_score"]),
                    unit="score", dataset_ids=[ds], method=f"Mean {score_label} of titles in {periods[index]}.", flags=flags)
                out.evidence.append(per_period[index])
                out.evidence.append(self.s.add_evidence(
                    op="trend", metric="n_titles", cohort_label=label, subject=periods[index], value=int(row["n_titles"]),
                    unit="titles", dataset_ids=[ds], method=f"Titles in {periods[index]}.", flags=flags))
            first, last = 0, len(frame) - 1
            best = int(pd.Series(means).idxmax())
            change = self.s.add_evidence(
                op="trend", metric="mean_score_change", cohort_label=label, subject=f"{periods[first]} to {periods[last]}",
                value=_r(means[last] - means[first]), unit="score", dataset_ids=[ds],
                method=f"Mean {score_label} in {periods[last]} minus mean in {periods[first]}.")
            peak = self.s.add_evidence(
                op="trend", metric="highest_mean_score_period", cohort_label=label, subject=periods[best],
                value=_r(means[best]), text_value=periods[best], unit="score", dataset_ids=[ds],
                method=f"Period with the highest mean {score_label}.")
            out.evidence.extend([change, peak])
            if len(frame) >= 2:
                out.templates.append(
                    FindingDraft(
                        statement=(
                            f"In {label}, the mean {score_label} moved from {_fmt(means[first])} in {periods[first]} to "
                            f"{_fmt(means[last])} in {periods[last]} (change {_fmt(means[last] - means[first])}); the highest was "
                            f"{_fmt(means[best])} in {periods[best]}."
                        ),
                        evidence_ids=[per_period[first].evidence_id, per_period[last].evidence_id, change.evidence_id, peak.evidence_id],
                    )
                )
            self.s.add_chart(
                kind="line", title=f"Mean {score_label} by {by}: {label}", x_label=by, y_label=score_label,
                series=[ChartSeries(name=label, points=[ChartPoint(x=p, y=m) for p, m in zip(periods, means)])],
                evidence_ids=[e.evidence_id for e in per_period.values()],
            )
            self.s.add_chart(
                kind="bar", title=f"Titles per {by}: {label}", x_label=by, y_label="titles",
                series=[ChartSeries(name=label, points=[ChartPoint(x=p, y=float(n)) for p, n in zip(periods, frame["n_titles"])])],
            )
        self.s.operations_run.append("trend")
        return out

    async def top_titles(self, label: str, rank_by: RankBy, n: int) -> OpResult:
        label = self._labels([label])[0]
        n = max(1, min(int(n), 20))
        score_label, votes_label = self._metric_label()
        out = OpResult()
        with self.s.step("top titles", detail=f"{label} by {rank_by}"):
            items, ds = await self._items(label, rank_by, n)
            frame = items.frame
            mentions = []
            for _, row in frame.iterrows():
                common = {"op": "top_titles", "cohort_label": label, "subject": str(row["title"]), "dataset_ids": [ds]}
                score = self.s.add_evidence(metric="score", value=_r(row["score"]), unit="score", method=f"{score_label} of the title.", **common)
                votes = self.s.add_evidence(metric="votes", value=int(row["votes"]), unit=votes_label, method=f"{votes_label} of the title.", **common)
                out.evidence.extend([score, votes])
                mentions.append((row, score, votes))
            if mentions:
                shown = mentions[:5]
                listing = "; ".join(f"{r['title']} ({_fmt(s.value, 1)}, {_fmt_int(v.value)} {votes_label})" for r, s, v in shown)
                out.templates.append(
                    FindingDraft(
                        statement=f"Top titles in {label} by {score_label if rank_by == 'score' else votes_label}: {listing}.",
                        evidence_ids=[e.evidence_id for _, s, v in shown for e in (s, v)],
                    )
                )
            self.s.add_table(
                title=f"Top {len(frame)} titles in {label} by {rank_by}",
                columns=["rank", "title", "alternative title", "year", score_label, votes_label, "link"],
                rows=[[i + 1, r["title"], r["title_alt"], None if pd.isna(r["year"]) else int(r["year"]), _r(r["score"], 2), int(r["votes"]), r["url"]]
                      for i, (_, r) in enumerate(frame.iterrows())],
                evidence_ids=[e.evidence_id for e in out.evidence],
            )
        self.s.operations_run.append("top_titles")
        return out

    async def score_popularity_gap(self, labels: list[str] | None = None, top_n: int | None = None) -> OpResult:
        labels = self._labels(labels)
        top_n = top_n or self.s.top_n
        score_label, votes_label = self._metric_label()
        is_imdb = bool(self.s.source and self.s.source.id == "imdb")
        # IMDb cohorts can hold hundreds of thousands of titles, so take the most-voted sample;
        # Bangumi cohorts are already bounded by the API page caps, so take every title.
        limit = self.s.settings.imdb_items_limit if is_imdb else 10_000
        out = OpResult()
        with self.s.step("score-popularity gap", detail=", ".join(labels)):
            frames, ds_ids, provenances = [], {}, {}
            capped: set[str] = set()
            for label in labels:
                items, ds = await self._items(label, "votes", limit)
                frames.append(items.frame)
                ds_ids[label], provenances[label] = ds, items.provenance
                if len(items.frame) >= limit or items.provenance.truncated:
                    capped.add(label)
            combined = pd.concat([f for f in frames if not f.empty], ignore_index=True) if any(not f.empty for f in frames) else pd.DataFrame()
            if combined.empty:
                return out
            gap = compute_gap_frame(combined)
            method_note = (
                "gap = z(score) - z(log10(votes + 1)), z-scores over all titles in the comparison"
                + (f"; sample = the {limit} most-voted titles per cohort" if is_imdb else "")
            )
            for label in labels:
                summary = summarize_gap(gap, label, top_n)
                flags = self._flags(provenances[label], summary.n_titles, top_k=label in capped)
                common = {"op": "score_popularity_gap", "cohort_label": label, "dataset_ids": [ds_ids[label]], "flags": flags}
                avg = self.s.add_evidence(metric="avg_gap", value=summary.avg_gap, unit="z", method=f"Mean gap ({method_note}).", **common)
                med = self.s.add_evidence(metric="median_gap", value=summary.median_gap, unit="z", method=f"Median gap ({method_note}).", **common)
                count = self.s.add_evidence(metric="n_titles", value=summary.n_titles, unit="titles", method="Titles in the gap sample.", **common)
                out.evidence.extend([avg, med, count])
                highlighted = []
                for direction, part in (("positive", summary.top_positive), ("negative", summary.top_negative)):
                    for _, row in part.head(GAP_TITLES_PER_DIRECTION).iterrows():
                        title_common = {**common, "subject": str(row["title"])}
                        g = self.s.add_evidence(metric="gap", value=_r(row["gap"]), unit="z", method=f"Title gap, {direction} side ({method_note}).", **title_common)
                        s = self.s.add_evidence(metric="score", value=_r(row["score"]), unit="score", method=f"{score_label} of the title.", **title_common)
                        v = self.s.add_evidence(metric="votes", value=int(row["votes"]), unit=votes_label, method=f"{votes_label} of the title.", **title_common)
                        out.evidence.extend([g, s, v])
                        highlighted.append((direction, row, g, s, v))
                if highlighted:
                    pos = [h for h in highlighted if h[0] == "positive"][:1]
                    neg = [h for h in highlighted if h[0] == "negative"][:1]
                    parts = [f"In {label}, the average gap is {_fmt(avg.value)} (median {_fmt(med.value)})"]
                    ids = [avg.evidence_id, med.evidence_id]
                    for name, entry in (("rated highest relative to its audience", pos), ("rated lowest relative to its audience", neg)):
                        if entry:
                            _, row, g, s, v = entry[0]
                            parts.append(f"the title {name} is {row['title']} ({score_label} {_fmt(s.value, 1)}, {_fmt_int(v.value)} {votes_label}, gap {_fmt(g.value)})")
                            ids += [g.evidence_id, s.evidence_id, v.evidence_id]
                    out.templates.append(FindingDraft(statement="; ".join(parts) + ".", evidence_ids=ids))

            self.s.add_chart(
                kind="scatter", title=f"{score_label} vs log10({votes_label} + 1)", x_label=f"log10({votes_label} + 1)", y_label=score_label,
                series=[
                    ChartSeries(
                        name=label,
                        points=[ChartPoint(x=f"{p:.3f}", x_value=float(p), y=float(sc), label=str(t))
                                for p, sc, t in zip(part["popularity_log10"], part["score"], part["title"])],
                    )
                    for label, part in gap.groupby("cohort_label", sort=False)
                ],
            )
            table_rows = []
            for label in labels:
                summary = summarize_gap(gap, label, top_n)
                for direction, part in (("positive", summary.top_positive), ("negative", summary.top_negative)):
                    for _, r in part.iterrows():
                        table_rows.append([label, direction, r["title"], r["title_alt"], _r(r["score"], 2), int(r["votes"]), _r(r["gap"], 3), r["url"]])
            self.s.add_table(title="Largest score-popularity gaps", columns=["cohort", "side", "title", "alternative title", score_label, votes_label, "gap", "link"], rows=table_rows)
        self.s.operations_run.append("score_popularity_gap")
        return out

    # ================================================================== deterministic plans
    async def execute_plan(self, plan: AnalysisPlan) -> list[FindingDraft]:
        self.s.plan = plan
        self.s.top_n = plan.top_n
        caps = await self.use_source(plan.source)
        assert self.s.source is not None
        issues = self.s.source.validate_plan(plan, caps)
        if issues:
            raise PlanValidationError("The analysis plan is not valid for this source.", issues=issues)
        outcome = await self.resolve_cohorts(plan.source, plan.cohorts)
        if not outcome.ok:
            raise PlanValidationError("The analysis plan is not valid for this source.", issues=outcome.issues)
        labels = list(self.s.cohorts)
        templates: list[FindingDraft] = []
        for op in plan.operations:
            if op == "cohort_compare":
                templates += (await self.compare_cohorts(labels)).templates
            elif op == "rating_distribution":
                for label in labels:
                    templates += (await self.rating_distribution(label)).templates
            elif op == "trend":
                for label in labels:
                    templates += (await self.trend(label, plan.trend_by or caps.trend_by[0])).templates
            elif op == "top_titles":
                for label in labels:
                    templates += (await self.top_titles(label, plan.rank_by, plan.top_n)).templates
            elif op == "score_popularity_gap":
                templates += (await self.score_popularity_gap(labels, plan.top_n)).templates
        return templates


def evidence_table(items: list[EvidenceItem]) -> list[dict[str, Any]]:
    """Compact view of evidence for prompts and tool results."""
    rows = []
    for item in items:
        row: dict[str, Any] = {"id": item.evidence_id, "metric": item.metric}
        if item.cohort_label:
            row["cohort"] = item.cohort_label
        if item.subject:
            row["subject"] = item.subject
        if item.value is not None:
            row["value"] = item.value
        if item.text_value:
            row["text"] = item.text_value
        if item.unit:
            row["unit"] = item.unit
        if item.flags:
            row["flags"] = item.flags
        rows.append(row)
    return rows
