"""Download the label sources from the Victorian open data WFS, page by page.

Each page is saved exactly as the server sent it (no parsing, no reprojection).
The server returns at most ``sources.page_size`` records per request, so one
dataset is a folder of ``page_*.csv`` files. Pages follow the server's feature
ID order, which makes the concatenated bytes (and their SHA-256) reproducible as
long as the published data does not change.

When the server cannot be reached, a finished download on disk is used instead,
but only if every page still has its recorded checksum and no record is missing.

Nothing here prints or logs feature attributes: raw pages contain test fires.
"""

from __future__ import annotations

import csv
import gzip
import hashlib
import http.client
import io
import json
import logging
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

from victoria_burnt.config import Config, SourceSpec

PROVENANCE_FILE = "provenance.json"
SCHEMA_FILE = "schema.json"  # column name -> type, as published by the server
_USER_AGENT = "burnt-area-mapping-research"
_SERVER_ERROR = 500  # HTTP status from which the server itself has failed
log = logging.getLogger(__name__)


class DownloadError(RuntimeError):
    """The server response is not what was asked for."""


class ServerUnreachable(DownloadError):
    """No answer, or only server errors, after every attempt."""


def _get(url: str, cfg: Config) -> bytes:
    request = urllib.request.Request(url, headers={"User-Agent": _USER_AGENT, "Accept-Encoding": "gzip"})
    for attempt in range(1, cfg.sources.retries + 1):
        try:
            with urllib.request.urlopen(request, timeout=cfg.sources.timeout_s) as response:
                body = response.read()
                # gzip is transport only: the saved bytes are the uncompressed response body.
                return gzip.decompress(body) if response.headers.get("Content-Encoding") == "gzip" else body
        except (urllib.error.URLError, http.client.HTTPException, TimeoutError, ConnectionError, EOFError) as exc:
            if attempt == cfg.sources.retries:
                refused = isinstance(exc, urllib.error.HTTPError) and exc.code < _SERVER_ERROR
                raise (DownloadError if refused else ServerUnreachable)(f"Gave up after {attempt} attempts: {url}: {exc}") from exc
            time.sleep(2**attempt)
    raise AssertionError("unreachable")


def feature_url(cfg: Config, source: SourceSpec, **params: str | int) -> str:
    query = {
        "service": "WFS",
        "version": "2.0.0",
        "request": "GetFeature",
        "typeNames": source.layer,
        **params,
    }
    return f"{cfg.sources.wfs_url}?{urllib.parse.urlencode(query, safe=':')}"


def record_count(cfg: Config, source: SourceSpec) -> int:
    body = _get(feature_url(cfg, source, resultType="hits"), cfg).decode()
    match = re.search(r'numberMatched="(\d+)"', body)
    if not match:
        raise DownloadError(f"No numberMatched in the hits response for {source.layer}")
    return int(match.group(1))


def _published_columns(cfg: Config, source: SourceSpec) -> dict[str, str]:
    query = {
        "service": "WFS",
        "version": "2.0.0",
        "request": "DescribeFeatureType",
        "typeNames": source.layer,
        "outputFormat": "application/json",
    }
    body = _get(f"{cfg.sources.wfs_url}?{urllib.parse.urlencode(query, safe=':/')}", cfg)
    return {p["name"]: p["localType"] for p in json.loads(body)["featureTypes"][0]["properties"]}


def _count_csv_records(body: bytes) -> int:
    """Number of data rows; quoted fields may hold line breaks, so parse properly."""
    csv.field_size_limit(sys.maxsize)
    reader = csv.reader(io.StringIO(body.decode("utf-8"), newline=""))
    header = next(reader, [])
    if not header or header[0] != "FID":
        raise DownloadError(f"Expected a CSV with a FID column, got: {body[:200]!r}")
    return sum(1 for _ in reader)


def _fetch_page(cfg: Config, source: SourceSpec, folder: Path, index: int, expected: int) -> None:
    path = folder / f"page_{index:04d}.csv"
    if path.exists():  # finished pages are renamed into place, so an existing one is complete
        return
    url = feature_url(
        cfg,
        source,
        outputFormat="csv",
        srsName=cfg.sources.srs,
        startIndex=index * cfg.sources.page_size,
        count=cfg.sources.page_size,
    )
    body = _get(url, cfg)
    found = _count_csv_records(body)
    if found != expected:
        raise DownloadError(f"Page {index} of {source.layer}: expected {expected} records, got {found}")
    part = path.with_suffix(".part")
    part.write_bytes(body)
    part.rename(path)


def saved_source(cfg: Config, source: SourceSpec) -> dict:
    """Provenance of the finished download on disk. Raises unless its files are exactly the ones recorded there."""
    folder = cfg.paths.raw / source.folder
    if not (folder / PROVENANCE_FILE).exists() or not (folder / SCHEMA_FILE).exists():
        raise DownloadError(f"{folder} holds no finished download")
    recorded = json.loads((folder / PROVENANCE_FILE).read_text())
    pages = sorted(folder.glob("page_*.csv"))
    if [page.name for page in pages] != sorted(recorded["page_sha256"]):
        raise DownloadError(f"{folder}: the pages on disk are not the recorded ones")
    combined, n_records = hashlib.sha256(), 0
    for page in pages:
        body = page.read_bytes()
        if hashlib.sha256(body).hexdigest() != recorded["page_sha256"][page.name]:
            raise DownloadError(f"{page} does not match its recorded checksum")
        combined.update(body)
        n_records += _count_csv_records(body)
    if combined.hexdigest() != recorded["sha256"]:
        raise DownloadError(f"{folder} does not match the recorded checksum of the source")
    if n_records != recorded["n_records"]:
        raise DownloadError(f"{folder} holds {n_records} records, expected {recorded['n_records']}")
    return read_provenance(cfg, source)


def download_source(cfg: Config, source: SourceSpec) -> dict:
    """Download every page of ``source`` into data/raw/<folder> and return its provenance.

    Uses the finished download on disk when the server cannot be reached (see ``saved_source``). Nothing is written then.
    """
    try:
        return _download(cfg, source)
    except ServerUnreachable as exc:
        try:
            provenance = saved_source(cfg, source)
        except DownloadError as problem:
            raise DownloadError(f"{exc}. The files on disk cannot be used instead: {problem}") from exc
        log.warning(
            "FALLBACK %s: server not reachable, using %s records on disk, downloaded %s, sha256 %s, all checksums match. Cause: %s",
            source.layer, provenance["n_records"], provenance["downloaded_utc"], provenance["sha256"], exc,
        )  # fmt: skip
        return provenance


def _download(cfg: Config, source: SourceSpec) -> dict:
    folder = cfg.paths.raw / source.folder
    folder.mkdir(parents=True, exist_ok=True)
    columns = _published_columns(cfg, source)
    total = record_count(cfg, source)
    size = cfg.sources.page_size
    n_pages = -(-total // size)
    with ThreadPoolExecutor(cfg.sources.workers) as pool:
        jobs = [
            pool.submit(_fetch_page, cfg, source, folder, i, min(size, total - i * size))
            for i in range(n_pages)
        ]
        for job in jobs:
            job.result()
    if record_count(cfg, source) != total:
        raise DownloadError(f"{source.layer} changed on the server during the download; delete {folder} and rerun")
    # Written last, so that a server that fails halfway leaves the schema of a finished download as it was.
    (folder / SCHEMA_FILE).write_text(json.dumps(columns, indent=2) + "\n")
    pages = sorted(folder.glob("page_*.csv"))
    if len(pages) != n_pages:
        raise DownloadError(f"{folder} holds {len(pages)} pages, expected {n_pages}")

    combined, size_bytes, page_hashes = hashlib.sha256(), 0, {}
    for page in pages:
        body = page.read_bytes()
        combined.update(body)
        size_bytes += len(body)
        page_hashes[page.name] = hashlib.sha256(body).hexdigest()
    provenance = {
        "title": source.title,
        "url": feature_url(cfg, source, outputFormat="csv", srsName=cfg.sources.srs),
        "paging": f"startIndex=0..{(n_pages - 1) * size} step {size}, count={size}",
        "catalogue_url": source.catalogue_url,
        "licence": source.licence,
        "licence_url": source.licence_url,
        "downloaded_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "n_records": total,
        "n_files": n_pages,
        "size_bytes": size_bytes,
        "sha256": combined.hexdigest(),
        "sha256_of": "all page_*.csv files concatenated in name order",
        "path": str(folder.relative_to(cfg.repo_root)),
    }
    saved = folder / PROVENANCE_FILE
    if saved.exists() and json.loads(saved.read_text())["sha256"] == provenance["sha256"]:
        return read_provenance(cfg, source)  # same bytes as before: keep the original download date
    saved.write_text(
        json.dumps({**provenance, "page_sha256": page_hashes}, indent=2) + "\n"
    )
    return provenance


def read_provenance(cfg: Config, source: SourceSpec) -> dict:
    """Provenance written by download_source, without the per-page hashes."""
    data = json.loads((cfg.paths.raw / source.folder / PROVENANCE_FILE).read_text())
    data.pop("page_sha256")
    return data


def read_schema(cfg: Config, source: SourceSpec) -> dict[str, str]:
    """Column names and types as published by the server."""
    return json.loads((cfg.paths.raw / source.folder / SCHEMA_FILE).read_text())
