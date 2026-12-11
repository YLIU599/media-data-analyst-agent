"""PROTECTED TEST: numeric claim verification. Do not loosen tolerances to make CI pass."""

from __future__ import annotations

from app.agents.verifier import extract_numbers, verify_statement
from app.contracts.evidence import EvidenceItem


def _ev(eid: str, value: float | None, **kw) -> EvidenceItem:
    return EvidenceItem(evidence_id=eid, op="cohort_compare", metric=kw.pop("metric", "mean_score"), value=value,
                        method=kw.pop("method", "test"), **kw)


EVIDENCE = {
    "E1": _ev("E1", 5.8071, cohort_label="2025-spring"),
    "E2": _ev("E2", 5.9298, cohort_label="2025-summer"),
    "E3": _ev("E3", -0.1227, metric="mean_score_diff", cohort_label="2025-spring vs 2025-summer"),
    "E4": _ev("E4", 1503.75, metric="mean_votes"),
    "E5": _ev("E5", 12.34, metric="share_score_ge_8", method="Share of titles with score >= 8.0."),
    "E6": _ev("E6", 98, metric="n_titles"),
}


def test_correct_numbers_with_display_rounding_pass():
    result = verify_statement("Spring averaged 5.81 versus 5.93 in summer, a gap of 0.12.", ["E1", "E2", "E3"], EVIDENCE)
    assert result.status == "verified"


def test_a_single_wrong_digit_is_a_mismatch():
    result = verify_statement("Spring averaged 5.91 versus 5.93 in summer.", ["E1", "E2"], EVIDENCE)
    assert result.status == "mismatch"
    assert result.unmatched == ("5.91",)


def test_numbers_must_come_from_cited_evidence_not_any_evidence():
    result = verify_statement("Spring averaged 5.81 and summer 5.93.", ["E1"], EVIDENCE)
    assert result.status == "mismatch"


def test_uncited_or_unknown_ids():
    assert verify_statement("Spring averaged 5.81.", [], EVIDENCE).status == "uncited"
    assert verify_statement("Spring averaged 5.81.", ["E99"], EVIDENCE).status == "uncited"


def test_no_numbers():
    assert verify_statement("Summer scored higher than spring.", ["E3"], EVIDENCE).status == "no_numbers"


def test_thousands_separators_percentages_and_method_constants():
    assert verify_statement("Titles averaged 1,504 ratings.", ["E4"], EVIDENCE).status == "verified"
    assert verify_statement("12.3% of titles score 8.0 or higher.", ["E5"], EVIDENCE).status == "verified"
    assert verify_statement("98 titles in 2025-spring.", ["E6", "E1"], EVIDENCE).status == "verified"


def test_hallucinated_count_is_caught():
    assert verify_statement("There were 120 titles.", ["E6"], EVIDENCE).status == "mismatch"


def test_extraction():
    numbers = [n.value for n in extract_numbers("From 1,234.5 to 7% and .25, title 86 EIGHTY-SIX")]
    assert numbers == [1234.5, 7.0, 0.25, 86.0]
