"""First task of the scheduled job: land today's snapshot, or decide there is nothing to load.

    action = "load"  ->  the bronze, silver and gold tasks run for snapshot_date
    action = "skip"  ->  they do not run; the run is logged in imdb_ops.pipeline_runs as skipped

A run is skipped when the source has not been updated since the last successful load: either
its Last-Modified date is not newer, or the downloaded files have the same SHA-256 as the last
loaded snapshot. A snapshot_date passed in by hand (a manually uploaded snapshot) is loaded as is.
"""

from __future__ import annotations

import time
from datetime import datetime, timezone
from typing import Any

from imdb_lakehouse import download
from imdb_lakehouse.config import PipelineConfig
from imdb_lakehouse.quality import DqLog


def decide(requested: str | None, remote_date: str, previous: str | None) -> tuple[str, str]:
    """(action, reason) before any download. Pure, so CI can test it without Spark."""
    if requested:
        return "load", "requested"
    if previous and remote_date <= previous:
        return "skip", "source_not_updated"
    return "download", "new_snapshot"


def land(spark, *, landing_root: str, catalog: str | None, requested_date: str = "",
         code_version: str = "unknown", log=print) -> dict[str, Any]:
    from imdb_lakehouse.runlog import ensure_schemas, last_successful_snapshot, write_run  # needs pyspark

    started_at = datetime.now(timezone.utc)
    clock = time.perf_counter()
    modified = download.remote_last_modified()
    remote_date = download.snapshot_date_of(modified)
    config = PipelineConfig(snapshot_date=requested_date or remote_date, landing_root=landing_root,
                            catalog=catalog, stage="all", code_version=code_version)
    ensure_schemas(spark, config)
    previous = last_successful_snapshot(spark, config)
    action, reason = decide(requested_date or None, remote_date, previous)

    snapshot_date = config.snapshot_date
    if action == "download":
        # The download repeats the HEAD requests (CDN edges can disagree), so it checks the date
        # again and never writes into the folder of a snapshot that is already loaded.
        manifest = download.download_snapshot(landing_root, overwrite=True, newer_than=previous, log=log)
        if manifest is None:
            action, reason = "skip", "source_not_updated"
        elif previous and download.same_content(manifest, download.read_manifest(landing_root, previous)):
            snapshot_date = manifest["snapshot_date"]
            download.remove_snapshot(landing_root, snapshot_date)
            action, reason = "skip", "same_content_as_last_load"
        else:
            snapshot_date, action = manifest["snapshot_date"], "load"

    result = {
        "action": action,
        "reason": reason,
        "snapshot_date": snapshot_date,
        "previous_snapshot": previous,
        "source_last_modified": {name: ts.isoformat() for name, ts in modified.items()},
        "seconds": round(time.perf_counter() - clock, 1),
    }
    land_config = PipelineConfig(snapshot_date=snapshot_date, landing_root=landing_root, catalog=catalog,
                                 stage="land", code_version=code_version, run_id=config.run_id)
    write_run(spark, land_config, status="skipped" if action == "skip" else "succeeded", started_at=started_at,
              finished_at=datetime.now(timezone.utc), report=result, dq=DqLog())
    log(f"land: {action} ({reason}), snapshot {snapshot_date}, previous {previous}")
    return result
