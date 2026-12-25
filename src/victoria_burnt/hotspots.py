"""Fire end dates from DEA Hotspots (PRD C2), and corrected dates for a wrong recorded start date (PRD C13).

Detections are requested per fire, only for boxes outside the Test AOI, and saved as served.
Only MODIS and VIIRS are used. Times are UTC in the source and become Melbourne dates before
any comparison with the fire start dates.
"""

from __future__ import annotations

import hashlib
import io
import json
import re
import urllib.parse
from collections.abc import Iterable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import geopandas as gpd
import pandas as pd
from shapely.geometry.base import BaseGeometry

from victoria_burnt.areas import OpenTestArea, assert_outside_test_aoi, lonlat_box, request_boxes
from victoria_burnt.config import Config
from victoria_burnt.download import DownloadError, _get

ANCHOR_HOTSPOT = "hotspot_end_date"
ANCHOR_START = "start_date"
FLAG_NONE = "no detections: start date used as the post-fire anchor"
FLAG_LATE = "detections only after a first gap longer than the limit"
FLAG_EARLY = "detections before the recorded start date"

END_DATE_COLUMNS = [
    "fire_id", "start_date", "end_date", "duration_days", "n_detections", "anchor", "flags",
    "n_detection_dates", "n_early_detections", "first_early_date", "n_later_detections_ignored",
]  # fmt: skip


@dataclass(frozen=True)
class EndDate:
    end_date: date
    anchor: str
    n_detections: int  # from the start date to the end date
    n_detection_dates: int
    n_early: int
    first_early: date | None
    n_later: int  # after the gap that stopped the count
    flags: tuple[str, ...]


def local_dates(times: pd.Series, cfg: Config) -> pd.Series:
    """Calendar dates in the local time zone from naive source (UTC) timestamps."""
    stamps = pd.to_datetime(times).dt.tz_localize(cfg.hotspots.source_timezone)
    return stamps.dt.tz_convert(cfg.local_timezone).dt.date


def estimate_end_date(start: date, detections: Iterable[date], cfg: Config) -> EndDate:
    """Apply C2 to the local detection dates (one per detection) of one fire."""
    rule = cfg.hotspot_end_date
    dates = sorted(detections)
    early_from = start - timedelta(days=rule.early_detection_days)
    early = [d for d in dates if early_from <= d < start]
    after = [d for d in dates if d >= start]
    end = start
    for day in after:
        if (day - end).days > rule.max_gap_days:
            break
        end = day
    counted = [d for d in after if d <= end]
    flags = []
    if not counted:
        flags.append(FLAG_NONE)
        if after:
            flags.append(FLAG_LATE)
    if early:
        flags.append(FLAG_EARLY)
    return EndDate(
        end_date=end,
        anchor=ANCHOR_HOTSPOT if counted else ANCHOR_START,
        n_detections=len(counted),
        n_detection_dates=len(set(counted)),
        n_early=len(early),
        first_early=early[0] if early else None,
        n_later=len(after) - len(counted),
        flags=tuple(flags),
    )


def corrected_start(start: date, detections: Iterable[date], cfg: Config) -> date:
    """C13: the first detection reached by counting back from the recorded start, up to the first gap longer than the limit."""
    first = start
    for day in sorted({d for d in detections if d < start}, reverse=True):
        if (first - day).days > cfg.corrected_dates.max_gap_days:
            break
        first = day
    return first


@dataclass(frozen=True)
class CorrectedDates:
    start: date
    end: date
    c2_end: date
    n_detections: int  # from the corrected start to the C2 end date
    n_before: int  # of these, before the recorded start date

    @property
    def share_before_pct(self) -> float:
        return 100 * self.n_before / self.n_detections if self.n_detections else 0.0

    def applies(self, cfg: Config) -> bool:
        """C13 applies above the limit, not at it. Whole numbers, so that rounding cannot decide."""
        return 100 * self.n_before > cfg.corrected_dates.share_before_start_pct * self.n_detections


def correct_dates(start: date, detections: Iterable[date], cfg: Config) -> CorrectedDates:
    """Apply C13 to the local detection dates (one per detection) of one fire."""
    dates = sorted(detections)
    c2_end, first = estimate_end_date(start, dates, cfg).end_date, corrected_start(start, dates, cfg)
    counted = [d for d in dates if first <= d <= c2_end]
    needed = -(-cfg.corrected_dates.end_share_pct * len(counted) // 100)  # rounded up
    end = counted[needed - 1] if counted else c2_end
    return CorrectedDates(first, end, c2_end, len(counted), sum(d < start for d in counted))


def select_detections(raw: pd.DataFrame, polygon: BaseGeometry, aoi: BaseGeometry, cfg: Config) -> gpd.GeoDataFrame:
    """MODIS and VIIRS detections inside the polygon plus the buffer, with a ``local_date`` column.

    Anything inside the locked Test AOI is removed first, before any other use.
    """
    src = cfg.hotspots
    points = gpd.GeoDataFrame(
        raw, geometry=gpd.points_from_xy(raw["longitude"], raw["latitude"]), crs=src.source_crs
    ).to_crs(cfg.area_crs)
    if not isinstance(aoi, OpenTestArea):
        points = points[~points.intersects(aoi)]
    points = points.drop_duplicates("id")
    points = points[points["sensor"].isin(cfg.hotspot_end_date.sensors)]
    points = points[points.intersects(polygon.buffer(cfg.hotspot_end_date.buffer_m))].copy()
    points["local_date"] = local_dates(points["datetime"], cfg)
    return points


# --- download ---------------------------------------------------------------------------------


def _url(cfg: Config, cql: str, **params: str) -> str:
    query = {
        "service": "WFS", "version": "2.0.0", "request": "GetFeature",
        "typeNames": cfg.hotspots.layer, "CQL_FILTER": cql, **params,
    }  # fmt: skip
    return f"{cfg.hotspots.wfs_url}?{urllib.parse.urlencode(query, safe=':')}"


def _cql(boxes: list[tuple], first: date, last: date) -> str:
    # The latitude/longitude columns avoid the axis-order ambiguity of a BBOX filter on EPSG:4326.
    areas = " OR ".join(
        f"(longitude BETWEEN {x0:.6f} AND {x1:.6f} AND latitude BETWEEN {y0:.6f} AND {y1:.6f})"
        for x0, y0, x1, y1 in boxes
    )
    return f"({areas}) AND datetime BETWEEN '{first}T00:00:00Z' AND '{last}T23:59:59Z'"


def _fetch(cfg: Config, boxes: list[tuple], first: date, last: date, path: Path, aoi: BaseGeometry) -> pd.DataFrame:
    """One period of one fire, saved as served. A finished file is not requested again."""
    for bounds in boxes:
        assert_outside_test_aoi(lonlat_box(bounds, cfg, cfg.hotspots.source_crs), aoi, "hotspot request")
    if not path.exists():
        cql = _cql(boxes, first, last)
        if isinstance(aoi, OpenTestArea):  # the other sensors are not used and could exceed the record limit of the server
            cql += f" AND sensor IN ({', '.join(repr(s) for s in cfg.hotspot_end_date.sensors)})"
        body = _get(_url(cfg, cql, outputFormat="csv"), cfg)
        if not body.startswith(b"FID,"):
            raise DownloadError(f"Expected a CSV from the hotspot service, got: {body[:200]!r}")
        hits = re.search(r'numberMatched="(\d+)"', _get(_url(cfg, cql, resultType="hits"), cfg).decode())
        found = len(pd.read_csv(io.BytesIO(body)))
        if not hits or int(hits.group(1)) != found or found >= cfg.hotspots.max_records:
            raise DownloadError(f"{path.name}: {found} records received, server reports {hits and hits.group(1)}")
        path.parent.mkdir(parents=True, exist_ok=True)
        part = path.with_suffix(".part")
        part.write_bytes(body)
        part.rename(path)
        path.with_suffix(".json").write_text(
            json.dumps({"cql": cql, "downloaded_utc": datetime.now(timezone.utc).isoformat(timespec="seconds")}) + "\n"
        )
    return pd.read_csv(path)


def _fetch_period(fire: tuple, first: date, last: date, aoi: BaseGeometry, cfg: Config) -> pd.DataFrame:
    folder = cfg.paths.raw / cfg.hotspots.folder / ("test" if isinstance(aoi, OpenTestArea) else "")
    boxes = request_boxes(fire.geometry.buffer(cfg.hotspot_end_date.buffer_m), aoi, cfg, cfg.hotspots.source_crs)
    return _fetch(cfg, boxes, first, last, folder / f"{fire.fire_id}_{first}_{last}.csv", aoi)


def _fetch_forward(fire: tuple, aoi: BaseGeometry, cfg: Config) -> tuple[list[pd.DataFrame], EndDate]:
    """The detections of one fire, period by period, until the C2 gap rule stops."""
    rule, src = cfg.hotspot_end_date, cfg.hotspots
    first = fire.start_date - timedelta(days=rule.early_detection_days + 1)  # +1: UTC is behind local time
    frames = []
    while True:
        last = first + timedelta(days=src.fetch_step_days - 1)
        frames.append(_fetch_period(fire, first, last, aoi, cfg))
        points = select_detections(pd.concat(frames, ignore_index=True), fire.geometry, aoi, cfg)
        result = estimate_end_date(fire.start_date, points["local_date"], cfg)
        # Local dates up to ``last`` are complete, so the gap after the end date is fully observed here.
        if (last - result.end_date).days > rule.max_gap_days:
            return frames, result
        first = last + timedelta(days=1)


def fire_detections(fire: tuple, aoi: BaseGeometry, cfg: Config) -> tuple[gpd.GeoDataFrame, date]:
    """Every detection C13 needs, and the first day searched: the C2 search, extended backwards until the C13 gap rule stops."""
    frames, _ = _fetch_forward(fire, aoi, cfg)
    first = fire.start_date - timedelta(days=cfg.hotspot_end_date.early_detection_days + 1)
    while True:
        points = select_detections(pd.concat(frames, ignore_index=True), fire.geometry, aoi, cfg)
        # Local dates after ``first`` are complete, so the gap before the corrected start is fully observed here.
        if (corrected_start(fire.start_date, points["local_date"], cfg) - first).days > cfg.corrected_dates.max_gap_days:
            return points, first
        first, last = first - timedelta(days=cfg.hotspots.fetch_step_days), first - timedelta(days=1)
        frames.append(_fetch_period(fire, first, last, aoi, cfg))


def fire_end_date(fire: tuple, aoi: BaseGeometry, cfg: Config) -> dict:
    """The C2 end date of one fire, with what was counted."""
    _, result = _fetch_forward(fire, aoi, cfg)
    return {
        "fire_id": fire.fire_id,
        "start_date": fire.start_date,
        "end_date": result.end_date,
        "duration_days": (result.end_date - fire.start_date).days,
        "n_detections": result.n_detections,
        "anchor": result.anchor,
        "flags": "; ".join(result.flags),
        "n_detection_dates": result.n_detection_dates,
        "n_early_detections": result.n_early,
        "first_early_date": result.first_early,
        "n_later_detections_ignored": result.n_later,
    }


def end_dates(fires: gpd.GeoDataFrame, aoi: BaseGeometry, cfg: Config) -> pd.DataFrame:
    with ThreadPoolExecutor(cfg.hotspots.workers) as pool:
        rows = list(pool.map(lambda fire: fire_end_date(fire, aoi, cfg), fires.itertuples(index=False)))
    return pd.DataFrame(rows, columns=END_DATE_COLUMNS).sort_values("fire_id", ignore_index=True)


CORRECTED_COLUMNS = [
    "fire_id", "start_date", "corrected_start", "c2_end_date", "corrected_end", "n_detections", "n_before_start",
    "share_before_start_pct", "c13_applies", "searched_from",
]  # fmt: skip


def corrected_dates(fires: gpd.GeoDataFrame, aoi: BaseGeometry, cfg: Config) -> pd.DataFrame:
    """C13 for every fire: its share of detections before the recorded start, and both corrected dates."""

    def row(fire: tuple) -> list:
        points, searched_from = fire_detections(fire, aoi, cfg)
        found = correct_dates(fire.start_date, points["local_date"], cfg)
        return [
            fire.fire_id, fire.start_date, found.start, found.c2_end, found.end, found.n_detections, found.n_before,
            found.share_before_pct, found.applies(cfg), searched_from,
        ]  # fmt: skip

    with ThreadPoolExecutor(cfg.hotspots.workers) as pool:
        rows = list(pool.map(row, fires.itertuples(index=False)))
    return pd.DataFrame(rows, columns=CORRECTED_COLUMNS).sort_values("fire_id", ignore_index=True)


def archive_coverage(aoi: BaseGeometry, cfg: Config) -> pd.DataFrame:
    """Detection days per month and sensor in fixed boxes outside the Test AOI: shows gaps in the archive itself.

    Months with few detection days are checked again over a much wider area, to tell a gap from a quiet month.
    """
    src = cfg.hotspots
    boxes = {f"box{n}": tuple(box) for n, box in enumerate(src.coverage_boxes)} | {"wide": tuple(src.coverage_wide_box)}
    for box in boxes.values():
        assert_outside_test_aoi(lonlat_box(box, cfg, src.source_crs), aoi, "hotspot coverage check")
    months = pd.period_range(src.coverage_first, src.coverage_last, freq="M")
    names = cfg.hotspot_end_date.sensors
    sensors = ", ".join(f"'{s}'" for s in names)

    def fetch(month: pd.Period, name: str) -> pd.DataFrame:
        path = cfg.paths.raw / src.folder / "coverage" / f"{name}_{month}.csv"
        if not path.exists():
            cql = f"{_cql([boxes[name]], month.start_time.date(), month.end_time.date())} AND sensor IN ({sensors})"
            body = _get(_url(cfg, cql, outputFormat="csv", propertyName="datetime,satellite,sensor"), cfg)
            path.parent.mkdir(parents=True, exist_ok=True)
            part = path.with_suffix(".part")
            part.write_bytes(body)
            part.rename(path)
        return pd.read_csv(path)

    def days(rows: pd.DataFrame) -> dict[str, int]:
        dates = pd.to_datetime(rows["datetime"]).dt.date
        return {sensor: int(dates[rows["sensor"] == sensor].nunique()) for sensor in names}

    def count(month: pd.Period) -> list[dict]:
        rows = pd.concat([fetch(month, name) for name in boxes if name != "wide"])
        found = days(rows)
        wide = days(fetch(month, "wide")) if min(found.values()) < src.coverage_min_days else {}
        return [
            {
                "month": str(month),
                "sensor": sensor,
                "days_in_month": month.days_in_month,
                "days_with_detections": found[sensor],
                "days_with_detections_wide_area": wide.get(sensor),
                "satellites": "; ".join(sorted(rows.loc[rows["sensor"] == sensor, "satellite"].dropna().unique())),
            }
            for sensor in names
        ]

    with ThreadPoolExecutor(src.workers) as pool:
        table = pd.DataFrame([row for rows in pool.map(count, months) for row in rows])
    return table.astype({"days_with_detections_wide_area": "Int64"})


def provenance(cfg: Config) -> dict:
    """Source, licence and checksum of the per-fire files."""
    src = cfg.hotspots
    files = sorted((cfg.paths.raw / src.folder).glob("*.csv"))
    digest = hashlib.sha256()
    for path in files:
        digest.update(path.read_bytes())
    stamps = [json.loads(p.with_suffix(".json").read_text())["downloaded_utc"] for p in files]
    return {
        "title": src.title, "url": src.wfs_url, "layer": src.layer, "catalogue_url": src.catalogue_url,
        "licence": src.licence, "licence_url": src.licence_url, "registration_needed": False,
        "source_timezone": src.source_timezone, "sensors_used": cfg.hotspot_end_date.sensors,
        "fields": list(pd.read_csv(files[0], nrows=0).columns) if files else [],
        "n_files": len(files), "size_bytes": sum(p.stat().st_size for p in files),
        "sha256": digest.hexdigest(), "sha256_of": "all per-fire CSV files concatenated in name order",
        "downloaded_utc_first": min(stamps, default=None), "downloaded_utc_last": max(stamps, default=None),
    }  # fmt: skip
