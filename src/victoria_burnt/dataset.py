"""One dataset per training fire: features and labels on the Phase 3 image grid (PRD FR-3, FR-4, C7).

data/processed/<fire_id>/
  features.tif  float32, one named band per feature, NaN where undefined
  labels.tif    uint8, band 1 "label" (1 burnt, 0 unburnt, 255 ignore), band 2 "reason" (rasterise.REASONS)
Both files carry the CRS and transform of the images. Tables and figures are made from the saved files.
"""

from __future__ import annotations

import hashlib
import json
import math
from dataclasses import asdict, dataclass
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd
import rasterio
import shapely
from matplotlib.colors import BoundaryNorm, ListedColormap
from matplotlib.patches import Patch

from victoria_burnt import imagery
from victoria_burnt.areas import OpenTestArea, assert_outside_test_aoi, load_candidates
from victoria_burnt.config import Config
from victoria_burnt.download import read_provenance
from victoria_burnt.features import compute_features, feature_names
from victoria_burnt.imagery import POST, PRE, plt
from victoria_burnt.labels import M2_PER_HA, IgnoreRequest
from victoria_burnt.rasterise import BURNT, IGNORE, OUTSIDE_VICTORIA, REASONS, TEST_REASONS, UNBURNT, grey_zone, image_reasons, label_classes

# Raise this when the code changes what a dataset holds, so that finished fires are built again.
DATASET_VERSION = 1

LABEL_BANDS = ["label", "reason"]


class DatasetError(RuntimeError):
    """A dataset does not follow the Phase 4 rules."""


def load_training_fires(cfg: Config) -> gpd.GeoDataFrame:
    """The final fires of Phase 3 with their unchanged Phase 2 polygons, image dates and LGA."""
    pairs = pd.read_csv(cfg.paths.reports / "phase_03" / "image_pairs.csv")
    lga = pd.read_csv(cfg.paths.reports / "phase_02" / "candidate_fires.csv")[["fire_id", "lga"]]
    fires = load_candidates(cfg).merge(pairs[["fire_id", "pre_date", "post_date"]], on="fire_id", validate="one_to_one")
    if len(fires) != len(pairs):
        raise DatasetError("image_pairs.csv lists fires that are not Phase 2 candidates")
    return fires.merge(lga, on="fire_id", validate="one_to_one").sort_values("fire_id", ignore_index=True)


def ignore_request(fire: tuple, cfg: Config) -> IgnoreRequest:
    return IgnoreRequest(
        fire.fire_id, fire.season, pd.Timestamp(fire.pre_date).date(), pd.Timestamp(fire.post_date).date(),
        fire.geometry, imagery.fire_geobox(fire.geometry, cfg),
    )  # fmt: skip


# --- files ------------------------------------------------------------------------------------


@dataclass(frozen=True)
class DatasetPaths:
    features: Path
    labels: Path


def dataset_paths(fire_id: str, cfg: Config) -> DatasetPaths:
    folder = cfg.paths.processed / fire_id
    return DatasetPaths(folder / "features.tif", folder / "labels.tif")


def signature(fire: tuple, label_source_sha256: str, cfg: Config) -> str:
    """Changes when an input file, the polygon, the label download or a parameter changes."""
    files = [p for role in (PRE, POST) for p in asdict(_images(fire, role, cfg)).values()]
    parts = [
        DATASET_VERSION, fire.fire_id, fire.season, fire.pre_date, fire.post_date, fire.geometry.wkb_hex, label_source_sha256,
        [hashlib.sha256(p.read_bytes()).hexdigest() for p in files],
        cfg.grey_zone_m, cfg.resolution_m, asdict(cfg.valid_pixels), cfg.other_burnt_lookback_days, asdict(cfg.features),
        list(cfg.imagery.bands), cfg.imagery.mask_classes, REASONS,
    ]  # fmt: skip
    return hashlib.sha256(json.dumps(parts).encode()).hexdigest()


def _images(fire: tuple, role: str, cfg: Config) -> imagery.ImagePaths:
    return imagery.image_paths(fire.fire_id, role, getattr(fire, f"{role}_date"), cfg)


def is_finished(fire: tuple, expected: str, cfg: Config) -> bool:
    paths = dataset_paths(fire.fire_id, cfg)
    if not (paths.features.exists() and paths.labels.exists()):
        return False
    with rasterio.open(paths.labels) as src:  # written last, so a match means both files are complete
        return src.tags().get("signature") == expected


def _write(path: Path, layers: np.ndarray, names: list[str], geobox, nodata: float, predictor: int, tags: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_suffix(".part")
    with rasterio.open(
        part, "w", driver="GTiff", height=geobox.shape[0], width=geobox.shape[1], count=len(layers), dtype=layers.dtype,
        crs=str(geobox.crs), transform=geobox.transform, nodata=nodata, compress="deflate", predictor=predictor,
        tiled=True, bigtiff="IF_SAFER", num_threads="ALL_CPUS",
    ) as out:  # fmt: skip
        for index, (layer, name) in enumerate(zip(layers, names, strict=True), start=1):
            out.write(layer, index)
            out.set_band_description(index, name)
        out.update_tags(**tags)
    part.rename(path)


def build(
    fire: tuple, other_burnt: np.ndarray, aoi: shapely.Geometry | OpenTestArea, tag: str, cfg: Config,
    burnt: shapely.Geometry | None = None, outside_victoria: np.ndarray | None = None,
) -> None:  # fmt: skip
    """Compute and save the dataset of one fire.

    Phase 8 gives ``burnt``, all burnt land near the box (C1) instead of this fire alone, and the pixels outside Victoria.
    """
    burnt = fire.geometry if burnt is None else burnt
    geobox = imagery.fire_geobox(fire.geometry, cfg)
    assert_outside_test_aoi(shapely.box(*geobox.boundingbox), aoi, f"dataset of {fire.fire_id}")
    expected = {"crs": cfg.area_crs, "transform": geobox.transform, "shape": tuple(geobox.shape), "bands": list(cfg.imagery.bands)}
    raw, fmask = {}, {}
    for role in (PRE, POST):
        raw[role], fmask[role], grid = imagery.read_image(_images(fire, role, cfg))
        if grid != expected:
            raise DatasetError(f"{fire.fire_id}: the {role} image is not on the fire grid")
    has_data = np.logical_and(*((raw[role] != cfg.imagery.reflectance_nodata).all(axis=0) for role in (PRE, POST)))
    features = compute_features(raw[PRE], raw[POST], cfg)
    reasons = {
        **image_reasons(fmask[PRE], fmask[POST], has_data, cfg),
        "grey_zone": grey_zone(burnt, geobox, cfg),
        "other_burnt_land": other_burnt,
        "undefined_index": has_data & np.isnan(features).any(axis=0),
    }
    reason_codes = REASONS
    if outside_victoria is not None:
        reasons[OUTSIDE_VICTORIA], reason_codes = outside_victoria, TEST_REASONS
    label, reason = label_classes(imagery.polygon_mask(burnt, geobox), reasons, reason_codes)

    paths = dataset_paths(fire.fire_id, cfg)
    tags = {"fire_id": fire.fire_id, "pre_date": fire.pre_date, "post_date": fire.post_date, "signature": tag, "licence": cfg.imagery.licence}
    _write(paths.features, features, feature_names(cfg), geobox, np.nan, 3, tags)
    codes = {"label_classes": json.dumps({"burnt": BURNT, "unburnt": UNBURNT, "ignore": IGNORE}), "reason_codes": json.dumps(reason_codes)}
    _write(paths.labels, np.stack([label, reason]), LABEL_BANDS, geobox, None, 1, {**tags, **codes})


def read_labels(fire_id: str, cfg: Config) -> tuple[np.ndarray, np.ndarray]:
    with rasterio.open(dataset_paths(fire_id, cfg).labels) as src:
        return src.read(1), src.read(2)


def read_features(fire_id: str, names: list[str], cfg: Config) -> np.ndarray:
    """The named features as (feature, y, x)."""
    with rasterio.open(dataset_paths(fire_id, cfg).features) as src:
        return src.read([src.descriptions.index(name) + 1 for name in names])


def load_phase_4_fires(cfg: Config) -> gpd.GeoDataFrame:
    """The Phase 4 fires with fold and verdict. Raises when a saved dataset is not the one Phase 4 describes."""
    fires = load_training_fires(cfg)
    source = read_provenance(cfg, cfg.sources.fire_history)["sha256"]
    stale = [f.fire_id for f in fires.itertuples(index=False) if not is_finished(f, signature(f, source, cfg), cfg)]
    if stale:
        raise DatasetError(f"Datasets are missing or out of date, run scripts/run_phase_04.py: {stale}")
    phase_4 = cfg.paths.reports / "phase_04"
    for name, columns in (("folds", ["fold"]), ("alignment_check", ["verdict"]), ("dnbr_medians", ["low_difference"]), ("dataset_summary", ["burnt", "unburnt"])):
        table = pd.read_csv(phase_4 / f"{name}.csv")[["fire_id", *columns]]
        if sorted(table["fire_id"]) != fires["fire_id"].tolist():
            raise DatasetError(f"{name}.csv does not list the training fires")
        fires = fires.merge(table, on="fire_id", validate="one_to_one")
    return fires


# --- tables -----------------------------------------------------------------------------------


def summarise(fire: tuple, cfg: Config) -> dict:
    """Pixel counts and hectares of one saved dataset. Raises if the counts do not add up."""
    label, reason = read_labels(fire.fire_id, cfg)
    inside = imagery.polygon_mask(fire.geometry, imagery.fire_geobox(fire.geometry, cfg))
    burnt, unburnt, ignored = (int((label == value).sum()) for value in (BURNT, UNBURNT, IGNORE))
    by_reason = {f"ignored_{name}": int((reason == code).sum()) for name, code in REASONS.items()}
    if burnt + unburnt + ignored != label.size or sum(by_reason.values()) != ignored:
        raise DatasetError(f"{fire.fire_id}: pixel counts do not add up")
    if not burnt or not unburnt:
        raise DatasetError(f"{fire.fire_id}: no valid pixels of one class (burnt {burnt}, unburnt {unburnt})")
    # Water in the post-fire image is not excluded (C7). Counted here because the DEA mask calls many fresh scars water.
    post_water = imagery.read_image(_images(fire, POST, cfg))[1] == cfg.imagery.mask_classes["water"]
    pixel_ha = cfg.resolution_m**2 / M2_PER_HA  # the grid is in cfg.area_crs
    return {
        "fire_id": fire.fire_id, "season": fire.season, "total_pixels": label.size, "burnt": burnt, "unburnt": unburnt,
        "ignored": ignored, **by_reason,
        "burnt_pct_of_valid": round(100 * burnt / (burnt + unburnt), 2),
        "polygon_ha": round(fire.geometry.area / M2_PER_HA, 1),
        "label_ha_before_masking": round(int(inside.sum()) * pixel_ha, 1),
        "label_ha_after_masking": round(burnt * pixel_ha, 1),
        "label_ha_kept_pct": round(100 * burnt / int(inside.sum()), 1),
        "burnt_called_water_post": int((post_water & (label == BURNT)).sum()),
        "unburnt_called_water_post": int((post_water & (label == UNBURNT)).sum()),
    }  # fmt: skip


def dnbr_medians(fire_id: str, cfg: Config) -> dict:
    """Median dNBR of the valid burnt and unburnt pixels. Information only: nothing is tuned or dropped with it."""
    label, _ = read_labels(fire_id, cfg)
    dnbr = read_features(fire_id, ["dnbr"], cfg)[0]
    burnt, unburnt = (float(np.median(dnbr[label == value])) for value in (BURNT, UNBURNT))
    return {
        "fire_id": fire_id, "median_dnbr_burnt": round(burnt, 3), "median_dnbr_unburnt": round(unburnt, 3),
        "difference": round(burnt - unburnt, 3), "low_difference": burnt - unburnt < cfg.alignment.low_dnbr_difference,
    }  # fmt: skip


def reflectance_range(fire_id: str, cfg: Config) -> dict:
    """Valid pixels with a reflectance value outside 0 to 1. Values are kept as they are."""
    label, _ = read_labels(fire_id, cfg)
    names = [f"{role}_{band}" for role in (PRE, POST) for band in cfg.imagery.bands]
    values = read_features(fire_id, names, cfg)[:, label != IGNORE]
    return {"below_0": int((values < 0).any(axis=0).sum()), "above_1": int((values > 1).any(axis=0).sum()), "nan": int(np.isnan(values).any(axis=0).sum())}


def fill_slits(polygon: shapely.Geometry, width_m: float) -> tuple[shapely.Geometry, int]:
    """The polygon without its holes narrower than ``width_m``, and the number of holes filled. For measuring only."""
    holes = [shapely.Polygon(ring) for part in shapely.get_parts(polygon) for ring in part.interiors]
    slits = [hole for hole in holes if hole.buffer(-width_m / 2).is_empty]
    return shapely.union_all([polygon, *slits]), len(slits)


def slit_effect(fire: tuple, cfg: Config) -> dict:
    """How many burnt pixels the grey zone takes only because of slits inside the label."""
    label, reason = read_labels(fire.fire_id, cfg)
    geobox = imagery.fire_geobox(fire.geometry, cfg)
    filled, n_slits = fill_slits(fire.geometry, cfg.alignment.slit_width_m)
    lost = (reason == REASONS["grey_zone"]) & imagery.polygon_mask(filled, geobox) & ~grey_zone(filled, geobox, cfg)
    burnt = int((label == BURNT).sum())
    return {
        "fire_id": fire.fire_id, "slits": n_slits, "slit_ha": round((filled.area - fire.geometry.area) / M2_PER_HA, 2),
        "grey_pixels_from_slits": int(lost.sum()), "burnt_pixels": burnt,
        "pct_of_burnt_pixels": round(100 * int(lost.sum()) / burnt, 1),
    }  # fmt: skip


def residual_cloud(fire: tuple, cfg: Config) -> list[dict]:
    """Visible cloud and shadow left in valid pixels, for the final images with a hand-tuned Phase 3 outline."""
    label, _ = read_labels(fire.fire_id, cfg)
    rows = []
    for image in cfg.cloud_outlines.images:
        role = image["role"]
        if (image["fire_id"], image["date"], image["used_for"]) != (fire.fire_id, getattr(fire, f"{role}_date"), imagery.VERDICT_PASS):
            continue
        reflectance, fmask, _ = imagery.read_image(_images(fire, role, cfg))
        visible = np.logical_or(*imagery.visible_outline(reflectance, fmask, image["blue_above"], image["nir_below"], cfg))
        left = {name: int((visible & (label == value)).sum()) for name, value in (("burnt", BURNT), ("unburnt", UNBURNT))}
        rows.append(
            {
                "fire_id": fire.fire_id, "role": role, "date": image["date"], "outline_pixels": int(visible.sum()),
                "left_in_burnt": left["burnt"], "left_in_unburnt": left["unburnt"],
                "pct_of_burnt": round(100 * left["burnt"] / int((label == BURNT).sum()), 2),
                "pct_of_unburnt": round(100 * left["unburnt"] / int((label == UNBURNT).sum()), 2),
            }
        )  # fmt: skip
    return rows


# --- alignment figure -------------------------------------------------------------------------

# Colour per map class: used pixels first, then the reasons in the order of REASONS.
_CLASS_COLOURS = {
    "unburnt": "#dfe6d8", "burnt": "#b2182b", "grey_zone": "#8c8c8c", "no_data": "#000000", "cloud_or_shadow": "#7fb7e6",
    "snow": "#ffffff", "water": "#1f4e9c", "other_burnt_land": "#f4a11d", "undefined_index": "#d02bd0",
}  # fmt: skip


def detail_window(label: np.ndarray, size: int) -> tuple[slice, slice]:
    """The window that holds the most pixels of the rarer class, burnt or unburnt: a piece of fire edge to inspect."""
    height, width = label.shape
    size_y, size_x = min(size, height), min(size, width)
    best, chosen = -1, None
    for y in range(0, height - size_y + 1, max(1, size_y // 2)):
        for x in range(0, width - size_x + 1, max(1, size_x // 2)):
            window = (slice(y, y + size_y), slice(x, x + size_x))
            score = min(int((label[window] == BURNT).sum()), int((label[window] == UNBURNT).sum()))
            if score > best:
                best, chosen = score, window
    return chosen


def plot_alignment(fire: tuple, path: Path, cfg: Config) -> None:
    """Post-fire SWIR false colour, dNBR and label classes with the polygon outline. Large fires get a detail row."""
    spec, bands = cfg.alignment, cfg.imagery.figure_false_colour
    label, reason = read_labels(fire.fire_id, cfg)
    layers = read_features(fire.fire_id, [*(f"{POST}_{b}" for b in bands), "dnbr"], cfg)
    colour = np.moveaxis(layers[:3], 0, -1) * cfg.features.reflectance_scale / cfg.imagery.figure_false_colour_max
    colour = np.where(np.isnan(colour), 1, np.clip(colour, 0, 1))  # missing pixels are white
    classes = np.where(label == IGNORE, reason + 1, label)  # 0 unburnt, 1 burnt, 2.. reasons
    palette = ListedColormap(list(_CLASS_COLOURS.values()))
    norm = BoundaryNorm(np.arange(len(_CLASS_COLOURS) + 1) - 0.5, len(_CLASS_COLOURS))
    dnbr_map = plt.get_cmap("PuOr_r").with_extremes(bad="black")

    height, width = label.shape
    step = max(1, math.ceil(max(height, width) / spec.figure_max_pixels))
    views = [((slice(None), slice(None)), step)]
    if step > 1:
        views.append((detail_window(label, spec.figure_detail_pixels), 1))
    left, _, _, top = imagery.fire_geobox(fire.geometry, cfg).boundingbox
    outline = gpd.GeoSeries([fire.geometry.boundary], crs=cfg.area_crs)
    aspect = min(max(height / width, 0.4), 2.2)
    figure, axes = plt.subplots(len(views), 3, figsize=(15, 5 * aspect + 1.2 + 5 * (len(views) - 1)), squeeze=False, layout="constrained",
                                height_ratios=[aspect, 1][: len(views)])  # fmt: skip
    for row, ((rows, columns), thin) in zip(axes, views):
        y0, y1, _ = rows.indices(height)
        x0, x1, _ = columns.indices(width)
        res = cfg.resolution_m
        extent = (left + x0 * res, left + x1 * res, top - y1 * res, top - y0 * res)
        cut = (slice(y0, y1, thin), slice(x0, x1, thin))
        row[0].imshow(colour[cut], extent=extent, interpolation="nearest")
        shown = row[1].imshow(layers[3][cut], extent=extent, cmap=dnbr_map, vmin=-spec.figure_dnbr_max, vmax=spec.figure_dnbr_max, interpolation="nearest")
        row[2].imshow(classes[cut], extent=extent, cmap=palette, norm=norm, interpolation="nearest")
        where = "" if (rows, columns) == (slice(None), slice(None)) else f", detail {y1 - y0} x {x1 - x0} pixels"
        for axis, title, line in zip(row, (f"post {fire.post_date}, SWIR false colour", "dNBR", "label classes"), ("cyan", "black", "black")):
            outline.plot(ax=axis, color=line, linewidth=0.6)
            axis.set(xticks=[], yticks=[], xlabel="", ylabel="", xlim=extent[:2], ylim=extent[2:])
            axis.set_title(title + where, fontsize=10)
        figure.colorbar(shown, ax=row[1], shrink=0.6, pad=0.01)
    present = {"unburnt", "burnt", *(name for name, code in REASONS.items() if (reason == code).any())}
    handles = [Patch(facecolor=c, edgecolor="#555555", linewidth=0.5, label=n.replace("_", " ")) for n, c in _CLASS_COLOURS.items() if n in present]
    figure.legend(handles=handles, loc="outside lower center", ncols=len(handles), frameon=False, fontsize=9)
    figure.suptitle(f"{fire.fire_id}  {fire.name}  pre {fire.pre_date}  post {fire.post_date}  {fire.area_ha:,.0f} ha", fontsize=11)
    path.parent.mkdir(parents=True, exist_ok=True)
    figure.savefig(path, dpi=90, pil_kwargs={"quality": 85})
    plt.close(figure)
