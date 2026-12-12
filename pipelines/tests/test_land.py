"""The land task's decisions and the shared downloader, without Spark or network."""

from __future__ import annotations

import gzip
from datetime import datetime, timezone

import pytest
from imdb_lakehouse import download
from imdb_lakehouse.land import decide


def test_requested_date_is_loaded_as_is():
    assert decide("2026-12-11", "2026-12-12", "2026-12-12") == ("load", "requested")


def test_first_load_downloads():
    assert decide(None, "2026-12-11", None) == ("download", "new_snapshot")


@pytest.mark.parametrize("remote", ["2026-12-10", "2026-12-11"])
def test_source_not_newer_than_last_load_is_skipped(remote):
    assert decide(None, remote, "2026-12-11") == ("skip", "source_not_updated")


def test_newer_source_downloads():
    assert decide(None, "2026-12-12", "2026-12-11") == ("download", "new_snapshot")


def _manifest(basics: str, ratings: str) -> dict:
    return {"files": {"title.basics.tsv.gz": {"sha256": basics}, "title.ratings.tsv.gz": {"sha256": ratings}}}


def test_same_content_compares_every_file():
    assert download.same_content(_manifest("a", "b"), _manifest("a", "b"))
    assert not download.same_content(_manifest("a", "b"), _manifest("a", "c"))
    assert not download.same_content(_manifest("a", "b"), None)


@pytest.fixture
def fake_source(monkeypatch):
    """Two tiny gzip files served with the given Last-Modified times."""
    modified = {name: datetime(2026, 12, 12, 0, 30, tzinfo=timezone.utc) for name in download.FILES}
    downloads = []

    def fake_download(name, dest, timeout):
        downloads.append(name)
        with gzip.open(dest, "wt", encoding="utf-8", newline="\n") as handle:
            handle.write("tconst\tvalue\ntt1\t1\ntt2\t2\n")
        return "sha-" + name, dest.stat().st_size, "Sat, 12 Dec 2026 00:30:00 GMT"

    monkeypatch.setattr(download, "remote_last_modified", lambda timeout=60.0: modified)
    monkeypatch.setattr(download, "_download", fake_download)
    return downloads


def test_download_writes_manifest_and_reuses_it(tmp_path, fake_source):
    manifest = download.download_snapshot(tmp_path, log=lambda _: None)
    assert manifest["snapshot_date"] == "2026-12-12"
    assert manifest["files"]["title.ratings.tsv.gz"]["data_rows"] == 2
    assert download.read_manifest(tmp_path, "2026-12-12") == manifest
    assert download.download_snapshot(tmp_path, log=lambda _: None) == manifest
    assert len(fake_source) == 2, "an unchanged snapshot is not downloaded twice"


def test_download_never_writes_an_already_loaded_date(tmp_path, fake_source):
    assert download.download_snapshot(tmp_path, newer_than="2026-12-12", log=lambda _: None) is None
    assert fake_source == [] and not download.snapshot_dir(tmp_path, "2026-12-12").exists()
