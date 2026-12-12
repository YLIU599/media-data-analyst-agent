"""Export the platform record of one Databricks job run, without user names, URLs or paths.

    python scripts/export_job_run.py <run_id> docs/evidence/databricks/job_run_<snapshot_date>.json

Reads `databricks jobs get-run <run_id> -o json` (the CLI must be on PATH and logged in) and
keeps a fixed set of fields: run and task ids, states, start and end times, durations, job
parameters, and each task's stage and code version.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path


def _iso(ms: int | None) -> str | None:
    if not ms:
        return None
    return datetime.fromtimestamp(ms / 1000, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _seconds(ms: int | None) -> float | None:
    return None if ms is None else round(ms / 1000, 1)


def sanitize(run: dict) -> dict:
    tasks = []
    for task in sorted(run.get("tasks", []), key=lambda t: t.get("start_time") or 0):
        params = (task.get("notebook_task") or {}).get("base_parameters") or {}
        start, end = task.get("start_time"), task.get("end_time")
        tasks.append(
            {
                "task_key": task["task_key"],
                "task_run_id": task.get("run_id"),
                "depends_on": [d["task_key"] for d in task.get("depends_on", [])],
                "result_state": (task.get("state") or {}).get("result_state"),
                "start_time": _iso(start),
                "end_time": _iso(end),
                "wall_seconds": _seconds(end - start) if start and end else None,
                "execution_seconds": _seconds(task.get("execution_duration")),
                "attempt_number": task.get("attempt_number"),
                "stage": params.get("stage"),
                "code_version": params.get("code_version"),
            }
        )
    return {
        "record": "databricks jobs get-run (platform record, personal fields removed)",
        "job_id": run.get("job_id"),
        "run_id": run.get("run_id"),
        "trigger": run.get("trigger"),
        "job_parameters": {p["name"]: p.get("value", p.get("default")) for p in run.get("job_parameters", [])},
        "result_state": (run.get("state") or {}).get("result_state"),
        "start_time": _iso(run.get("start_time")),
        "end_time": _iso(run.get("end_time")),
        "run_seconds": _seconds(run.get("run_duration")),
        "tasks": tasks,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("run_id")
    parser.add_argument("out", type=Path)
    args = parser.parse_args(argv)
    raw = subprocess.run(
        ["databricks", "jobs", "get-run", args.run_id, "-o", "json"], check=True, capture_output=True, text=True
    ).stdout
    record = sanitize(json.loads(raw))
    text = json.dumps(record, indent=2) + "\n"
    if "@" in text or "/Users/" in text:
        print("Refusing to write: the record still contains a user name or path.", file=sys.stderr)
        return 1
    args.out.write_text(text, encoding="utf-8")
    print(f"Wrote {args.out} ({len(record['tasks'])} tasks, {record['result_state']})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
