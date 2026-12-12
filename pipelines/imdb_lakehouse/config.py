from __future__ import annotations

import re
import uuid
from dataclasses import dataclass, field
from datetime import date, datetime, timezone

from imdb_lakehouse.contract import SCHEMA_NAMES

_IDENT = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


@dataclass
class PipelineConfig:
    snapshot_date: str
    landing_root: str
    catalog: str | None = None  # Unity Catalog name on Databricks; None for local Spark
    stage: str = "all"  # all | bronze | silver | gold; "land" only labels the land task's run log row
    verify_idempotent: bool = False
    force: bool = False
    bronze_keep_snapshots: int = 2
    quarantine_max_ratio: float = 0.001
    min_staged_ratio: float = 0.9
    join_coverage_min: float = 0.99
    report_dir: str | None = None
    code_version: str = "unknown"
    run_id: str = field(default_factory=lambda: datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ") + "-" + uuid.uuid4().hex[:6])

    def __post_init__(self) -> None:
        date.fromisoformat(self.snapshot_date)  # raises on anything that is not YYYY-MM-DD
        if self.catalog is not None and not _IDENT.match(self.catalog):
            raise ValueError(f"Invalid catalog name {self.catalog!r}")
        if not re.match(r"^[0-9TZ-]+-[0-9a-f]{6}$", self.run_id):
            raise ValueError(f"Invalid run id {self.run_id!r}")
        if self.stage not in {"all", "land", "bronze", "silver", "gold"}:
            raise ValueError(f"Unknown stage {self.stage!r}")

    def schema(self, layer: str) -> str:
        name = SCHEMA_NAMES[layer]
        return f"{self.catalog}.{name}" if self.catalog else name

    def table(self, layer: str, name: str) -> str:
        return f"{self.schema(layer)}.{name}"

    def snapshot_dir(self) -> str:
        return f"{self.landing_root.rstrip('/')}/imdb/snapshot_date={self.snapshot_date}"
