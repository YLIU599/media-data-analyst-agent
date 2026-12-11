"""Run read-only SQL on the Databricks SQL warehouse and print the result (for evidence and checks).

Uses the same connection settings as the app (.env): a token, or a CLI profile for OAuth.

    uv run python scripts/db_sql.py "SELECT COUNT(*) FROM workspace.imdb_gold.title_ratings"
    uv run python scripts/db_sql.py --json out.json "DESCRIBE HISTORY workspace.imdb_silver.titles LIMIT 5"
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.core.config import get_settings  # noqa: E402
from app.sources.imdb.queries import _FORBIDDEN  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("sql", nargs="+", help="One or more statements, each run separately.")
    parser.add_argument("--json", type=Path, default=None)
    args = parser.parse_args()

    from databricks import sql
    from databricks.sdk.core import Config

    s = get_settings()
    host = (s.databricks_server_hostname or "").replace("https://", "")
    auth = {"access_token": s.databricks_token} if s.databricks_token else {
        "credentials_provider": lambda: Config(profile=s.databricks_profile, host=f"https://{host}").authenticate}
    out = []
    with sql.connect(server_hostname=host, http_path=s.databricks_http_path, **auth) as conn, conn.cursor() as cur:
        for statement in args.sql:
            first_word = statement.strip().split()[0].upper()
            if first_word not in {"SELECT", "WITH", "DESCRIBE", "SHOW"} or ";" in statement or _FORBIDDEN.search(statement):
                raise SystemExit(f"Refusing a statement that is not a single read: {statement[:60]}")
            cur.execute(statement)
            columns = [d[0] for d in cur.description]
            rows = [dict(zip(columns, row)) for row in cur.fetchall()]
            out.append({"sql": statement, "rows": rows})
            print(f"-- {statement}")
            for row in rows[:50]:
                print(json.dumps(row, default=str))
    if args.json:
        args.json.write_text(json.dumps(out, indent=2, default=str), encoding="utf-8")


if __name__ == "__main__":
    main()
