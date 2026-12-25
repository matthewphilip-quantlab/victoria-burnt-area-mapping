"""The label download without a network: the fallback to files on disk while the server cannot be reached."""

from __future__ import annotations

import io
import json
import logging
import urllib.error
from dataclasses import replace

import pytest

from victoria_burnt import download
from victoria_burnt.config import load_config
from victoria_burnt.download import PROVENANCE_FILE, SCHEMA_FILE, DownloadError, download_source

PAGES = [b"FID,NAME\r\na.1,x\r\na.2,\"y\nz\"\r\n", b"FID,NAME\r\na.3,w\r\n"]


@pytest.fixture
def source(tmp_path, monkeypatch):
    """Config and source of a finished download of three records in two pages, from a server that is then down."""
    cfg = load_config()
    cfg = replace(cfg, repo_root=tmp_path, paths=replace(cfg.paths, raw=tmp_path / "raw"), sources=replace(cfg.sources, page_size=2, retries=1))

    def answer(url, _cfg):
        if "DescribeFeatureType" in url:
            return json.dumps({"featureTypes": [{"properties": [{"name": "NAME", "localType": "string"}]}]}).encode()
        return b'numberMatched="3"' if "resultType=hits" in url else PAGES["startIndex=2" in url]

    with monkeypatch.context() as online:
        online.setattr(download, "_get", answer)
        download_source(cfg, cfg.sources.plm25)
    fail(monkeypatch, 504)
    return cfg, cfg.sources.plm25, cfg.paths.raw / cfg.sources.plm25.folder


def fail(monkeypatch, status: int | None) -> None:
    def refuse(request, timeout):
        raise urllib.error.HTTPError(request.full_url, status, "failed", {}, io.BytesIO()) if status else urllib.error.URLError("no route")

    monkeypatch.setattr(download.urllib.request, "urlopen", refuse)


def contents(folder) -> dict:
    return {p.name: p.read_bytes() for p in folder.iterdir()}


@pytest.mark.parametrize("status", [504, None])
def test_an_unreachable_server_falls_back_to_the_files_on_disk(source, monkeypatch, caplog, status):
    cfg, spec, folder = source
    fail(monkeypatch, status)
    before = contents(folder)
    with caplog.at_level(logging.WARNING):
        found = download_source(cfg, spec)
    assert found["n_records"] == 3 and found["sha256"] == json.loads(before[PROVENANCE_FILE])["sha256"]
    assert contents(folder) == before  # nothing is written, so the recorded sha256 and download date stay
    assert "FALLBACK" in caplog.text and found["sha256"] in caplog.text


def test_a_server_that_answers_with_a_refusal_is_not_replaced_by_the_files_on_disk(source, monkeypatch):
    cfg, spec, _ = source
    fail(monkeypatch, 404)
    with pytest.raises(DownloadError, match="404"):
        download_source(cfg, spec)


def change_a_byte(folder):
    (folder / "page_0000.csv").write_bytes(PAGES[0].replace(b"x", b"q"))


def drop_a_page(folder):
    (folder / "page_0001.csv").unlink()


def add_a_page(folder):
    (folder / "page_0002.csv").write_bytes(PAGES[1])


def claim_more_records(folder):
    record = json.loads((folder / PROVENANCE_FILE).read_text())
    (folder / PROVENANCE_FILE).write_text(json.dumps(record | {"n_records": 4}))


def change_the_total_checksum(folder):
    record = json.loads((folder / PROVENANCE_FILE).read_text())
    (folder / PROVENANCE_FILE).write_text(json.dumps(record | {"sha256": "0" * 64}))


def drop_the_record(folder):
    (folder / PROVENANCE_FILE).unlink()


def drop_the_schema(folder):
    (folder / SCHEMA_FILE).unlink()


@pytest.mark.parametrize("damage", [change_a_byte, drop_a_page, add_a_page, claim_more_records, change_the_total_checksum, drop_the_record, drop_the_schema])
def test_files_that_differ_from_their_record_stop_the_fallback(source, damage):
    cfg, spec, folder = source
    damage(folder)
    with pytest.raises(DownloadError, match="cannot be used instead"):
        download_source(cfg, spec)
