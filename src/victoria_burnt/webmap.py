"""The interactive map of Phase 9 (PRD FR-9, C14): count check, reduced overlays and their alignment check.

Nothing here computes a score. The maps come from the frozen functions of evaluation.py, and an overlay is only written
after its TP, FP, FN and TN equal the committed counts.
"""

from __future__ import annotations

import math
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd
import rasterio
import rasterio.features
import rasterio.warp
import shapely
import yaml
from odc.geo.geobox import GeoBox
from PIL import Image

from victoria_burnt import model
from victoria_burnt.baseline import COUNTS
from victoria_burnt.config import Config
from victoria_burnt.evaluation import ALL, GRID, LABEL
from victoria_burnt.rasterise import BURNT, IGNORE

WEB, GEOGRAPHIC = "EPSG:3857", "EPSG:4326"  # Leaflet stretches an image linearly between its corners in EPSG:3857
OUTSIDE = 0  # no pixel of the fire's grid; transparent
# Codes of the saved PNG files, in the order of the colour tables in map.yaml.
ERRORS = {"correct_unburnt": 1, "correct_burnt": 2, "false_alarm": 3, "missed": 4, "not_scored": 5}
PREDICTION = {"unburnt": 1, "burnt": 2, "not_scored": 3}


class MapError(RuntimeError):
    """The map would show something other than the committed result."""


def load_settings(cfg: Config) -> dict:
    return yaml.safe_load((cfg.repo_root / "configs" / "map.yaml").read_text(encoding="utf-8"))


# --- count check (C14) ------------------------------------------------------------------------


def check_counts(fire_id: str, label: np.ndarray, maps: dict[str, np.ndarray], committed: pd.DataFrame) -> pd.DataFrame:
    """One row per map and count: the committed value, the value of the new map and the difference."""
    rows = committed[(committed["fire_id"] == fire_id) & (committed["scope"] == GRID) & (committed["reference"] == LABEL) & (committed["subset"] == ALL)].set_index("method")
    out = []
    for method, mapped in maps.items():
        new = dict(zip(COUNTS, model.grid_counts(label, mapped == BURNT).tolist()))
        out += [{"fire_id": fire_id, "map": method, "count": c, "committed": int(rows.loc[method, c]), "map_value": new[c]} for c in COUNTS]
    table = pd.DataFrame(out)
    return table.assign(difference=table["map_value"] - table["committed"])


def assert_equal(table: pd.DataFrame) -> None:
    wrong = table[table["difference"] != 0]
    if len(wrong):
        raise MapError(f"The maps differ from the committed counts, so no map is made:\n{wrong.to_string(index=False)}")


# --- overlays ---------------------------------------------------------------------------------


def error_classes(label: np.ndarray, mapped: np.ndarray) -> np.ndarray:
    burnt, truth, scored = mapped == BURNT, label == BURNT, label != IGNORE
    codes = [ERRORS[n] for n in ("correct_burnt", "false_alarm", "missed")]
    return np.select([~scored, burnt & truth, burnt & ~truth, ~burnt & truth], [ERRORS["not_scored"], *codes], ERRORS["correct_unburnt"]).astype("uint8")


def prediction_classes(label: np.ndarray, mapped: np.ndarray) -> np.ndarray:
    return np.select([label == IGNORE, mapped == BURNT], [PREDICTION["not_scored"], PREDICTION["burnt"]], PREDICTION["unburnt"]).astype("uint8")


def web_grid(source: GeoBox, max_pixels: int) -> GeoBox:
    """The fire's box in EPSG:3857, not finer than the source and with at most ``max_pixels`` on the longest side."""
    box, crs = source.boundingbox, str(source.crs)
    left, bottom, right, top = rasterio.warp.transform_bounds(crs, WEB, *box)
    native = min((right - left) / source.shape[1], (top - bottom) / source.shape[0])
    size = max(native, (right - left) / max_pixels, (top - bottom) / max_pixels)
    width, height = math.ceil((right - left) / size - 1e-6), math.ceil((top - bottom) / size - 1e-6)
    return GeoBox((height, width), rasterio.Affine(size, 0, left, 0, -size, top), WEB)


def ground_metres(grid: GeoBox) -> float:
    """Size of a display pixel on the ground. EPSG:3857 stretches lengths by 1 / cos(latitude)."""
    south, north = corners(grid)[0][0], corners(grid)[1][0]
    return grid.transform.a * math.cos(math.radians((south + north) / 2))


def corners(grid: GeoBox) -> list[list[float]]:
    """[[south, west], [north, east]], as Leaflet takes them."""
    west, south, east, north = rasterio.warp.transform_bounds(WEB, GEOGRAPHIC, *grid.boundingbox)
    return [[south, west], [north, east]]


def reduce_classes(classes: np.ndarray, source: GeoBox, target: GeoBox) -> np.ndarray:
    """Nearest neighbour: no class is mixed, and scattered errors keep their share (a majority would remove them)."""
    out = np.full(target.shape, OUTSIDE, "uint8")
    rasterio.warp.reproject(
        classes, out, src_transform=source.transform, src_crs=str(source.crs), dst_transform=target.transform, dst_crs=WEB,
        resampling=rasterio.warp.Resampling.nearest, src_nodata=OUTSIDE, dst_nodata=OUTSIDE,
    )  # fmt: skip
    return out


def reduce_image(colour: np.ndarray, source: GeoBox, target: GeoBox) -> np.ndarray:
    """(3, y, x) from 0 to 1 with NaN for missing data -> (y, x, 4) uint8, averaged and transparent without data."""
    out = np.full((3, *target.shape), np.nan, "float32")
    rasterio.warp.reproject(
        colour.astype("float32"), out, src_transform=source.transform, src_crs=str(source.crs), dst_transform=target.transform, dst_crs=WEB,
        resampling=rasterio.warp.Resampling.average, src_nodata=np.nan, dst_nodata=np.nan,
    )  # fmt: skip
    known = np.isfinite(out).all(axis=0)
    rgb = np.where(known, np.clip(out, 0, 1) * 255, 0).round().astype("uint8")
    return np.dstack([*rgb, np.where(known, 255, 0).astype("uint8")])


def write_classes(classes: np.ndarray, codes: dict[str, int], colours: dict[str, list[int]], path: Path) -> None:
    """A palette PNG that holds the class codes themselves, so the file can be read back and checked."""
    table = {OUTSIDE: [0, 0, 0, 0], **{code: colours[name] for name, code in codes.items()}}
    image = Image.fromarray(classes)
    image.putpalette([v for code in sorted(table) for v in table[code][:3]])
    image.save(path, optimize=True, transparency=bytes(table[code][3] for code in sorted(table)))


def read_classes(path: Path) -> np.ndarray:
    with Image.open(path) as image:
        return np.asarray(image)


def outline(polygon: shapely.Geometry, tolerance_m: float, cfg: Config) -> dict:
    """The label outline in longitude and latitude, simplified for display."""
    simple = shapely.make_valid(polygon.simplify(tolerance_m))
    parts = [p for p in shapely.get_parts(simple) if p.geom_type in ("Polygon", "MultiPolygon")]
    line = gpd.GeoSeries([shapely.union_all(parts)], crs=cfg.area_crs).to_crs(GEOGRAPHIC).iloc[0]
    return shapely.geometry.mapping(shapely.set_precision(line, 1e-5))


# --- alignment --------------------------------------------------------------------------------


def alignment(classes: np.ndarray, bounds: list[list[float]], drawn: dict) -> dict:
    """Read the finished overlay as Leaflet draws it and compare it with the outline on the page.

    Burnt label pixels must lie inside the outline and unburnt ones outside. The 40 m grey zone is not scored, so a shift
    of more than 40 m shows up here. ``best_shift`` is the shift in display pixels at which they agree best: 0, 0 when aligned.
    """
    (south, west), (north, east) = bounds
    left, bottom, right, top = rasterio.warp.transform_bounds(GEOGRAPHIC, WEB, west, south, east, north)
    height, width = classes.shape
    transform = rasterio.transform.from_bounds(left, bottom, right, top, width, height)
    shape = gpd.GeoSeries([shapely.geometry.shape(drawn)], crs=GEOGRAPHIC).to_crs(WEB).iloc[0]
    inside = rasterio.features.geometry_mask([shape], classes.shape, transform, invert=True)
    burnt = np.isin(classes, [ERRORS["correct_burnt"], ERRORS["missed"]])
    unburnt = np.isin(classes, [ERRORS["correct_unburnt"], ERRORS["false_alarm"]])

    def agreement(dy: int, dx: int) -> float:
        moved = np.roll(inside, (dy, dx), (0, 1))
        return float(((burnt & moved) | (unburnt & ~moved)).sum() / (burnt | unburnt).sum())

    shifts = {(dy, dx): agreement(dy, dx) for dy in range(-3, 4) for dx in range(-3, 4)}
    best = max(shifts, key=lambda s: (shifts[s], -abs(s[0]) - abs(s[1])))
    return {"inside_outline_pct": round(100 * shifts[0, 0], 3), "best_shift": list(best)}


def class_shares(classes: np.ndarray, codes: dict[str, int]) -> dict[str, float]:
    """Share of each class in percent, without the pixels outside the fire's grid."""
    known = classes != OUTSIDE
    return {name: 100 * float((classes[known] == code).mean()) for name, code in codes.items()}
