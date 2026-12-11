"""Record Bangumi /v0/subjects responses for a set of months into a test fixture.

The fixture keeps only the fields the analysis uses (id, names, date, rating, collection
total) so tests can replay real API pages without network access.

Usage:
    uv run python scripts/record_bangumi_fixture.py --year 2025 --months 3 4 5 6 7 8 \
        --out tests/fixtures/bangumi/2025_spring_summer.json
"""

from __future__ import annotations

import argparse
import json
import time
from datetime import datetime, timezone
from pathlib import Path

import httpx

API = "https://api.bgm.tv"
USER_AGENT = "media-data-analyst-agent/2.0 (test fixture recorder)"


def _trim(item: dict) -> dict:
    rating = item.get("rating") or {}
    collection = item.get("collection") or {}
    return {
        "id": item.get("id"),
        "name": item.get("name"),
        "name_cn": item.get("name_cn"),
        "date": item.get("date"),
        "rating": {"score": rating.get("score"), "total": rating.get("total")},
        "collection": {"total": collection.get("total")} if collection else {},
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--year", type=int, required=True)
    parser.add_argument("--months", type=int, nargs="+", required=True)
    parser.add_argument("--page-limit", type=int, default=4)
    parser.add_argument("--per-page", type=int, default=25)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()

    months: dict[str, dict] = {}
    with httpx.Client(base_url=API, headers={"User-Agent": USER_AGENT}, timeout=30) as client:
        for month in args.months:
            pages = []
            total = None
            for page in range(args.page_limit):
                params = {
                    "type": 2,
                    "year": args.year,
                    "month": month,
                    "sort": "rank",
                    "limit": args.per_page,
                    "offset": page * args.per_page,
                }
                payload = client.get("/v0/subjects", params=params).raise_for_status().json()
                total = payload.get("total")
                items = [_trim(x) for x in payload.get("data", [])]
                pages.append(items)
                time.sleep(0.2)
                if len(items) < args.per_page:
                    break
            months[f"{args.year}-{month:02d}"] = {"total": total, "pages": pages}

    fixture = {
        "recorded_at": datetime.now(timezone.utc).isoformat(),
        "endpoint": "GET /v0/subjects?type=2&sort=rank",
        "page_limit": args.page_limit,
        "per_page": args.per_page,
        "months": months,
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(fixture, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"Wrote {args.out} ({sum(len(p) for m in months.values() for p in m['pages'])} items)")


if __name__ == "__main__":
    main()
