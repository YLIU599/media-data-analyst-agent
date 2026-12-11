"""Snapshot-diff upsert into silver with Delta Lake MERGE.

IMDb publishes full daily snapshots without a change feed, so the incremental load is a
diff of the new snapshot against the current silver table, keyed by tconst:

* key not in silver                       -> INSERT
* key present, business columns changed   -> UPDATE (row_hash differs), or re-activate
* key in silver but absent from snapshot  -> soft delete (is_active = false)
* key present and unchanged               -> untouched (no rewrite)

Re-running the same snapshot therefore inserts, updates and deletes nothing.

The statement is plain SQL run through ``spark.sql`` so the same code works on open-source
Spark + Delta (CI) and on Databricks serverless (Spark Connect).
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date

_IDENT = re.compile(r"^[A-Za-z_][A-Za-z0-9_.]*$")


@dataclass(frozen=True)
class MergeSpec:
    target: str
    source_view: str
    key: str
    business_columns: list[str]


@dataclass(frozen=True)
class MergeCounts:
    source_rows: int
    inserted: int
    updated: int
    soft_deleted: int

    @property
    def unchanged(self) -> int:
        return self.source_rows - self.inserted - self.updated


def _check_identifiers(spec: MergeSpec) -> None:
    for name in [spec.target, spec.source_view, spec.key, *spec.business_columns]:
        if not _IDENT.match(name):
            raise ValueError(f"Invalid identifier in merge spec: {name!r}")


def merge_sql(spec: MergeSpec, snapshot_date: str, run_id: str) -> str:
    _check_identifiers(spec)
    date.fromisoformat(snapshot_date)
    if not re.match(r"^[0-9A-Za-z-]+$", run_id):
        raise ValueError(f"Invalid run id {run_id!r}")

    cols = spec.business_columns
    update_business = ",\n    ".join(f"t.{c} = s.{c}" for c in cols)
    insert_columns = [spec.key, *cols, "row_hash", "is_active", "first_seen_snapshot", "last_changed_snapshot",
                      "removed_snapshot", "_updated_at", "_run_id"]
    insert_values = [f"s.{spec.key}", *[f"s.{c}" for c in cols], "s.row_hash", "true", "s.snapshot_date",
                     "s.snapshot_date", "CAST(NULL AS DATE)", "current_timestamp()", f"'{run_id}'"]
    return f"""MERGE INTO {spec.target} AS t
USING {spec.source_view} AS s
ON t.{spec.key} = s.{spec.key}
WHEN MATCHED AND (t.row_hash <> s.row_hash OR NOT t.is_active) THEN UPDATE SET
    {update_business},
    t.row_hash = s.row_hash,
    t.is_active = true,
    t.removed_snapshot = CAST(NULL AS DATE),
    t.last_changed_snapshot = s.snapshot_date,
    t._updated_at = current_timestamp(),
    t._run_id = '{run_id}'
WHEN NOT MATCHED THEN INSERT ({", ".join(insert_columns)})
    VALUES ({", ".join(insert_values)})
WHEN NOT MATCHED BY SOURCE AND t.is_active THEN UPDATE SET
    t.is_active = false,
    t.removed_snapshot = DATE'{snapshot_date}',
    t._updated_at = current_timestamp(),
    t._run_id = '{run_id}'"""


def counts_from_metrics(metrics: dict[str, str], source_rows: int) -> MergeCounts:
    """Map Delta's MERGE operationMetrics to insert / update / soft-delete counts.

    Delta reports matched updates and not-matched-by-source updates separately
    (numTargetRowsMatchedUpdated, numTargetRowsNotMatchedBySourceUpdated); older versions
    only report the combined numTargetRowsUpdated.
    """

    def get(name: str) -> int | None:
        value = metrics.get(name)
        return None if value is None else int(value)

    inserted = get("numTargetRowsInserted") or 0
    soft_deleted = get("numTargetRowsNotMatchedBySourceUpdated")
    matched = get("numTargetRowsMatchedUpdated")
    total_updated = get("numTargetRowsUpdated") or 0
    if matched is None:
        matched = total_updated - (soft_deleted or 0)
    return MergeCounts(source_rows=source_rows, inserted=inserted, updated=matched, soft_deleted=soft_deleted or 0)
