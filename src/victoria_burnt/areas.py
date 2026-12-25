"""Fire areas used in Phase 3, and the guard that keeps every request out of the Test AOI."""

from __future__ import annotations

from dataclasses import dataclass, field

import geopandas as gpd
import pandas as pd
import shapely
from shapely.geometry.base import BaseGeometry

from victoria_burnt.config import Config, TestSetLockedError, assert_test_unlocked

# Edges of a longitude/latitude box are curved in EPSG:3577; add a vertex at least this often (degrees).
_DENSIFY_DEG = 0.01


def load_test_aoi(cfg: Config) -> BaseGeometry:
    """The Test AOI box in EPSG:3577, written by Phase 2. A missing file raises, so the guard cannot be skipped."""
    aoi = gpd.read_file(cfg.paths.interim / "test_aoi.gpkg").to_crs(cfg.area_crs)
    if len(aoi) != 1:
        raise ValueError(f"Expected one Test AOI geometry, found {len(aoi)}")
    return aoi.geometry.iloc[0]


@dataclass(frozen=True)
class OpenTestArea:
    """The Test AOI in Phase 8. Passed instead of the plain polygon, it lets a request into the test area.

    It cannot be made while the test set is locked, so all other code keeps its guard.
    """

    polygon: BaseGeometry
    phase: int
    cfg: Config = field(repr=False)

    def __post_init__(self) -> None:
        assert_test_unlocked(self.phase, self.cfg)


def assert_outside_test_aoi(geometry: BaseGeometry, aoi: BaseGeometry | OpenTestArea, what: str) -> None:
    """Raise if a requested area (EPSG:3577) touches the locked Test AOI (NFR-4)."""
    if geometry.is_empty or not geometry.is_valid:
        raise ValueError(f"{what}: the requested area is empty or invalid")
    if isinstance(aoi, OpenTestArea):
        return
    if geometry.intersects(aoi):
        raise TestSetLockedError(f"{what}: the requested area intersects the locked Test AOI")


def load_candidates(cfg: Config) -> gpd.GeoDataFrame:
    """The Phase 2 candidate list and polygons (EPSG:3577), unchanged, one row per fire."""
    table = pd.read_csv(cfg.paths.reports / "phase_02" / "candidate_fires.csv")
    fires = gpd.read_file(cfg.paths.interim / "candidate_fires.gpkg").to_crs(cfg.area_crs)
    if set(fires["fire_id"]) != set(table["fire_id"]) or len(fires) != len(table):
        raise ValueError("candidate_fires.gpkg and candidate_fires.csv list different fires; rerun Phase 2")
    fires = fires.merge(table[["fire_id", "name"]], on="fire_id", validate="one_to_one")
    fires["start_date"] = pd.to_datetime(fires["start_date"]).dt.date
    return fires[["fire_id", "name", "season", "start_date", "area_ha", "geometry"]]


def lonlat_box(bounds: tuple[float, float, float, float], cfg: Config, crs: str) -> BaseGeometry:
    """A longitude/latitude box as an EPSG:3577 polygon with densified edges."""
    box = shapely.segmentize(shapely.box(*bounds), _DENSIFY_DEG)
    return gpd.GeoSeries([box], crs=crs).to_crs(cfg.area_crs).iloc[0]


def request_boxes(
    area: BaseGeometry, aoi: BaseGeometry | OpenTestArea, cfg: Config, crs: str, max_splits: int = 6
) -> list[tuple[float, float, float, float]]:
    """Longitude/latitude boxes that cover ``area`` (EPSG:3577) without touching the Test AOI.

    One box is enough for almost every fire. A box that reaches the AOI is split into quarters and
    the quarters that hold no part of ``area`` are dropped. An area that itself touches the AOI raises.
    """
    assert_outside_test_aoi(area, aoi, "hotspot request")
    area_ll = gpd.GeoSeries([area], crs=cfg.area_crs).to_crs(crs).iloc[0]
    if isinstance(aoi, OpenTestArea):
        return [area_ll.bounds]
    pending, done = [(area_ll.bounds, 0)], []
    while pending:
        bounds, depth = pending.pop()
        if not lonlat_box(bounds, cfg, crs).intersects(aoi):
            done.append(bounds)
            continue
        if depth == max_splits:
            raise TestSetLockedError("hotspot request: no box layout stays outside the locked Test AOI")
        x0, y0, x1, y1 = bounds
        xm, ym = (x0 + x1) / 2, (y0 + y1) / 2
        for quarter in ((x0, y0, xm, ym), (xm, y0, x1, ym), (x0, ym, xm, y1), (xm, ym, x1, y1)):
            if shapely.box(*quarter).intersects(area_ll):
                pending.append((quarter, depth + 1))
    return sorted(done)
