"""Synthetic IMDb snapshots for pipeline tests. Not real IMDb data.

Rows follow the IMDb TSV layout (tab separated, ``\\N`` for null). Snapshot v2 differs
from v1 in known ways so the MERGE outcome can be asserted exactly:

* tt9000004 rating changes, tt9000002 title type changes          -> updated
* tt9000003 disappears from both files                             -> soft-deleted
* tt9000010 appears in both files                                  -> inserted
* tt9000005 was missing from v1 ratings and appears in v2          -> inserted (ratings)
"""

from __future__ import annotations

import gzip
import hashlib
import json
from pathlib import Path

from imdb_lakehouse.contract import BASICS_COLUMNS, BASICS_FILE, RATINGS_COLUMNS, RATINGS_FILE

N = "\\N"

BASICS_V1 = [
    ["tt9000001", "movie", "Synthetic Film One", "Synthetic Film One", "0", "1994", N, "142", "Drama"],
    ["tt9000002", "movie", 'The "Quoted" Picture', "Original Quoted", "0", "2008", N, "152", "Action,Crime,Drama"],
    ["tt9000003", "tvSeries", "Synthetic Series", "Synthetic Series", "0", "2011", "2019", "57", "Adventure,Drama"],
    ["tt9000004", "movie", "Synthetic Comedy", "Synthetic Comedy", "0", "2015", N, "95", "Comedy"],
    ["tt9000005", "short", "Synthetic Short", "Synthetic Short", "0", "1925", N, "11", N],
    ["tt9000006", "movie", "Adult Synthetic", "Adult Synthetic", "1", "2001", N, "80", "Adult"],
    ["tt9000007", "movie", "Undated Synthetic", "Undated Synthetic", "0", N, N, N, "Documentary"],
    ["tt9000008", "tvMiniSeries", "Synthetic Mini", "Synthetic Mini", "0", "2019", "2019", "60", "Crime,Drama,Mystery"],
    ["bad-id", "movie", "Broken Key", "Broken Key", "0", "2000", N, "90", "Drama"],
]
RATINGS_V1 = [
    ["tt9000001", "9.3", "3000000"],
    ["tt9000002", "9.0", "2900000"],
    ["tt9000003", "9.2", "2300000"],
    ["tt9000004", "6.4", "52000"],
    ["tt9000006", "5.0", "1200"],
    ["tt9000007", "7.7", "800"],
    ["tt9000008", "8.1", "150000"],
    ["tt9000099", "7.0", "40"],  # rating without a matching title
    ["tt9000098", "11.5", "10"],  # out of range -> quarantine
]

BASICS_V2 = [row for row in BASICS_V1 if row[0] != "tt9000003"]
BASICS_V2 = [
    ["tt9000002", "tvMovie", *row[2:]] if row[0] == "tt9000002" else row for row in BASICS_V2
] + [["tt9000010", "movie", "Synthetic Newcomer", "Synthetic Newcomer", "0", "2026", N, "101", "Sci-Fi,Thriller"]]
RATINGS_V2 = [row for row in RATINGS_V1 if row[0] != "tt9000003"]
RATINGS_V2 = [["tt9000004", "6.6", "53500"] if row[0] == "tt9000004" else row for row in RATINGS_V2] + [
    ["tt9000005", "6.8", "2100"],
    ["tt9000010", "7.9", "1800"],
]

EXPECTED = {
    "v1": {
        "titles": {"staged": 8, "quarantined": 1, "inserted": 8, "updated": 0, "soft_deleted": 0},
        "title_ratings": {"staged": 8, "quarantined": 1, "inserted": 8, "updated": 0, "soft_deleted": 0},
        # gold excludes the adult title (tt9000006), the undated one (tt9000007) and unmatched ratings
        "gold_titles": 5,
    },
    "v2": {
        "titles": {"staged": 8, "inserted": 1, "updated": 1, "soft_deleted": 1},
        "title_ratings": {"staged": 9, "inserted": 2, "updated": 1, "soft_deleted": 1},
        "gold_titles": 6,
    },
}


def _write_tsv_gz(path: Path, header: list[str], rows: list[list[str]]) -> tuple[str, int]:
    text = "\t".join(header) + "\n" + "".join("\t".join(r) + "\n" for r in rows)
    data = gzip.compress(text.encode("utf-8"), mtime=0)
    path.write_bytes(data)
    return hashlib.sha256(data).hexdigest(), len(data)


def write_snapshot(landing: Path, snapshot_date: str, version: str) -> Path:
    basics, ratings = (BASICS_V1, RATINGS_V1) if version == "v1" else (BASICS_V2, RATINGS_V2)
    folder = landing / "imdb" / f"snapshot_date={snapshot_date}"
    folder.mkdir(parents=True, exist_ok=True)
    files = {}
    for name, header, rows in ((BASICS_FILE, BASICS_COLUMNS, basics), (RATINGS_FILE, RATINGS_COLUMNS, ratings)):
        sha, size = _write_tsv_gz(folder / name, header, rows)
        files[name] = {"bytes": size, "sha256": sha, "columns": header, "data_rows": len(rows), "last_modified": f"{snapshot_date}T00:00:00+00:00"}
    manifest = {"dataset": "synthetic-test", "snapshot_date": snapshot_date, "files": files}
    (folder / "_manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    return folder
