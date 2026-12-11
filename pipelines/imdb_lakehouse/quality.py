"""Data-quality checks and gates.

Each check produces a DqResult. ``error`` checks before a MERGE stop the run before any
silver or gold table is touched; ``error`` checks after a MERGE fail the run (the runbook
explains how to RESTORE the previous Delta version). ``warn`` checks are recorded only;
new thresholds start as warnings and are promoted once real runs show their normal range.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any, Literal

Severity = Literal["error", "warn"]


@dataclass
class DqResult:
    check_name: str
    table_name: str
    severity: Severity
    passed: bool
    observed: Any
    threshold: Any
    details: str = ""

    def as_row(self, run_id: str, snapshot_date: str) -> dict[str, Any]:
        row = asdict(self)
        row["observed"] = str(self.observed)
        row["threshold"] = str(self.threshold)
        row["run_id"] = run_id
        row["snapshot_date"] = snapshot_date
        return row


class DataQualityError(RuntimeError):
    def __init__(self, failures: list[DqResult]) -> None:
        super().__init__("; ".join(f"{f.check_name} on {f.table_name}: observed {f.observed}, expected {f.threshold}" for f in failures))
        self.failures = failures


@dataclass
class DqLog:
    results: list[DqResult] = field(default_factory=list)

    def add(self, result: DqResult) -> DqResult:
        self.results.append(result)
        return result

    def gate(self, results: list[DqResult]) -> None:
        """Raise if any error-level check in ``results`` failed."""
        failures = [r for r in results if r.severity == "error" and not r.passed]
        if failures:
            raise DataQualityError(failures)

    @property
    def failed_errors(self) -> list[DqResult]:
        return [r for r in self.results if r.severity == "error" and not r.passed]


def check_equal(name: str, table: str, observed: Any, expected: Any, severity: Severity = "error", details: str = "") -> DqResult:
    return DqResult(name, table, severity, observed == expected, observed, expected, details)


def check_columns(table: str, observed: list[str], expected: list[str]) -> DqResult:
    return DqResult("source_columns", table, "error", list(observed) == list(expected), observed, expected,
                    "Header of the source file must match the documented IMDb columns.")


def check_ratio_at_most(name: str, table: str, numerator: int, denominator: int, limit: float, severity: Severity = "warn") -> DqResult:
    ratio = (numerator / denominator) if denominator else 0.0
    return DqResult(name, table, severity, ratio <= limit, round(ratio, 6), f"<= {limit}", f"{numerator} of {denominator}")


def check_ratio_at_least(name: str, table: str, numerator: int, denominator: int, limit: float, severity: Severity = "warn") -> DqResult:
    ratio = (numerator / denominator) if denominator else 1.0
    return DqResult(name, table, severity, ratio >= limit, round(ratio, 6), f">= {limit}", f"{numerator} of {denominator}")


def check_not_shrunk(table: str, staged_rows: int, active_rows: int, min_ratio: float) -> DqResult:
    """Guards the soft-delete branch of the MERGE against a truncated snapshot."""
    if active_rows == 0:
        return DqResult("snapshot_not_truncated", table, "warn", True, staged_rows, "first load", "No active rows yet.")
    return check_ratio_at_least("snapshot_not_truncated", table, staged_rows, active_rows, min_ratio, severity="warn")
