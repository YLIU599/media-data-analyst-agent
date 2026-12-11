"""Landing-zone snapshots written by scripts/imdb_download.py.

Layout: {landing_root}/imdb/snapshot_date=YYYY-MM-DD/{title.basics.tsv.gz, title.ratings.tsv.gz, _manifest.json}
On Databricks the landing root is a Unity Catalog volume, which is readable as a local path.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

from imdb_lakehouse.config import PipelineConfig


@dataclass(frozen=True)
class SnapshotFile:
    path: str
    data_rows: int | None
    columns: list[str] | None
    sha256: str | None


def read_manifest(config: PipelineConfig) -> dict:
    manifest_path = Path(config.snapshot_dir()) / "_manifest.json"
    if not manifest_path.exists():
        raise FileNotFoundError(f"No manifest for snapshot {config.snapshot_date} at {manifest_path}")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if manifest.get("snapshot_date") != config.snapshot_date:
        raise ValueError(f"Manifest snapshot_date {manifest.get('snapshot_date')} does not match {config.snapshot_date}")
    return manifest


def snapshot_file(config: PipelineConfig, manifest: dict, file_name: str) -> SnapshotFile:
    info = manifest.get("files", {}).get(file_name, {})
    return SnapshotFile(
        path=f"{config.snapshot_dir()}/{file_name}",
        data_rows=info.get("data_rows"),
        columns=info.get("columns"),
        sha256=info.get("sha256"),
    )
