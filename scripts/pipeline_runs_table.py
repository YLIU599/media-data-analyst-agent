"""Build the README table of recent pipeline runs from imdb_ops.pipeline_runs.

    uv run python scripts/pipeline_runs_table.py                          # print the table
    uv run python scripts/pipeline_runs_table.py --write --json docs/evidence/databricks/pipeline_runs.json

One row per job run day: the snapshot loaded, silver inserts / updates / soft deletes for titles
and ratings, quality checks and the time from the first to the last stage. Days the land task
skipped are shown as skips. With --write the table replaces the block between the run-table
markers in README.md; --json saves the rows read from the warehouse, so the table can be checked
against them.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections import defaultdict
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.core.config import get_settings  # noqa: E402

README = ROOT / "README.md"
START, END = "<!-- pipeline-runs:start -->", "<!-- pipeline-runs:end -->"
SQL = (
    "SELECT run_id, snapshot_date, stage, status, started_at, finished_at, metrics_json "
    "FROM {catalog}.imdb_ops.pipeline_runs ORDER BY started_at"
)


def read_runs() -> list[dict]:
    from databricks import sql
    from databricks.sdk.core import Config

    s = get_settings()
    host = (s.databricks_server_hostname or "").replace("https://", "")
    auth = {"access_token": s.databricks_token} if s.databricks_token else {
        "credentials_provider": lambda: Config(profile=s.databricks_profile, host=f"https://{host}").authenticate}
    with sql.connect(server_hostname=host, http_path=s.databricks_http_path, **auth) as conn, conn.cursor() as cur:
        cur.execute(SQL.format(catalog=s.databricks_catalog))
        columns = [d[0] for d in cur.description]
        return [dict(zip(columns, row)) for row in cur.fetchall()]


def _changes(silver: dict, table: str) -> str:
    t = silver.get(table, {})
    return f"{t.get('inserted', 0):,} / {t.get('updated', 0):,} / {t.get('soft_deleted', 0):,}"


def table_rows(runs: list[dict]) -> list[dict]:
    """Group stage rows into one row per load (by snapshot) or per skip."""
    loads: dict[str, list[dict]] = defaultdict(list)
    rows = []
    for run in runs:
        metrics = json.loads(run["metrics_json"] or "{}")
        run = run | {"metrics": metrics}
        if run["stage"] == "land":
            if run["status"] == "skipped":
                rows.append({"started": run["started_at"], "snapshot": str(run["snapshot_date"]),
                             "result": f"skipped ({metrics.get('reason', 'no new snapshot')})"})
            continue
        loads[str(run["snapshot_date"])].append(run)
    for snapshot, stages in loads.items():
        silver = next((r for r in reversed(stages) if r["stage"] in ("silver", "all") and r["status"] == "succeeded"), None)
        gold = next((r for r in reversed(stages) if r["stage"] in ("gold", "all") and r["status"] == "succeeded"), None)
        checks = failed = 0
        for r in stages:
            summary = r["metrics"].get("dq_summary") or {}
            checks += summary.get("checks", 0)
            failed += summary.get("failed_errors", 0) + summary.get("failed_warnings", 0)
        started, finished = min(r["started_at"] for r in stages), max(r["finished_at"] for r in stages)
        silver_metrics = (silver or {}).get("metrics", {}).get("silver", {})
        rows.append({
            "started": started,
            "snapshot": snapshot,
            "result": "loaded" if gold else "failed",
            "titles": _changes(silver_metrics, "titles") if silver else "-",
            "ratings": _changes(silver_metrics, "title_ratings") if silver else "-",
            "checks": f"{checks - failed} / {checks} passed",
            "minutes": f"{(finished - started).total_seconds() / 60:.1f}",
        })
    return sorted(rows, key=lambda r: r["started"])


def markdown(rows: list[dict], last: int) -> str:
    lines = ["| Run (UTC) | Snapshot | Result | Titles: inserted / updated / soft-deleted | Ratings: inserted / updated / soft-deleted "
             "| Quality checks | Minutes |", "|---|---|---|---|---|---|---|"]
    for r in rows[-last:]:
        when = r["started"].strftime("%Y-%m-%d %H:%M") if isinstance(r["started"], datetime) else str(r["started"])
        lines.append(f"| {when} | {r['snapshot']} | {r['result']} | {r.get('titles', '-')} | {r.get('ratings', '-')} | "
                     f"{r.get('checks', '-')} | {r.get('minutes', '-')} |")
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--last", type=int, default=10)
    parser.add_argument("--write", action="store_true", help="Replace the run table in README.md.")
    parser.add_argument("--json", type=Path, default=None, help="Save the pipeline_runs rows read from the warehouse.")
    args = parser.parse_args()
    runs = read_runs()
    text = markdown(table_rows(runs), args.last)
    if args.json:
        args.json.write_text(json.dumps(runs, indent=2, default=str) + "\n", encoding="utf-8")
    if not args.write:
        print(text)
        return
    readme = README.read_text(encoding="utf-8")
    if START not in readme or END not in readme:
        sys.exit("README.md has no pipeline-runs markers")
    readme = re.sub(re.escape(START) + r".*?" + re.escape(END), lambda _: f"{START}\n{text}\n{END}", readme, flags=re.S)
    README.write_text(readme, encoding="utf-8", newline="\n")
    print("updated README.md")


if __name__ == "__main__":
    main()
