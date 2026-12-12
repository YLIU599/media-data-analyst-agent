"""Download one IMDb snapshot (title.basics + title.ratings) into a landing directory.

Shared by scripts/imdb_download.py (local) and the job's land task on Databricks, so it
uses only the standard library: serverless compute has no httpx.

IMDb publishes full daily snapshots and no change feed, so every download is a complete
snapshot. snapshot_date is the newest Last-Modified date (UTC) of the two files. The
manifest records URL, Last-Modified, byte size, SHA-256, header columns and data-row count
for each file; the pipeline reconciles its bronze row counts against these numbers.

Information courtesy of IMDb (https://www.imdb.com). Used with permission. Personal and
non-commercial use only; the raw files are never committed to this repository.
"""

from __future__ import annotations

import gzip
import hashlib
import json
import shutil
import urllib.request
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path

BASE_URL = "https://datasets.imdbws.com"
FILES = ("title.basics.tsv.gz", "title.ratings.tsv.gz")
USER_AGENT = "media-data-analyst-agent/2.0 (snapshot downloader)"
MANIFEST = "_manifest.json"


def _request(name: str, method: str = "GET") -> urllib.request.Request:
    return urllib.request.Request(f"{BASE_URL}/{name}", method=method, headers={"User-Agent": USER_AGENT})


def remote_last_modified(timeout: float = 60.0) -> dict[str, datetime]:
    """Last-Modified (UTC) of each source file, from HEAD requests."""
    out = {}
    for name in FILES:
        with urllib.request.urlopen(_request(name, "HEAD"), timeout=timeout) as response:
            out[name] = parsedate_to_datetime(response.headers["Last-Modified"]).astimezone(timezone.utc)
    return out


def snapshot_date_of(modified: dict[str, datetime]) -> str:
    return max(modified.values()).date().isoformat()


def snapshot_dir(landing: Path | str, snapshot_date: str) -> Path:
    return Path(landing) / "imdb" / f"snapshot_date={snapshot_date}"


def read_manifest(landing: Path | str, snapshot_date: str) -> dict | None:
    path = snapshot_dir(landing, snapshot_date) / MANIFEST
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None


def _download(name: str, dest: Path, timeout: float) -> tuple[str, int, str]:
    """Stream one file to dest. Returns (sha256, byte size, Last-Modified header)."""
    digest = hashlib.sha256()
    size = 0
    tmp = dest.with_suffix(dest.suffix + ".part")
    with urllib.request.urlopen(_request(name), timeout=timeout) as response, tmp.open("wb") as handle:
        last_modified = response.headers["Last-Modified"]
        while chunk := response.read(1 << 20):
            handle.write(chunk)
            digest.update(chunk)
            size += len(chunk)
    tmp.replace(dest)
    return digest.hexdigest(), size, last_modified


def _profile_rows(path: Path) -> tuple[list[str], int]:
    """Header columns and the number of data rows (lines after the header)."""
    with gzip.open(path, "rt", encoding="utf-8", newline="\n") as handle:
        header = handle.readline().rstrip("\n").split("\t")
        rows = sum(1 for _ in handle)
    return header, rows


def same_content(a: dict | None, b: dict | None) -> bool:
    """True when two manifests list the same SHA-256 for every source file."""
    if not a or not b:
        return False
    return all(a["files"].get(n, {}).get("sha256") == b["files"].get(n, {}).get("sha256") for n in FILES)


def download_snapshot(landing: Path | str, *, overwrite: bool = False, newer_than: str | None = None,
                      timeout: float = 300.0, log=print) -> dict | None:
    """Download the current snapshot into the landing directory and return its manifest.

    An existing folder whose manifest matches the source's Last-Modified is kept as is. One
    that differs is replaced only with overwrite=True, otherwise FileExistsError is raised.
    With newer_than, nothing is written and None is returned unless the source's snapshot date
    is later than that date, so an already loaded snapshot folder is never replaced.
    """
    modified = remote_last_modified()
    snapshot_date = snapshot_date_of(modified)
    if newer_than and snapshot_date <= newer_than:
        log(f"Source snapshot {snapshot_date} is not newer than {newer_than}; nothing downloaded")
        return None
    target = snapshot_dir(landing, snapshot_date)
    existing = read_manifest(landing, snapshot_date)
    if existing:
        if all(existing["files"][n]["last_modified"] == modified[n].isoformat() for n in FILES):
            log(f"Snapshot {snapshot_date} already downloaded at {target}")
            return existing
        if not overwrite:
            raise FileExistsError(
                f"Snapshot folder {target} exists but the source files changed since it was written."
            )

    target.mkdir(parents=True, exist_ok=True)
    files: dict[str, dict] = {}
    for name in FILES:
        dest = target / name
        log(f"Downloading {name} ...")
        sha256, size, last_modified_header = _download(name, dest, timeout)
        columns, rows = _profile_rows(dest)
        files[name] = {
            "url": f"{BASE_URL}/{name}",
            "last_modified": parsedate_to_datetime(last_modified_header).astimezone(timezone.utc).isoformat(),
            "bytes": size,
            "sha256": sha256,
            "columns": columns,
            "data_rows": rows,
        }
        log(f"  {size:,} bytes, {rows:,} data rows")

    manifest = {
        "dataset": "imdb-non-commercial",
        "snapshot_date": snapshot_date,
        "downloaded_at": datetime.now(timezone.utc).isoformat(),
        "files": files,
    }
    (target / MANIFEST).write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    log(f"Wrote {target / MANIFEST}")
    return manifest


def remove_snapshot(landing: Path | str, snapshot_date: str) -> None:
    shutil.rmtree(snapshot_dir(landing, snapshot_date), ignore_errors=True)
