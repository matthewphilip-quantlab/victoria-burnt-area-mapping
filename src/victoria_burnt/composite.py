"""Tier 2 images of Phase 8 (PRD C12): a composite for an image that has no qualifying single date.

Each pixel takes the usable date closest to the anchor inside the C2 window. Usable means valid under C7 in that one
image: it has data and is not cloud, shadow (both grown by 100 m), snow or, before the fire, water. A pixel without a
usable date that is snow or water on a cloud-free date keeps that class, so that it is ignored for the right reason and
counts as clear in C6, as in a single image. Any other pixel is empty. Nothing here looks at a label.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass

import numpy as np
import pandas as pd
import pystac
import rasterio
import shapely
from scipy.ndimage import distance_transform_edt

from victoria_burnt import imagery
from victoria_burnt.areas import OpenTestArea
from victoria_burnt.config import Config
from victoria_burnt.imagery import PRE
from victoria_burnt.rasterise import image_reasons


@dataclass(frozen=True)
class Choice:
    number: np.ndarray  # 1 for the date closest to the anchor, 2 for the next, 0 for an empty pixel
    fmask: np.ndarray  # mask class of the chosen date, 0 for an empty pixel
    near_cloud: np.ndarray  # True where the chosen date has masked cloud or shadow within evaluation.near_cloud_m


def near(mask: np.ndarray, distance_m: float, resolution_m: float) -> np.ndarray:
    """True within ``distance_m`` of the centre of a marked pixel."""
    return distance_transform_edt(~mask) * resolution_m <= distance_m if mask.any() else np.zeros_like(mask)


def choose_dates(masks: Iterable[tuple[np.ndarray, np.ndarray]], role: str, cfg: Config) -> Choice:
    """``masks``: the cloud mask and the has-data mask of each date, closest to the anchor first."""
    number = fmask_out = near_out = None
    for index, (fmask, has_data) in enumerate(masks, start=1):
        if number is None:
            number, second = np.zeros(fmask.shape, "uint8"), np.zeros(fmask.shape, "uint8")
            fmask_out, near_out = np.zeros(fmask.shape, "uint8"), np.zeros(fmask.shape, bool)
        reasons = image_reasons(fmask, fmask, has_data, cfg)
        seen = ~reasons["no_data"] & ~reasons["cloud_or_shadow"]
        ignored = reasons["snow"] | (reasons["water"] if role == PRE else False)
        close = near(reasons["cloud_or_shadow"], cfg.evaluation.near_cloud_m, cfg.resolution_m)
        first = seen & ~ignored & (number == 0)
        spare = seen & ignored & (number == 0) & (second == 0)
        for take in (first, spare):
            fmask_out[take], near_out[take] = fmask[take], close[take]
        number[first], second[spare] = index, index
    if number is None:
        raise ValueError("A composite needs at least one date")
    return Choice(np.where(number == 0, second, number).astype("uint8"), fmask_out, near_out)


def _items(fire: tuple, role: str, day: str, cfg: Config) -> list[pystac.Item]:
    return [pystac.Item.from_dict(i) for i in imagery.saved_items(fire, role, day, cfg)]


def dates_path(fire_id: str, role: str, day: str, cfg: Config):
    """Two bands next to the composite: the date number of each pixel, and whether that date has cloud nearby."""
    return imagery.image_paths(fire_id, role, day, cfg).mask.with_name(f"{role}_{day}_dates.tif")


def build(fire: tuple, role: str, days: list[str], aoi: shapely.Geometry | OpenTestArea, cfg: Config) -> dict:
    """Make and save the composite of these dates, closest to the anchor first, whether or not it meets C6.

    Returns its name (``day``), its C6 percentages, and per date the share of the grid it fills.
    """
    spec, geobox = cfg.imagery, imagery.fire_geobox(fire.geometry, cfg)
    folder = imagery.image_paths(fire.fire_id, role, days[0], cfg).mask.parent / "composite_masks"

    def masks():
        for day in days:
            items = _items(fire, role, day, cfg)
            fmask, contiguity = (imagery._load_band(band, "nearest", items, geobox, folder, aoi, cfg) for band in (spec.mask_band, spec.contiguity_band))
            yield fmask, contiguity == 1

    choice = choose_dates(masks(), role, cfg)
    stats = imagery.pixel_stats(choice.fmask, choice.number > 0, imagery.polygon_mask(fire.geometry, geobox), cfg)
    share = {day: 100 * float((choice.number == n).mean()) for n, day in enumerate(days, start=1)}
    used = sorted(day for day, value in share.items() if value > 0)
    result = {"stats": stats, "share_pct": share, "used": used, "failures": ["no usable pixel"], "day": None}
    if not used:
        return result
    result["failures"] = imagery.threshold_failures(stats["clear_pct_polygon"], stats["clear_pct_bbox"], cfg)
    if result["failures"]:
        return result  # tier 3: the bands are not downloaded
    result["day"] = day = f"composite_{used[0]}_{used[-1]}"
    paths, tag = imagery.image_paths(fire.fire_id, role, day, cfg), " ".join(days)
    if paths.mask.exists():
        with rasterio.open(paths.mask) as src:
            if src.tags().get("dates") == tag and (src.transform, src.shape) == (geobox.transform, tuple(geobox.shape)):
                return result
    out = np.full((len(spec.bands), *geobox.shape), spec.reflectance_nodata, dtype="int16")
    for number, name in enumerate(days, start=1):
        take = choice.number == number
        if take.any():
            values, _, _ = imagery.read_image(imagery.download_image(fire, role, name, aoi, cfg))
            out[:, take] = values[:, take]
    tags = {"fire_id": fire.fire_id, "role": role, "date": day, "dates": tag, "licence": spec.licence}
    imagery._write(paths.reflectance, list(out), list(spec.bands), spec.reflectance_nodata, geobox, tags)
    imagery._write(dates_path(fire.fire_id, role, day, cfg), [choice.number, choice.near_cloud.astype("uint8")], ["date_number", "near_cloud"], 0, geobox, tags)
    imagery._write(paths.mask, [choice.fmask], [spec.mask_band], spec.mask_classes["nodata"], geobox, tags)
    return result


def near_masked_cloud(fire: tuple, role: str, cfg: Config) -> np.ndarray:
    """True within ``near_cloud_m`` of masked cloud or shadow in the image a pixel comes from."""
    day = getattr(fire, f"{role}_date")
    if day.startswith("composite_"):
        with rasterio.open(dates_path(fire.fire_id, role, day, cfg)) as src:
            return src.read(2) == 1
    _, fmask, _ = imagery.read_image(imagery.image_paths(fire.fire_id, role, day, cfg))
    grown = image_reasons(fmask, fmask, np.ones(fmask.shape, bool), cfg)["cloud_or_shadow"]
    return near(grown, cfg.evaluation.near_cloud_m, cfg.resolution_m)


def candidates(scenes: pd.DataFrame, fire_id: str, role: str, rejected: dict) -> list[str]:
    """The dates a composite may use, closest to the anchor first. Dates rejected by eye are left out."""
    rows = scenes[(scenes["fire_id"] == fire_id) & (scenes["role"] == role)].sort_values("days_from_anchor")
    return [day for day in rows["date"] if (fire_id, role, day) not in rejected]
