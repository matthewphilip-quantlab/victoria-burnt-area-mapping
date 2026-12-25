"""The two extra sources of Phase 8: public land (PLM25) and the DEA BurnCube benchmark.

Every function that requests data takes the Test AOI and refuses an area that touches it, so before Phase 8 this
module can only be used on training fires. All coordinates and areas are in EPSG:3577.
"""

from __future__ import annotations

import csv
import hashlib
import io
import math
import re
import sys

import geopandas as gpd
import numpy as np
import rasterio
import rasterio.warp
import shapely
from odc.geo.geobox import GeoBox
from rasterio.windows import from_bounds
from shapely.geometry.base import BaseGeometry

from victoria_burnt.areas import assert_outside_test_aoi
from victoria_burnt.config import Config, TestSetLockedError
from victoria_burnt.download import DownloadError, _get, feature_url

NO_DATA, UNBURNT, BURNT = 255, 0, 1


# --- public land (PLM25) ----------------------------------------------------------------------


def _lat_lon_wkt(geometry: BaseGeometry, cfg: Config) -> str:
    """The bounding box of an EPSG:3577 geometry in the server's CRS. Its filters expect latitude first."""
    x0, y0, x1, y1 = gpd.GeoSeries([geometry], crs=cfg.area_crs).to_crs(cfg.sources.srs).iloc[0].bounds
    return shapely.box(y0, x0, y1, x1).wkt


def _matches(cql: str, cfg: Config) -> int:
    body = _get(feature_url(cfg, cfg.sources.plm25, resultType="hits", CQL_FILTER=cql), cfg).decode()
    match = re.search(r'numberMatched="(\d+)"', body)
    if not match:
        raise DownloadError(f"No numberMatched in the PLM25 answer: {body[:200]}")
    return int(match.group(1))


def read_public_land(area: BaseGeometry, aoi: BaseGeometry, cfg: Config) -> tuple[gpd.GeoDataFrame, dict]:
    """PLM25 polygons whose shape crosses the box around ``area``, and a record of the request.

    A polygon can be much larger than the box. The server therefore first counts the polygons that would also reach
    the Test AOI box. If there are any, nothing is downloaded.
    """
    box = shapely.box(*area.bounds)
    assert_outside_test_aoi(box, aoi, "PLM25 request")
    source, geometry = cfg.sources.plm25, cfg.labels.columns.geometry
    wanted = f"INTERSECTS({geometry}, {_lat_lon_wkt(box, cfg)})"
    if _matches(f"{wanted} AND INTERSECTS({geometry}, {_lat_lon_wkt(aoi, cfg)})", cfg):
        raise DownloadError("PLM25 request: some polygons also reach the Test AOI")
    expected = _matches(wanted, cfg)
    if not 0 < expected <= cfg.sources.page_size:
        raise DownloadError(f"PLM25 request: {expected} polygons, expected 1 to {cfg.sources.page_size}")
    body = _get(feature_url(cfg, source, outputFormat="csv", srsName=cfg.sources.srs, count=cfg.sources.page_size, CQL_FILTER=wanted), cfg)
    csv.field_size_limit(sys.maxsize)
    rows = list(csv.DictReader(io.StringIO(body.decode("utf-8"), newline="")))
    if len(rows) != expected:
        raise DownloadError(f"PLM25 request: expected {expected} polygons, got {len(rows)}")
    shapes = shapely.make_valid(shapely.from_wkt([row.pop(geometry) for row in rows]))
    land = gpd.GeoDataFrame(rows, geometry=shapes, crs=cfg.sources.srs).to_crs(cfg.area_crs)
    if land.intersects(aoi).any():
        raise TestSetLockedError("PLM25 request: the answer reaches the Test AOI")
    # The server filters with a latitude/longitude box, which is a little larger than the box in EPSG:3577.
    land = land[land.intersects(box)].reset_index(drop=True)
    if land.empty:
        raise DownloadError("PLM25 request: no polygon lies in the requested area")
    return land, {"n_polygons_received": expected, "n_polygons_in_box": len(land), "sha256": hashlib.sha256(body).hexdigest()}


def public_share_pct(area: BaseGeometry, land: gpd.GeoDataFrame, cfg: Config) -> float:
    """Share of ``area`` (EPSG:3577) on public land. Overlapping polygons count once."""
    if land.crs != cfg.area_crs:
        raise ValueError(f"Areas are computed in {cfg.area_crs}, got {land.crs}")
    return 100 * shapely.intersection(area, land.union_all()).area / area.area


# --- BurnCube ---------------------------------------------------------------------------------


def burncube_tiles(bounds: tuple[float, float, float, float], cfg: Config) -> list[str]:
    """Names of the BurnCube tiles that hold part of the box, for example x41y13."""
    size, (ox, oy) = cfg.burncube.tile_size_m, cfg.burncube.tile_origin_m
    x0, y0, x1, y1 = bounds
    columns = range(math.floor((x0 - ox) / size), math.ceil((x1 - ox) / size))
    rows = range(math.floor((y0 - oy) / size), math.ceil((y1 - oy) / size))
    return [f"x{x:02d}y{y:02d}" for x in columns for y in rows]


def burncube_url(tile: str, layer: str, cfg: Config) -> str:
    spec = cfg.burncube
    folder = f"{spec.base_url}/{spec.product}/{spec.version}/{tile[:3]}/{tile[3:]}/{spec.period}"
    return f"{folder}/{spec.product}_{tile}_{spec.period}_final_{layer}.tif"


def burncube_geobox(bounds: tuple[float, float, float, float], cfg: Config) -> GeoBox:
    """The box snapped outwards to whole BurnCube pixels."""
    res = cfg.burncube.resolution_m
    left, bottom = math.floor(bounds[0] / res) * res, math.floor(bounds[1] / res) * res
    right, top = math.ceil(bounds[2] / res) * res, math.ceil(bounds[3] / res) * res
    return GeoBox(((top - bottom) // res, (right - left) // res), rasterio.Affine(res, 0, left, 0, -res, top), cfg.area_crs)


def read_burncube(bounds: tuple[float, float, float, float], layer: str, aoi: BaseGeometry, cfg: Config) -> tuple[np.ndarray, GeoBox]:
    """One layer on its own 30 m grid, for this box only. A missing tile raises. Call configure_access() first."""
    if layer not in cfg.burncube.layers:
        raise ValueError(f"Unknown BurnCube layer {layer!r}")
    geobox = burncube_geobox(bounds, cfg)
    x0, y0, x1, y1 = geobox.boundingbox
    assert_outside_test_aoi(shapely.box(x0, y0, x1, y1), aoi, "BurnCube request")
    out, filled = None, np.zeros(geobox.shape, bool)
    for tile in burncube_tiles((x0, y0, x1, y1), cfg):
        with rasterio.open(burncube_url(tile, layer, cfg)) as src:
            if src.crs.to_epsg() != geobox.crs.epsg or src.res != (cfg.burncube.resolution_m,) * 2:
                raise ValueError(f"BurnCube tile {tile} is not on the expected grid")
            left, bottom, right, top = max(x0, src.bounds.left), max(y0, src.bounds.bottom), min(x1, src.bounds.right), min(y1, src.bounds.top)
            values = src.read(1, window=from_bounds(left, bottom, right, top, src.transform))
        if out is None:
            out = np.zeros(geobox.shape, values.dtype)
        row, column = round((y1 - top) / cfg.burncube.resolution_m), round((left - x0) / cfg.burncube.resolution_m)
        part = (slice(row, row + values.shape[0]), slice(column, column + values.shape[1]))
        out[part], filled[part] = values, True
    if not filled.all():
        raise ValueError("BurnCube: the tiles do not fill the requested box")
    return out, geobox


def burncube_classes(burnt_layer: np.ndarray, count: np.ndarray, cfg: Config) -> np.ndarray:
    """BURNT, UNBURNT or NO_DATA per pixel. PRD C11 applies the same rule to burnt_layer and to second_layer."""
    classes = np.where(burnt_layer > cfg.burncube.burnt_above, BURNT, UNBURNT).astype(np.uint8)
    classes[count < cfg.burncube.min_observations] = NO_DATA
    return classes


def to_grid(classes: np.ndarray, source: GeoBox, target: GeoBox) -> np.ndarray:
    """Classes on another grid. Each target pixel takes the source pixel under its centre; NO_DATA outside."""
    out = np.full(target.shape, NO_DATA, np.uint8)
    rasterio.warp.reproject(
        classes, out, src_transform=source.transform, src_crs=str(source.crs), dst_transform=target.transform,
        dst_crs=str(target.crs), src_nodata=NO_DATA, dst_nodata=NO_DATA, resampling=rasterio.warp.Resampling.nearest,
    )  # fmt: skip
    return out
