"""Download one IMDb snapshot (title.basics + title.ratings) into a landing directory.

IMDb publishes full daily snapshots of its non-commercial datasets and no change feed,
so every download is a complete snapshot. Each run writes:

    {landing}/imdb/snapshot_date=YYYY-MM-DD/
        title.basics.tsv.gz
        title.ratings.tsv.gz
        _manifest.json

snapshot_date is the newest Last-Modified date (UTC) of the two files. The manifest
records URL, Last-Modified, byte size, SHA-256, header columns and data-row count for
each file; the pipeline reconciles its bronze row counts against these numbers.

Data source: IMDb Non-Commercial Datasets (https://developer.imdb.com/non-commercial-datasets/).
Information courtesy of IMDb (https://www.imdb.com). Used with permission. Personal and
non-commercial use only; the raw files are never committed to this repository.

Usage:
    uv run python scripts/imdb_download.py --landing ../_data/imdb_landing
"""

from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import sys
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path

import httpx

BASE_URL = "https://datasets.imdbws.com"
FILES = ("title.basics.tsv.gz", "title.ratings.tsv.gz")
USER_AGENT = "media-data-analyst-agent/2.0 (snapshot downloader)"


def _last_modified(client: httpx.Client, name: str) -> datetime:
    response = client.head(f"{BASE_URL}/{name}")
    response.raise_for_status()
    return parsedate_to_datetime(response.headers["last-modified"]).astimezone(timezone.utc)


def _download(client: httpx.Client, name: str, dest: Path) -> tuple[str, int, str]:
    """Stream one file to dest. Returns (sha256, byte size, Last-Modified header)."""
    digest = hashlib.sha256()
    size = 0
    tmp = dest.with_suffix(dest.suffix + ".part")
    with client.stream("GET", f"{BASE_URL}/{name}") as response:
        response.raise_for_status()
        last_modified = response.headers["last-modified"]
        with tmp.open("wb") as handle:
            for chunk in response.iter_bytes(chunk_size=1 << 20):
                handle.write(chunk)
                digest.update(chunk)
                size += len(chunk)
    tmp.replace(dest)
    return digest.hexdigest(), size, last_modified


def _profile_rows(path: Path) -> tuple[list[str], int]:
    """Return header columns and the number of data rows (lines after the header)."""
    with gzip.open(path, "rt", encoding="utf-8", newline="\n") as handle:
        header = handle.readline().rstrip("\n").split("\t")
        rows = sum(1 for _ in handle)
    return header, rows


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--landing", type=Path, required=True, help="Landing root directory.")
    parser.add_argument(
        "--overwrite",
        action="store_true",
        help="Replace an existing snapshot folder whose files differ from the source.",
    )
    args = parser.parse_args(argv)

    with httpx.Client(timeout=httpx.Timeout(60.0, read=300.0), headers={"User-Agent": USER_AGENT}) as client:
        modified = {name: _last_modified(client, name) for name in FILES}
        snapshot_date = max(modified.values()).date().isoformat()
        target = args.landing / "imdb" / f"snapshot_date={snapshot_date}"
        manifest_path = target / "_manifest.json"

        if manifest_path.exists():
            existing = json.loads(manifest_path.read_text(encoding="utf-8"))
            same = all(
                existing["files"][name]["last_modified"] == modified[name].isoformat()
                for name in FILES
            )
            if same:
                print(f"Snapshot {snapshot_date} already downloaded at {target}")
                return 0
            if not args.overwrite:
                print(
                    f"Snapshot folder {target} exists but the source files changed since it was "
                    "written. Re-run with --overwrite to replace it.",
                    file=sys.stderr,
                )
                return 2

        target.mkdir(parents=True, exist_ok=True)
        files: dict[str, dict] = {}
        for name in FILES:
            dest = target / name
            print(f"Downloading {name} ...", flush=True)
            sha256, size, last_modified_header = _download(client, name, dest)
            columns, rows = _profile_rows(dest)
            files[name] = {
                "url": f"{BASE_URL}/{name}",
                "last_modified": parsedate_to_datetime(last_modified_header)
                .astimezone(timezone.utc)
                .isoformat(),
                "bytes": size,
                "sha256": sha256,
                "columns": columns,
                "data_rows": rows,
            }
            print(f"  {size:,} bytes, {rows:,} data rows", flush=True)

    manifest = {
        "dataset": "imdb-non-commercial",
        "snapshot_date": snapshot_date,
        "downloaded_at": datetime.now(timezone.utc).isoformat(),
        "files": files,
    }
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    print(f"Wrote {manifest_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
