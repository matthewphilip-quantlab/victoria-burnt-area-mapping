"""Sentinel-2 pre- and post-fire images from DEA (PRD FR-2, C2, C6).

One image is one acquisition date in Melbourne time, with all tiles of that date mosaicked onto the
fire's 20 m EPSG:3577 grid. Whether a date qualifies is computed from the pixels, never from
tile-level cloud metadata. Every requested box is checked against the locked Test AOI.
"""

from __future__ import annotations

import hashlib
import json
import math
import shutil
import time
import urllib.parse
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path
from xml.etree import ElementTree

import geopandas as gpd
import matplotlib
import numpy as np
import odc.stac
import pandas as pd
import pystac
import pystac_client
import rasterio
import rasterio.errors
import rasterio.features
import shapely
from odc.geo.geobox import GeoBox
from shapely.geometry.base import BaseGeometry

from victoria_burnt.areas import assert_outside_test_aoi
from victoria_burnt.config import Config
from victoria_burnt.download import _get

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

PRE, POST = "pre", "post"
ACCEPTED, REJECTED = "accepted", "rejected"
VERDICT_PASS, VERDICT_REJECT, VERDICT_REVIEW = "pass", "reject", "review"

SCENE_COLUMNS = [
    "fire_id", "role", "date", "satellite", "tiles", "clear_pct_polygon", "clear_pct_bbox",
    "decision", "reason", "days_from_anchor", "missing_pct_polygon", "cloud_pct_polygon",
    "shadow_pct_polygon", "snow_pct_polygon",
]  # fmt: skip


class ImageryError(RuntimeError):
    """An image or a scene list is not what the rules require."""


# --- grid and windows -------------------------------------------------------------------------


def fire_geobox(polygon: BaseGeometry, cfg: Config) -> GeoBox:
    """The fire's bounding box snapped outwards to whole pixels, so every image of a fire shares one grid."""
    res = cfg.resolution_m
    x0, y0, x1, y1 = polygon.bounds
    left, bottom = math.floor(x0 / res) * res, math.floor(y0 / res) * res
    right, top = math.ceil(x1 / res) * res, math.ceil(y1 / res) * res
    shape = ((top - bottom) // res, (right - left) // res)
    return GeoBox(shape, rasterio.Affine(res, 0, left, 0, -res, top), cfg.area_crs)


def polygon_mask(polygon: BaseGeometry, geobox: GeoBox) -> np.ndarray:
    """True for pixels whose centre lies inside the polygon. Used for clear percentages only, never saved."""
    return rasterio.features.geometry_mask([polygon], geobox.shape, geobox.transform, invert=True)


def date_window(role: str, start: date, end: date, cfg: Config) -> tuple[date, date]:
    """First and last allowed acquisition date (inclusive). Neither window contains its anchor date (C2, C6)."""
    days = timedelta(days=cfg.imagery_window_days)
    if role == PRE:
        return start - days, start - timedelta(days=1)
    if role == POST:
        return end + timedelta(days=1), end + days
    raise ValueError(f"role must be {PRE!r} or {POST!r}, got {role!r}")


# --- clear percentages (C6) -------------------------------------------------------------------


def clear_mask(fmask: np.ndarray, has_data: np.ndarray, cfg: Config) -> np.ndarray:
    """True where the pixel has data and its mask class is a known class that counts as clear."""
    spec = cfg.imagery
    good = [value for name, value in spec.mask_classes.items() if name not in spec.not_clear_classes]
    return np.isin(fmask, good) & has_data


def pixel_stats(fmask: np.ndarray, has_data: np.ndarray, inside: np.ndarray, cfg: Config) -> dict[str, float]:
    """Unrounded percentages. The denominator is every pixel of the area, missing ones included."""
    if not inside.any():
        raise ImageryError("The polygon covers no pixel")
    clear, classes = clear_mask(fmask, has_data, cfg), cfg.imagery.mask_classes
    missing = ~has_data | (fmask == classes["nodata"])

    def share(values: np.ndarray) -> float:
        return 100 * float(values[inside].mean())

    return {
        "clear_pct_polygon": share(clear),
        "clear_pct_bbox": 100 * float(clear.mean()),
        "missing_pct_polygon": share(missing),
        **{f"{name}_pct_polygon": share(~missing & (fmask == classes[name])) for name in ("cloud", "shadow", "snow")},
    }


def threshold_failures(clear_polygon: float, clear_bbox: float, cfg: Config, min_polygon: int | None = None) -> list[str]:
    """Why a date does not qualify under C6; empty when it does."""
    rule = cfg.qualifying_image
    min_polygon = rule.min_clear_polygon_pct if min_polygon is None else min_polygon
    failures = []
    if clear_polygon < min_polygon:
        failures.append(f"polygon {clear_polygon:.2f}% clear, below {min_polygon}%")
    if clear_bbox < rule.min_clear_bbox_pct:
        failures.append(f"bounding box {clear_bbox:.2f}% clear, below {rule.min_clear_bbox_pct}%")
    return failures


# --- brightness outlines (support for the visual check) ---------------------------------------


def _remove_specks(values: np.ndarray) -> np.ndarray:
    """Binary opening with a 3 x 3 cross: single pixels and thin lines go, solid patches stay."""

    def neighbours(array: np.ndarray) -> list[np.ndarray]:
        p = np.pad(array, 1)
        return [p[1:-1, 1:-1], p[:-2, 1:-1], p[2:, 1:-1], p[1:-1, :-2], p[1:-1, 2:]]

    return np.logical_or.reduce(neighbours(np.logical_and.reduce(neighbours(values))))


def visible_outline(reflectance: np.ndarray, fmask: np.ndarray, blue_above: float, nir_below: float, cfg: Config) -> tuple[np.ndarray, np.ndarray]:
    """Visible cloud and shadow by brightness, for thresholds that were tuned by hand for one image."""
    names = list(cfg.imagery.bands)
    blue, nir = (reflectance[names.index(b)] for b in (cfg.cloud_outlines.cloud_band, cfg.cloud_outlines.shadow_band))
    shadow = (nir > 0) & (nir < nir_below) & (fmask != cfg.imagery.mask_classes["water"])
    return _remove_specks(blue > blue_above), _remove_specks(shadow)


def outline_stats(reflectance: np.ndarray, fmask: np.ndarray, inside: np.ndarray, blue_above: float, nir_below: float, cfg: Config) -> dict[str, float]:
    """Percentages of the polygon and the box hidden by visible cloud and shadow, unrounded.

    ``combined`` is the brightness outline together with every pixel the DEA mask does not call clear.
    """
    mask = ~clear_mask(fmask, (reflectance != cfg.imagery.reflectance_nodata).all(axis=0), cfg)
    cloud, shadow = visible_outline(reflectance, fmask, blue_above, nir_below, cfg)
    areas = {
        "mask": mask, "combined": mask | cloud | shadow, "cloud": cloud, "shadow": shadow & ~cloud,
        "cloud_and_shadow": cloud | shadow, "mask_only": mask & ~cloud & ~shadow,
    }  # fmt: skip
    return {f"{k}_pct_{where}": 100 * float(v.mean()) for k, a in areas.items() for where, v in (("polygon", a[inside]), ("bbox", a))}


# --- scene search -----------------------------------------------------------------------------


def configure_access(cfg: Config) -> None:
    """Anonymous reads from the public DEA bucket."""
    odc.stac.configure_rio(
        cloud_defaults=True,
        aws={"aws_unsigned": True, "region_name": cfg.imagery.aws_region},
        GDAL_HTTP_MAX_RETRY="5",
        GDAL_HTTP_RETRY_DELAY="1",
        # Large tiles on a slow line need more than a minute per read. A read that has stalled is given up after 30 seconds.
        GDAL_HTTP_TIMEOUT="600",
        GDAL_HTTP_LOW_SPEED_TIME="30",
        GDAL_HTTP_LOW_SPEED_LIMIT="1000",
    )


def item_date(item: pystac.Item, cfg: Config) -> date:
    return pd.Timestamp(item.datetime).tz_convert(cfg.local_timezone).date()


_COLUMNS = ("STUVWXYZ", "ABCDEFGH", "JKLMNPQR")  # letters of the 100 km columns, by zone number modulo 3
_ROWS = "ABCDEFGHJKLMNPQRSTUV"
_BANDS = "CDEFGHJKLMNPQRSTUVWX"  # latitude bands of 8 degrees from 80 south
_SQUARE_M, _TILE_M, _TILE_TOP_M = 100_000, 109_800, 40  # a tile starts 40 m above the top left corner of its square


def sentinel_tiles(box: BaseGeometry) -> list[tuple[str, str]]:
    """(zone, square) of every Sentinel-2 tile that could cover a longitude/latitude box in southern Australia.

    The list can hold squares for which no tile exists. Tiles are larger than their square, so neighbours count too.
    """
    found = set()
    first, last = (math.floor((lon + 180) / 6) + 1 for lon in (box.bounds[0], box.bounds[2]))
    for zone in range(first - 1, last + 2):  # a tile can reach across the zone border
        x0, y0, x1, y1 = gpd.GeoSeries([box], crs="EPSG:4326").to_crs(f"EPSG:327{zone:02d}").iloc[0].bounds
        for column in range(max(1, math.floor((x0 - _TILE_M) / _SQUARE_M)), min(8, math.floor(x1 / _SQUARE_M)) + 1):
            for row in range(math.floor(y0 / _SQUARE_M), math.floor((y1 + _TILE_M) / _SQUARE_M) + 1):
                left, top = column * _SQUARE_M, (row + 1) * _SQUARE_M + _TILE_TOP_M
                if left < x1 and left + _TILE_M > x0 and top - _TILE_M < y1 and top > y0:
                    square = _COLUMNS[zone % 3][column - 1] + _ROWS[(row + (5 if zone % 2 == 0 else 0)) % 20]
                    for lat in (box.bounds[1], box.bounds[3]):
                        band = _BANDS[math.floor((lat + 80) / 8)]
                        found.add((f"{zone:02d}", band + square))
    return sorted(found)


def _bucket_keys(prefix: str, cfg: Config) -> list[str]:
    keys, token = [], None
    while True:
        query = {"list-type": "2", "prefix": prefix, **({"continuation-token": token} if token else {})}
        root = ElementTree.fromstring(_get(f"{cfg.imagery.bucket_url}/?{urllib.parse.urlencode(query)}", cfg))
        space = root.tag.removesuffix("ListBucketResult")
        keys += [key.text for key in root.iter(f"{space}Key")]
        token = root.findtext(f"{space}NextContinuationToken")
        if not token:
            return keys


def bucket_items(box: BaseGeometry, first: date, last: date, cfg: Config) -> list[pystac.Item]:
    """The STAC records stored next to the images, for every tile that could cover the box."""
    spec, days = cfg.imagery, pd.date_range(first, last)
    prefixes = [
        f"{spec.bucket_prefix}/{collection}/{zone}/{square}/{month:%Y/%m}/"
        for collection in spec.collections for zone, square in sentinel_tiles(box) for month in days.to_period("M").unique()
    ]  # fmt: skip
    with ThreadPoolExecutor(spec.read_workers) as pool:
        keys = [key for part in pool.map(lambda prefix: _bucket_keys(prefix, cfg), prefixes) for key in part]
        wanted = {f"{day:%Y/%m/%d}" for day in days}
        keys = [key for key in keys if key.endswith(".stac-item.json") and "/".join(key.split("/")[4:7]) in wanted]
        records = list(pool.map(lambda key: json.loads(_get(f"{spec.bucket_url}/{key}", cfg)), keys))
    items = {}
    for key, record in sorted(zip(keys, records, strict=True)):
        folder = f"s3://{spec.bucket_url.split('//')[1].split('.')[0]}/{key.rpartition('/')[0]}/"
        kinds = {**dict.fromkeys(spec.bands, "reflectance"), spec.mask_band: "mask", spec.contiguity_band: "contiguity"}
        for name, asset in record["assets"].items():
            if "://" not in asset["href"]:
                asset["href"] = folder + asset["href"]
            if name in kinds:  # without the type the loader returns unrounded decimals, and missing pixels are not marked
                asset["raster:bands"] = [{**spec.band_types[kinds[name]], "unit": "1"}]
        # ESA processed a few scenes twice: same title, same acquisition time. The search service lists only the newest
        # run, which sorts last by folder name. Two scenes of one tile and date with different times are both kept.
        items[record["properties"]["title"], record["properties"]["datetime"]] = pystac.Item.from_dict(record)
    return list(items.values())


def search_items(geobox: GeoBox, first: date, last: date, aoi: BaseGeometry, cfg: Config) -> list[pystac.Item]:
    """Every tile that covers part of the box and was acquired on a local date from ``first`` to ``last``."""
    assert_outside_test_aoi(shapely.box(*geobox.boundingbox), aoi, "image search")
    box = gpd.GeoSeries([shapely.box(*geobox.boundingbox)], crs=cfg.area_crs).to_crs("EPSG:4326").iloc[0]
    # One day more on each side: the catalogue is in UTC. The local date decides below.
    around = first - timedelta(days=1), last + timedelta(days=1)
    items = _api_items(box, *around, cfg) if cfg.imagery.scene_list == "api" else bucket_items(box, *around, cfg)
    kept = [i for i in items if first <= item_date(i, cfg) <= last and shapely.geometry.shape(i.geometry).intersects(box)]
    return sorted(kept, key=lambda i: (i.datetime, i.id))


def _api_items(box: BaseGeometry, first: date, last: date, cfg: Config) -> list[pystac.Item]:
    for attempt in range(1, cfg.sources.retries + 1):
        try:
            found = pystac_client.Client.open(cfg.imagery.stac_url).search(
                collections=cfg.imagery.collections,
                bbox=box.bounds,
                datetime=f"{first}T00:00:00Z/{last}T23:59:59Z",
                limit=100,
            )
            return list({item.id: item for item in found.items()}.values())
        except Exception:
            if attempt == cfg.sources.retries:
                raise
            time.sleep(2**attempt)
    raise AssertionError("unreachable")


def _load(items: list[pystac.Item], bands: dict[str, str], geobox: GeoBox, aoi: BaseGeometry, cfg: Config):
    """Mosaic the scenes of one date onto the fire grid (first scene with data wins).

    The contiguity flag 0 means "no data in this scene", but the mosaic takes it for a value. Where two scenes of a date
    overlap, the 0 of the first would hide the data of the second, so a pixel has data when any scene of the date has.
    """
    data = _mosaic(items, bands, geobox, aoi, cfg, lambda *_: "one-date")
    if data.sizes["time"] != 1:
        raise ImageryError(f"Expected one mosaic, got {data.sizes['time']}")
    data, flag = data.isel(time=0), cfg.imagery.contiguity_band
    if flag in bands and len(items) > 1:
        scenes = _mosaic(items, {flag: bands[flag]}, geobox, aoi, cfg, lambda item, *_: item.id)[flag]
        data[flag] = data[flag].where(~(scenes == 1).any("time"), 1)
    return data


def _mosaic(items: list[pystac.Item], bands: dict[str, str], geobox: GeoBox, aoi: BaseGeometry, cfg: Config, groupby):
    assert_outside_test_aoi(shapely.box(*geobox.boundingbox), aoi, "image request")
    for attempt in range(1, cfg.sources.retries + 1):
        try:  # fail_on_error (the default) raises on any unreadable file, so a network error never leaves a hole
            data = odc.stac.load(
                items, bands=list(bands), geobox=geobox, resampling=bands, fail_on_error=True,
                groupby=groupby, pool=cfg.imagery.read_workers,
            )  # fmt: skip
            break
        except rasterio.errors.RasterioError:
            if attempt == cfg.sources.retries:
                raise
            time.sleep(2**attempt)
    return data


def _tile(item: pystac.Item) -> str:
    return item.properties["odc:region_code"]


def _signature(fire: tuple, end: date, cfg: Config) -> str:
    """Changes when anything that affects the scene list changes, so old caches are not reused."""
    parts = [fire.geometry.wkb_hex, fire.start_date, end, cfg.imagery_window_days, cfg.resolution_m, cfg.imagery.collections]
    return hashlib.sha256(repr(parts).encode()).hexdigest()


def fire_scenes(fire: tuple, end: date, aoi: BaseGeometry, cfg: Config) -> pd.DataFrame:
    """Pixel statistics of every date in both windows. Cached per fire with the STAC items used."""
    folder = cfg.paths.interim / cfg.imagery.folder / fire.fire_id
    cache, signature = folder / "scenes.json", _signature(fire, end, cfg)
    if cache.exists():
        saved = json.loads(cache.read_text())
        if saved["signature"] == signature:
            return pd.DataFrame(saved["scenes"])
    geobox = fire_geobox(fire.geometry, cfg)
    inside = polygon_mask(fire.geometry, geobox)
    spec, rows, used = cfg.imagery, [], {}
    for role in (PRE, POST):
        by_date = defaultdict(list)
        for item in search_items(geobox, *date_window(role, fire.start_date, end, cfg), aoi, cfg):
            by_date[item_date(item, cfg)].append(item)
        for day, items in sorted(by_date.items()):
            data = _load(items, {spec.mask_band: "nearest", spec.contiguity_band: "nearest"}, geobox, aoi, cfg)
            stats = pixel_stats(data[spec.mask_band].values, data[spec.contiguity_band].values == 1, inside, cfg)
            used[f"{role}_{day}"] = [i.to_dict(transform_hrefs=False) for i in items]
            rows.append(
                {
                    "fire_id": fire.fire_id,
                    "role": role,
                    "date": str(day),
                    "satellite": "; ".join(sorted({i.properties["platform"] for i in items})),
                    "tiles": "; ".join(sorted({_tile(i) for i in items})),
                    "days_from_anchor": abs((day - (fire.start_date if role == PRE else end)).days),
                    "maturity": "; ".join(sorted({i.properties.get("dea:dataset_maturity", "unknown") for i in items})),
                    **stats,
                }
            )
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "items.json").write_text(json.dumps(used))
    cache.write_text(json.dumps({"signature": signature, "scenes": rows}))
    return pd.DataFrame(rows)


# --- selection --------------------------------------------------------------------------------


def decide(scenes: pd.DataFrame, visual_rejects: dict[tuple[str, str, str], str], cfg: Config) -> pd.DataFrame:
    """Accept one date per fire and role: the qualifying date closest to the anchor that was not rejected by eye.

    ``visual_rejects`` maps (fire_id, role, date) to the reason.
    """
    unknown = set(visual_rejects) - set(zip(scenes["fire_id"], scenes["role"], scenes["date"]))
    if unknown:
        raise ImageryError(f"Visual rejections for dates that were never considered: {sorted(unknown)}")
    scenes = scenes.sort_values(["fire_id", "role", "days_from_anchor"]).copy()
    decisions, reasons, taken = [], [], set()
    for row in scenes.itertuples():
        failures = threshold_failures(row.clear_pct_polygon, row.clear_pct_bbox, cfg)
        seen = visual_rejects.get((row.fire_id, row.role, row.date))
        if failures:
            decision, reason = REJECTED, "; ".join(failures)
        elif seen:
            decision, reason = REJECTED, f"visual check: {seen}"
        elif (row.fire_id, row.role) in taken:
            decision, reason = REJECTED, "qualifies, but a qualifying date closer to the anchor is used"
        else:
            taken.add((row.fire_id, row.role))
            decision, reason = ACCEPTED, "closest qualifying date to the anchor"
        decisions.append(decision)
        reasons.append(reason)
    scenes["decision"], scenes["reason"] = decisions, reasons
    return scenes.sort_values(["fire_id", "role", "date"], key=lambda c: c.map({PRE: 0, POST: 1}) if c.name == "role" else c)


def selected_pairs(scenes: pd.DataFrame) -> pd.DataFrame:
    """fire_id -> pre and post date, for fires that have both."""
    chosen = scenes[scenes["decision"] == ACCEPTED].pivot(index="fire_id", columns="role", values="date")
    return chosen.reindex(columns=[PRE, POST]).dropna()


def missing_reason(scenes: pd.DataFrame, fire_id: str, cfg: Config) -> str:
    """Why a fire has no pair."""
    parts = []
    for role in (PRE, POST):
        rows = scenes[(scenes["fire_id"] == fire_id) & (scenes["role"] == role)]
        if (rows["decision"] == ACCEPTED).any():
            continue
        if rows.empty:
            parts.append(f"no {role}-fire image date in the {cfg.imagery_window_days}-day window")
            continue
        best = rows.loc[rows["clear_pct_polygon"].idxmax()]
        text = f"no qualifying {role}-fire image: {len(rows)} dates, clearest {best['date']} with {best['clear_pct_polygon']:.1f}% of the polygon and {best['clear_pct_bbox']:.1f}% of the box clear"
        seen = rows[rows["reason"].str.startswith("visual check")]
        details = " / ".join(f"{r.date} {r.reason.removeprefix('visual check: ')}" for r in seen.itertuples())
        parts.append(f"{text} by the mask; {len(seen)} rejected by eye: {details}" if len(seen) else text)
    return " | ".join(parts)


def area_lost(fires: pd.DataFrame, dropped_ids: set[str], cfg: Config) -> pd.DataFrame:
    """Fires and hectares (EPSG:3577) lost by season, by size class and in total."""
    edges = cfg.report_size_classes_ha
    names = [f"{low:,} to {high:,} ha" for low, high in zip(edges, edges[1:])] + [f"{edges[-1]:,} ha or more"]
    table = pd.DataFrame(
        {
            "season": fires["season"].to_numpy(),
            "size": pd.cut(fires["area_ha"], [*edges, np.inf], right=False, labels=names).astype(str).to_numpy(),
            "area": fires["area_ha"].to_numpy(),
            "lost": fires["fire_id"].isin(dropped_ids).to_numpy(),
        }
    )
    groups = [("season", s, table[table["season"] == s]) for s in sorted(table["season"].unique())]
    groups += [("size", n, table[table["size"] == n]) for n in names]
    groups.append(("total", "all candidates", table))
    return pd.DataFrame(
        [
            {
                "group": group, "value": value, "candidates": len(rows), "dropped": int(rows["lost"].sum()),
                "candidate_area_ha": round(rows["area"].sum(), 1), "dropped_area_ha": round(rows.loc[rows["lost"], "area"].sum(), 1),
                "area_lost_pct": round(100 * rows.loc[rows["lost"], "area"].sum() / rows["area"].sum(), 1),
            }
            for group, value, rows in groups
            if len(rows)
        ]
    )  # fmt: skip


def sensitivity(scenes: pd.DataFrame, visual_rejects: dict, cfg: Config) -> list[dict]:
    """Fires with a pre and a post date at other polygon thresholds. The box threshold stays as in C6."""
    out = []
    for minimum in cfg.qualifying_image.sensitivity_polygon_pct:
        ok = [not threshold_failures(r.clear_pct_polygon, r.clear_pct_bbox, cfg, minimum) for r in scenes.itertuples()]
        row = {"min_clear_polygon_pct": minimum}
        for name, skip in (("n_fires_by_mask", set()), ("n_fires_after_visual_rejections", set(visual_rejects))):
            keep = [o and (r.fire_id, r.role, r.date) not in skip for o, r in zip(ok, scenes.itertuples())]
            row[name] = int((scenes[keep].groupby("fire_id")["role"].nunique() == 2).sum())
        out.append(row)
    return out


# --- download ---------------------------------------------------------------------------------


@dataclass(frozen=True)
class ImagePaths:
    reflectance: Path
    mask: Path


def image_days(day: str) -> tuple[date, date]:
    """First and last acquisition date of an image: one date, or ``composite_<first>_<last>`` for tier 2 (C12)."""
    first, last = day.removeprefix("composite_").split("_") if day.startswith("composite_") else (day, day)
    return date.fromisoformat(first), date.fromisoformat(last)


def image_paths(fire_id: str, role: str, day: str, cfg: Config) -> ImagePaths:
    folder = cfg.paths.interim / cfg.imagery.folder / fire_id
    return ImagePaths(folder / f"{role}_{day}_nbart.tif", folder / f"{role}_{day}_fmask.tif")


def _write(path: Path, bands: list[np.ndarray], names: list[str], nodata: int, geobox: GeoBox, tags: dict) -> None:
    part = path.with_suffix(".part")
    with rasterio.open(
        part, "w", driver="GTiff", height=geobox.shape[0], width=geobox.shape[1], count=len(bands),
        dtype=bands[0].dtype, crs=str(geobox.crs), transform=geobox.transform, nodata=nodata,
        compress="deflate", predictor=2, tiled=True,
    ) as out:  # fmt: skip
        for index, (band, name) in enumerate(zip(bands, names), start=1):
            out.write(band, index)
            out.set_band_description(index, name)
        out.update_tags(**tags)
    part.rename(path)


def saved_items(fire: tuple, role: str, day: str, cfg: Config) -> list[dict]:
    """The scene records of one date, as saved by ``fire_scenes``."""
    return json.loads((cfg.paths.interim / cfg.imagery.folder / fire.fire_id / "items.json").read_text())[f"{role}_{day}"]


def _load_band(name: str, resampling: str, items: list[pystac.Item], geobox: GeoBox, folder: Path, aoi: BaseGeometry, cfg: Config) -> np.ndarray:
    """One band of a mosaic. It is kept on disk until the image is complete, so an interrupted download goes on from there."""
    key = hashlib.sha256(json.dumps([name, resampling, [i.id for i in items], list(geobox.transform), list(geobox.shape)]).encode()).hexdigest()
    path = folder / f"{key[:16]}.npy"
    if not path.exists():
        values = _load(items, {name: resampling}, geobox, aoi, cfg)[name].values
        folder.mkdir(exist_ok=True)
        part = path.with_suffix(".part")
        with part.open("wb") as file:
            np.save(file, values)
        part.rename(path)
    return np.load(path)


def download_image(fire: tuple, role: str, day: str, aoi: BaseGeometry, cfg: Config) -> ImagePaths:
    """Save one mosaic. Files are renamed into place when complete, so finished images are skipped."""
    paths, spec = image_paths(fire.fire_id, role, day, cfg), cfg.imagery
    geobox = fire_geobox(fire.geometry, cfg)
    if paths.reflectance.exists() and paths.mask.exists():
        with rasterio.open(paths.mask) as src:
            if (src.transform, src.shape) == (geobox.transform, tuple(geobox.shape)):
                return paths  # otherwise the polygon has changed since, and the image is fetched for the new grid
    items = [pystac.Item.from_dict(i) for i in saved_items(fire, role, day, cfg)]
    partial = paths.mask.parent / f"partial_{role}_{day}"
    data = {b: _load_band(b, r, items, geobox, partial, aoi, cfg) for b, r in {**spec.bands, spec.mask_band: "nearest"}.items()}
    found = {str(data[b].dtype) for b in spec.bands}, str(data[spec.mask_band].dtype)
    if found != ({spec.band_types["reflectance"]["data_type"]}, spec.band_types["mask"]["data_type"]):
        raise ImageryError(f"{fire.fire_id}: unexpected data types {found}")
    tags = {"fire_id": fire.fire_id, "role": role, "date": day, "stac_items": " ".join(i.id for i in items), "licence": spec.licence}
    _write(paths.reflectance, [data[b] for b in spec.bands], list(spec.bands), spec.reflectance_nodata, geobox, tags)
    _write(paths.mask, [data[spec.mask_band]], [spec.mask_band], spec.mask_classes["nodata"], geobox, tags)
    shutil.rmtree(partial)
    return paths


def read_image(paths: ImagePaths) -> tuple[np.ndarray, np.ndarray, dict]:
    """Reflectance (band, y, x), mask (y, x) and the grid of a saved image; both files must share it."""
    with rasterio.open(paths.reflectance) as src:
        reflectance = src.read()
        grid = {"crs": src.crs.to_string(), "transform": src.transform, "shape": src.shape, "bands": list(src.descriptions)}
    with rasterio.open(paths.mask) as src:
        mask = src.read(1)
        if (src.crs.to_string(), src.transform, src.shape) != (grid["crs"], grid["transform"], grid["shape"]):
            raise ImageryError(f"{paths.mask.name}: the mask grid differs from the reflectance grid")
    return reflectance, mask, grid


def check_pair(fire: tuple, end: date, days: dict[str, str], cfg: Config) -> dict:
    """Check C2, C6 and the grid on the saved files. Raises on any violation; returns the measured values."""
    geobox, spec = fire_geobox(fire.geometry, cfg), cfg.imagery
    inside, out = polygon_mask(fire.geometry, geobox), {}
    for role in (PRE, POST):
        day, (first_used, last_used) = days[role], image_days(days[role])
        first, last = date_window(role, fire.start_date, end, cfg)
        if not first <= first_used <= last_used <= last:
            raise ImageryError(f"{fire.fire_id}: {role} date {day} is outside {first} to {last}")
        reflectance, mask, grid = read_image(image_paths(fire.fire_id, role, days[role], cfg))
        expected = {"crs": cfg.area_crs, "transform": geobox.transform, "shape": tuple(geobox.shape), "bands": list(spec.bands)}
        if grid != expected:
            raise ImageryError(f"{fire.fire_id}: {role} grid {grid} is not the fire grid {expected}")
        # A pixel counts as clear only if all ten saved bands hold data.
        has_data = (reflectance != spec.reflectance_nodata).all(axis=0)
        stats = pixel_stats(mask, has_data, inside, cfg)
        failures = threshold_failures(stats["clear_pct_polygon"], stats["clear_pct_bbox"], cfg)
        if failures:
            raise ImageryError(f"{fire.fire_id}: saved {role} image {day} fails C6: {'; '.join(failures)}")
        out[role] = stats
    return out


# --- figures ----------------------------------------------------------------------------------


def _composite(reflectance: np.ndarray, bands: list[str], maximum: int, step: int, cfg: Config) -> np.ndarray:
    names = list(cfg.imagery.bands)
    layers = np.stack([reflectance[names.index(b)][::step, ::step] for b in bands], axis=-1)
    image = np.clip(layers / maximum, 0, 1)
    image[(layers == cfg.imagery.reflectance_nodata).any(axis=-1)] = 1  # missing pixels are white
    return image


def plot_images(fire: tuple, images: list[tuple[str, str]], path: Path, cfg: Config, max_pixels: int = 700) -> None:
    """One row per (role, date): true colour and SWIR false colour, with the label outline."""
    outline = gpd.GeoSeries([fire.geometry], crs=cfg.area_crs).boundary
    geobox, spec = fire_geobox(fire.geometry, cfg), cfg.imagery
    height, width = geobox.shape
    step = max(1, math.ceil(max(height, width) / max_pixels))
    left, bottom, right, top = geobox.boundingbox
    aspect = min(max(height / width, 0.45), 1.6)
    figure, axes = plt.subplots(len(images), 2, figsize=(10, 5 * aspect * len(images) + 0.8), squeeze=False, layout="constrained")
    for row, (role, day) in zip(axes, images):
        reflectance, _, _ = read_image(image_paths(fire.fire_id, role, day, cfg))
        for axis, label, bands, maximum in (
            (row[0], "true colour", spec.figure_true_colour, spec.figure_true_colour_max),
            (row[1], "SWIR false colour", spec.figure_false_colour, spec.figure_false_colour_max),
        ):
            axis.imshow(_composite(reflectance, bands, maximum, step, cfg), extent=(left, right, bottom, top))
            outline.plot(ax=axis, color="cyan", linewidth=0.7)
            axis.set(xticks=[], yticks=[], xlabel="", ylabel="", xlim=(left, right), ylim=(bottom, top))
            axis.set_title(f"{role} {day}, {label}", fontsize=10)
    figure.suptitle(f"{fire.fire_id}  {fire.name}  start {fire.start_date}  {fire.area_ha:,.0f} ha", fontsize=10)
    path.parent.mkdir(parents=True, exist_ok=True)
    figure.savefig(path, dpi=100, pil_kwargs={"quality": 85})
    plt.close(figure)
