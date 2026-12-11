"""Numeric claim verifier: every number in a statement must come from the evidence it cites.

This is a code check, not a model judgement. It extracts numbers from a statement and
matches each one against the values of the cited evidence items, allowing for the rounding
the statement shows. Numbers that appear in the cited items' labels, subjects or method
text (years, "8.0" in "score >= 8.0", digits in a title) are also allowed.

Signs are compared as absolute values ("lower by 0.12" is fine for a value of -0.12);
direction words are left to the critic.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from app.contracts.evidence import EvidenceItem

# 12,345 | 12345 | 3.14 | .5 | 45% ; a leading sign is ignored (absolute comparison)
_NUMBER = re.compile(r"(?<![\w.])(\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?|\.\d+)(%?)")


@dataclass(frozen=True)
class ExtractedNumber:
    text: str
    value: float
    decimals: int


@dataclass(frozen=True)
class VerifierResult:
    status: str  # verified | mismatch | no_numbers | uncited
    unmatched: tuple[str, ...] = ()
    unknown_ids: tuple[str, ...] = ()

    @property
    def detail(self) -> str | None:
        if self.unknown_ids:
            return f"Unknown evidence IDs: {', '.join(self.unknown_ids)}"
        if self.unmatched:
            return f"Numbers not found in the cited evidence: {', '.join(self.unmatched)}"
        return None


def extract_numbers(text: str) -> list[ExtractedNumber]:
    numbers = []
    for match in _NUMBER.finditer(text):
        raw = match.group(1)
        cleaned = raw.replace(",", "")
        decimals = len(cleaned.split(".")[1]) if "." in cleaned else 0
        numbers.append(ExtractedNumber(text=match.group(0), value=float(cleaned), decimals=decimals))
    return numbers


def _matches(number: ExtractedNumber, candidate: float) -> bool:
    """True if the number is a correct rounding of the candidate to the decimals it shows.

    The tolerance is half a unit in the last shown digit (either direction at the half, so
    round-half-up and round-half-even both pass). There is deliberately no relative
    tolerance: on a 1-10 rating scale even 0.5% would accept a wrong second decimal.
    """
    return abs(abs(candidate) - number.value) <= 0.5 * 10 ** (-number.decimals) + 1e-9


def _allowed_values(cited: list[EvidenceItem], extra: list[float]) -> list[float]:
    values = [abs(v) for v in extra]
    for item in cited:
        if item.value is not None:
            values.append(abs(item.value))
        for text in (item.cohort_label, item.subject, item.text_value, item.method):
            if text:
                values.extend(n.value for n in extract_numbers(text))
    return values


def verify_statement(
    statement: str,
    evidence_ids: list[str],
    evidence: dict[str, EvidenceItem],
    *,
    extra_allowed: list[float] | None = None,
    require_citation: bool = True,
) -> VerifierResult:
    unknown = tuple(i for i in evidence_ids if i not in evidence)
    if unknown:
        return VerifierResult(status="uncited", unknown_ids=unknown)
    numbers = extract_numbers(statement)
    if require_citation and not evidence_ids:
        return VerifierResult(status="uncited" if numbers else "no_numbers")
    if not numbers:
        return VerifierResult(status="no_numbers")
    allowed = _allowed_values([evidence[i] for i in evidence_ids], extra_allowed or [])
    unmatched = tuple(n.text for n in numbers if not any(_matches(n, a) for a in allowed))
    if unmatched:
        return VerifierResult(status="mismatch", unmatched=unmatched)
    return VerifierResult(status="verified")
