"""Download one IMDb snapshot (title.basics + title.ratings) into a landing directory.

IMDb publishes full daily snapshots of its non-commercial datasets and no change feed,
so every download is a complete snapshot. Each run writes:

    {landing}/imdb/snapshot_date=YYYY-MM-DD/
        title.basics.tsv.gz
        title.ratings.tsv.gz
        _manifest.json

The download code lives in pipelines/imdb_lakehouse/download.py, which the scheduled job's
land task also uses. snapshot_date is the newest Last-Modified date (UTC) of the two files.

Data source: IMDb Non-Commercial Datasets (https://developer.imdb.com/non-commercial-datasets/).
Information courtesy of IMDb (https://www.imdb.com). Used with permission. Personal and
non-commercial use only; the raw files are never committed to this repository.

Usage:
    uv run python scripts/imdb_download.py --landing ../_data/imdb_landing
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "pipelines"))

from imdb_lakehouse.download import download_snapshot  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--landing", type=Path, required=True, help="Landing root directory.")
    parser.add_argument(
        "--overwrite",
        action="store_true",
        help="Replace an existing snapshot folder whose files differ from the source.",
    )
    args = parser.parse_args(argv)
    try:
        download_snapshot(args.landing, overwrite=args.overwrite, log=lambda message: print(message, flush=True))
    except FileExistsError as exc:
        print(f"{exc} Re-run with --overwrite to replace it.", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
