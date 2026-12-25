"""Label classes and ignore reasons on a fire's 20 m grid (PRD FR-4, C7).

Every pixel gets one class: burnt, unburnt or ignore. An ignored pixel also gets one reason. When
several reasons apply, the first in ``REASONS`` is kept, so the counts per reason add up.
"""

from __future__ import annotations

import math

import numpy as np
import rasterio.features
from odc.geo.geobox import GeoBox
from shapely.geometry.base import BaseGeometry

from victoria_burnt.config import Config
from victoria_burnt.imagery import polygon_mask

UNBURNT, BURNT, IGNORE = 0, 1, 255

# Reason codes, in order of priority. 0 means the pixel is used.
REASONS = {
    "grey_zone": 1,
    "no_data": 2,
    "cloud_or_shadow": 3,
    "snow": 4,
    "water": 5,
    "other_burnt_land": 6,
    "undefined_index": 7,
}

# Phase 8 only: the labels cover Victoria, so land and sea outside it are not scored. Highest priority.
OUTSIDE_VICTORIA = "outside_victoria"
TEST_REASONS = {OUTSIDE_VICTORIA: 8, **REASONS}

# Segments per quarter circle: the buffer edge is then within 1 cm of the true distance.
_QUAD_SEGS = 32


def grey_zone(polygon: BaseGeometry, geobox: GeoBox, cfg: Config) -> np.ndarray:
    """True for pixels whose centre is within ``grey_zone_m`` of a polygon edge, on either side, holes included."""
    return polygon_mask(polygon.boundary.buffer(cfg.grey_zone_m, quad_segs=_QUAD_SEGS), geobox)


def grow(mask: np.ndarray, distance_m: float, resolution_m: float) -> np.ndarray:
    """Add every pixel whose centre is within ``distance_m`` of the centre of a marked pixel."""
    if not mask.any():
        return mask.copy()
    height, width = mask.shape
    reach = distance_m / resolution_m
    n = math.floor(reach)
    padded, out = np.pad(mask, n), np.zeros_like(mask)
    for dy in range(-n, n + 1):
        for dx in range(-n, n + 1):
            if dy * dy + dx * dx <= reach * reach:
                out |= padded[n + dy : n + dy + height, n + dx : n + dx + width]
    return out


def image_reasons(fmask_pre: np.ndarray, fmask_post: np.ndarray, has_data: np.ndarray, cfg: Config) -> dict[str, np.ndarray]:
    """Pixels excluded because of the images. ``has_data``: every reflectance band has a value in both images."""
    rule, classes = cfg.valid_pixels, cfg.imagery.mask_classes
    codes = lambda names: [classes[name] for name in names]  # noqa: E731
    known = codes(name for name in classes if name != "nodata")
    pair = (fmask_pre, fmask_post)
    grown = np.zeros(has_data.shape, dtype=bool)
    for fmask in pair:
        grown |= grow(np.isin(fmask, codes(rule.grown_classes)), rule.grow_m, cfg.resolution_m)
    snow = [name for name in rule.excluded_classes if name not in rule.grown_classes]
    return {
        # A mask value outside the known classes says nothing about the pixel, so it counts as missing.
        "no_data": ~has_data | ~np.isin(fmask_pre, known) | ~np.isin(fmask_post, known),
        "cloud_or_shadow": grown,
        "snow": np.isin(fmask_pre, codes(snow)) | np.isin(fmask_post, codes(snow)),
        "water": np.isin(fmask_pre, codes(rule.pre_fire_excluded_classes)),
    }


def label_classes(inside: np.ndarray, reasons: dict[str, np.ndarray], codes: dict[str, int] = REASONS) -> tuple[np.ndarray, np.ndarray]:
    """Class layer and reason layer (both uint8). ``reasons`` must hold one mask for every name in ``codes``."""
    if set(reasons) != set(codes):
        raise ValueError(f"Expected a mask for each of {sorted(codes)}, got {sorted(reasons)}")
    reason = np.zeros(inside.shape, dtype="uint8")
    for name, code in reversed(codes.items()):  # the highest priority is written last
        reason[reasons[name]] = code
    label = np.where(inside, BURNT, UNBURNT).astype("uint8")
    label[reason != 0] = IGNORE
    return label, reason
