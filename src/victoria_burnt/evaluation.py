"""Scores of Phase 8 (PRD FR-7, FR-8, C9, C11, C12).

Every score comes from one table of pixel counts, one row per fire, scope, reference, subset and method:
  scope       grid: every pixel of the fire's own grid, for per-fire scores, the official ones
              own: each pixel once, with the fire that owns it (testset.own_pixels), for pooled scores and the area error
  method      model (official), model_filtered (5x5 majority, secondary), dnbr_baseline, dnbr_reference (untuned),
              burncube (wofsmoderate, the benchmark) and burncube_severe (wofssevere, always next to it)
  reference   label, or a BurnCube layer for "model against DEA"
  subset      which valid pixels are counted, see ``subsets``
"""

from __future__ import annotations

import hashlib
import math
from dataclasses import dataclass
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd
from matplotlib.colors import BoundaryNorm, ListedColormap
from matplotlib.lines import Line2D
from matplotlib.patches import Patch

from victoria_burnt import baseline, dataset, imagery, model, testset
from victoria_burnt.baseline import COUNTS, METRICS
from victoria_burnt.benchmark import NO_DATA
from victoria_burnt.config import Config
from victoria_burnt.imagery import POST, PRE, plt
from victoria_burnt.rasterise import BURNT, IGNORE, UNBURNT

MODEL, FILTERED, BASELINE, REFERENCE = "model", "model_filtered", "dnbr_baseline", "dnbr_reference"
DEA, DEA_SEVERE = "burncube", "burncube_severe"
METHODS = [MODEL, FILTERED, BASELINE, REFERENCE, DEA, DEA_SEVERE]
LABEL = "label"
ALL, DEA_DATA = "all", "burncube_data"
GRID, OWN = "grid", "own"
ALL_FIRES, TIER_1 = "all", "tier 1"
KEYS = ["reference", "subset", "method"]


class EvaluationError(RuntimeError):
    """A score cannot be computed as fixed in the PRD and the config."""


@dataclass(frozen=True)
class Rules:
    """The thresholds of one scoring run. The test set only ever sees ``frozen_rules``."""

    model: float
    baseline: float
    reference: float


def frozen_rules(cfg: Config) -> Rules:
    spec = cfg.evaluation
    return Rules(spec.model_threshold, spec.baseline_threshold, spec.reference_threshold)


def load_frozen_model(cfg: Config):
    path = cfg.paths.models / cfg.evaluation.model_file
    if hashlib.sha256(path.read_bytes()).hexdigest() != cfg.evaluation.model_sha256:
        raise EvaluationError(f"{path.name} is not the model frozen in Phase 6")
    return model.load_model(path)


def predict(fitted, fire_id: str, cfg: Config, chunk: int = 1_000_000) -> np.ndarray:
    """Probability of burnt for every valid pixel of the box, in the order of the grid."""
    label, features = model.read_pixels(fire_id, cfg)
    valid = np.flatnonzero(label.ravel() != IGNORE)
    parts = [model.probability(fitted, model.take(features, valid[i : i + chunk])) for i in range(0, len(valid), chunk)]
    return np.concatenate(parts) if parts else np.empty(0, "float32")


# --- maps and counts --------------------------------------------------------------------------


def burnt_maps(fire: tuple, probabilities: np.ndarray, rules: Rules, cfg: Config) -> tuple[np.ndarray, dict[str, np.ndarray]]:
    """The label and one map per method: BURNT, UNBURNT, or NO_DATA where the pixel is not valid or BurnCube has no data."""
    label, _ = dataset.read_labels(fire.fire_id, cfg)
    valid = label != IGNORE
    if len(probabilities) != valid.sum():
        raise EvaluationError(f"{fire.fire_id}: {len(probabilities)} probabilities for {int(valid.sum())} valid pixels")
    by_model = np.zeros(label.shape, dtype=bool)
    by_model[valid] = probabilities > np.float32(rules.model)
    dnbr = dataset.read_features(fire.fire_id, ["dnbr"], cfg)[0]
    burnt = {
        MODEL: by_model,
        FILTERED: model.majority_filter(by_model, valid, cfg.model.majority_window),
        BASELINE: dnbr > np.float32(rules.baseline),
        REFERENCE: dnbr > np.float32(rules.reference),
    }
    maps = {name: np.where(values, BURNT, UNBURNT).astype("uint8") for name, values in burnt.items()}
    cube = testset.read_burncube(fire, cfg)
    maps |= {DEA: cube[cfg.burncube.burnt_layer], DEA_SEVERE: cube[cfg.burncube.second_layer]}
    return label, {name: np.where(valid, values, NO_DATA).astype("uint8") for name, values in maps.items()}


def class_names(edges: list, unit: str) -> list[str]:
    return [f"{low:g} to {high:g}{unit}" for low, high in zip(edges, edges[1:])] + [f"{edges[-1]:g}{unit} or more"]


def subsets(fire: tuple, has_dea: np.ndarray, cfg: Config) -> dict[str, np.ndarray]:
    """The pixel sets that are scored, as masks on the fire's grid.

    all              every valid pixel: the official result
    burncube_data    where BurnCube has data: the three-way comparison, the same pixels for every method
    public, private  PLM25
    label edge, cloud, NDVI before   error analysis; each group covers every valid pixel once
    severity         burnt label pixels of one severity class: only their recall means something
    """
    spec, layers = cfg.evaluation, testset.read_layers(fire.fire_id, cfg)
    ndvi, cuts = dataset.read_features(fire.fire_id, [f"{PRE}_ndvi"], cfg)[0], spec.pre_ndvi_classes
    public, near = layers["public"] == 1, layers["near_cloud"] == 1
    names = [f"below {cuts[0]:g}", *class_names(cuts, "")]
    masks = {
        ALL: np.ones_like(public), DEA_DATA: has_dea, "public": public, "private": ~public,
        **{f"label edge: {name}": layers["edge_class"] == n for n, name in enumerate(class_names(spec.edge_distance_classes_m, " m"), start=1)},
        f"cloud: within {spec.near_cloud_m} m": near, f"cloud: beyond {spec.near_cloud_m} m": ~near,
        **{f"NDVI before: {name}": np.digitize(ndvi, cuts) == n for n, name in enumerate(names)},
    }  # fmt: skip
    severity = testset.read_severity(fire.fire_id, cfg)
    if severity is not None:
        label, _ = dataset.read_labels(fire.fire_id, cfg)
        classes = {**spec.severity["classes"], "outside the map": testset.OUTSIDE_SEVERITY_MAP}
        masks |= {f"severity: {name}": (severity == code) & (label == BURNT) for name, code in classes.items()}
    return masks


def count_fire(fire: tuple, label: np.ndarray, maps: dict[str, np.ndarray], masks: dict[str, np.ndarray], own: np.ndarray) -> pd.DataFrame:
    """The counts of one fire, tidy, on its whole grid and on the pixels it owns. BurnCube is only scored where it has data."""
    has_dea = maps[DEA] != NO_DATA
    rows = []

    def add(reference: str, truth: np.ndarray, subset: str, mask: np.ndarray, method: str) -> None:
        mapped, known, owned = maps[method][mask], truth[mask], own[mask]
        if (mapped == NO_DATA)[known != IGNORE].any():
            raise EvaluationError(f"{fire.fire_id}: {method} has no value for a scored pixel of {subset}")
        for scope, part in ((GRID, slice(None)), (OWN, owned)):
            counts = model.grid_counts(known[part], mapped[part] == BURNT)
            rows.append({"fire_id": fire.fire_id, "scope": scope, "reference": reference, "subset": subset, "method": method, **dict(zip(COUNTS, counts.tolist()))})

    for subset, mask in masks.items():
        for method in METHODS:
            if method in (DEA, DEA_SEVERE) and subset != DEA_DATA:
                # BurnCube on public and private land, but only where it has data: the name says so
                if subset in ("public", "private"):
                    add(LABEL, label, f"{subset}, {DEA_DATA}", mask & has_dea, method)
                continue
            add(LABEL, label, subset, mask, method)
    for land in ("public", "private"):
        for method in METHODS[:4]:
            add(LABEL, label, f"{land}, {DEA_DATA}", masks[land] & has_dea, method)
    for layer in (DEA, DEA_SEVERE):
        truth = np.where(label != IGNORE, maps[layer], IGNORE)
        for method in (MODEL, FILTERED, BASELINE):
            add(layer, truth, DEA_DATA, masks[DEA_DATA], method)
    return pd.DataFrame(rows)


def score_fire(fire: tuple, probabilities: np.ndarray, rules: Rules, cfg: Config, own: np.ndarray | None = None) -> pd.DataFrame:
    """``own``: the owned pixels in another set of fires than the saved one (C13). The saved ones are the default."""
    label, maps = burnt_maps(fire, probabilities, rules, cfg)
    own = testset.read_layers(fire.fire_id, cfg)["own"] == 1 if own is None else own
    return count_fire(fire, label, maps, subsets(fire, maps[DEA] != NO_DATA, cfg), own)


# --- summary ----------------------------------------------------------------------------------


def summarise(counts: pd.DataFrame, tier_1: set[str], cfg: Config) -> pd.DataFrame:
    """One row per set of fires, reference, subset and method.

    Mean and median IoU: per fire on its whole grid, the primary score. A fire without burnt reference pixels in a subset
    has no score there. Pooled scores, hectares and the area error: each pixel once.
    """
    rows = []
    for fires, chosen in ((ALL_FIRES, counts), (TIER_1, counts[counts["fire_id"].isin(tier_1)])):
        for key, part in chosen.groupby(KEYS, sort=False):
            whole, once = part[part["scope"] == GRID], part[part["scope"] == OWN]
            table = baseline.fire_scores(whole["fire_id"].tolist(), whole[COUNTS].to_numpy(), cfg)
            scored, total = table[table["tp"] + table["fn"] > 0], once[COUNTS].sum()
            if not len(scored) or not total["tp"] + total["fn"]:
                continue
            pooled = baseline.pooled(baseline.fire_scores(once["fire_id"].tolist(), once[COUNTS].to_numpy(), cfg))
            rows.append(
                {
                    "fires": fires, **dict(zip(KEYS, key)), "n_fires": len(table), "n_fires_scored": len(scored),
                    "mean_iou": scored["iou"].mean(), "median_iou": scored["iou"].median(),
                    **{f"pooled_{m}": float(baseline.scores(total.to_numpy())[m]) for m in METRICS},
                    **{name: pooled[name] for name in ("label_ha", "predicted_ha", "difference_ha")},
                    "difference_pct": 100 * (total["fp"] - total["fn"]) / (total["tp"] + total["fn"]), **total.to_dict(),
                }
            )  # fmt: skip
    return pd.DataFrame(rows)


FIRE_ALONE, WITH_THIS_VERSION = "supplementary fire alone", "all scored fires with this version"


def supplementary_summary(counts: pd.DataFrame, fire_id: str, cfg: Config) -> pd.DataFrame:
    """C13: the supplementary fire alone, on its whole grid, and all scored fires with this version of the fire.

    ``counts`` holds one set of fires with its own pixel ownership. No verdict is made from it.
    """
    grid = counts[(counts["fire_id"] == fire_id) & (counts["scope"] == GRID)]
    alone = summarise(pd.concat([grid, grid.assign(scope=OWN)], ignore_index=True), set(), cfg)
    everything = summarise(counts, set(), cfg)
    return pd.concat([alone.assign(fires=FIRE_ALONE), everything.assign(fires=WITH_THIS_VERSION)], ignore_index=True)


def headline(summary: pd.DataFrame) -> dict:
    """Mean per-fire IoU, pooled IoU and area error per set of fires and method, on every valid pixel."""
    rows = summary[(summary["reference"] == LABEL) & (summary["subset"] == ALL)]
    return {
        fires: {r.method: {"fires_scored": int(r.n_fires_scored), "mean_iou": round(r.mean_iou, 4), "pooled_iou": round(r.pooled_iou, 4), "area_error_pct": round(r.difference_pct, 2)} for r in part.itertuples()}
        for fires, part in rows.groupby("fires", sort=False)
    }  # fmt: skip


def verdict(counts: pd.DataFrame, summary: pd.DataFrame, cfg: Config) -> dict:
    """The success criteria of the PRD on the official result (C12), and the plain statements C9 and C12 ask for."""
    rows = summary[(summary["fires"] == ALL_FIRES) & (summary["reference"] == LABEL) & (summary["subset"] == ALL)].set_index("method")
    whole = counts[(counts["scope"] == GRID) & (counts["reference"] == LABEL) & (counts["subset"] == ALL)]
    iou = pd.DataFrame({m: baseline.fire_scores(p["fire_id"].tolist(), p[COUNTS].to_numpy(), cfg).set_index("fire_id")["iou"] for m, p in whole.groupby("method")})
    burnt = whole[whole["method"] == MODEL].set_index("fire_id")
    iou = iou[(burnt["tp"] + burnt["fn"] > 0).reindex(iou.index)]
    better = lambda column, other: bool(rows.loc[MODEL, column] > rows.loc[other, column])  # noqa: E731
    area, target, pooled = float(rows.loc[MODEL, "difference_pct"]), better("mean_iou", BASELINE), better("pooled_iou", BASELINE)
    return {
        "test_target_met": target,  # mean per-fire IoU of the model above that of the frozen baseline
        "beats_baseline_pooled_iou": pooled, "mean_and_pooled_iou_agree_on_the_winner": target == pooled,
        "fires_better_than_baseline": int((iou[MODEL] > iou[BASELINE]).sum()), "fires_scored": len(iou),
        "beats_reference_mean_iou": better("mean_iou", REFERENCE), "beats_reference_pooled_iou": better("pooled_iou", REFERENCE),
        "area_error_pct": round(area, 2), "area_error_within_target": abs(area) <= cfg.evaluation.area_error_target_pct,
    }  # fmt: skip


# --- figures ----------------------------------------------------------------------------------

TITLES = {
    MODEL: "model", FILTERED: "model, 5x5 filter", BASELINE: "dNBR baseline", REFERENCE: "dNBR above 0.10",
    DEA: "BurnCube moderate", DEA_SEVERE: "BurnCube severe",
}  # fmt: skip


def plot_fires(counts: pd.DataFrame, path: Path, cfg: Config) -> None:
    """IoU against the label per fire, for the model, the baseline and BurnCube, on the pixels where BurnCube has data."""
    part = counts[(counts["scope"] == GRID) & (counts["reference"] == LABEL) & (counts["subset"] == DEA_DATA)]
    table = pd.DataFrame({m: baseline.fire_scores(p["fire_id"].tolist(), p[COUNTS].to_numpy(), cfg).set_index("fire_id")["iou"] for m, p in part.groupby("method")})
    table = table.sort_values(MODEL).dropna(subset=[MODEL])
    figure, axis = plt.subplots(figsize=(9, 1.8 + 0.55 * len(table)), layout="constrained")
    baseline._style(axis)
    axis.grid(axis="x", color=baseline._GRID, linewidth=0.8)
    y = np.arange(len(table))
    marks = {MODEL: (baseline._BLUE, "o"), BASELINE: ("#8c8c8c", "s"), DEA: (baseline._ORANGE, "D"), DEA_SEVERE: (baseline._AQUA, "^")}
    shown = table[[m for m in marks if m in table]]
    axis.hlines(y, shown.min(axis=1), shown.max(axis=1), color="#d5d5d5", linewidth=2, zorder=1)
    for shift, (method, (colour, marker)) in zip((0.24, 0.08, -0.08, -0.24), marks.items()):  # near-equal scores stay visible
        axis.plot(table[method], y + shift, marker, color=colour, markersize=8, markeredgecolor="white", markeredgewidth=1.2, zorder=3)
    axis.set(yticks=y, xlim=(0, 1.02), ylim=(-0.7, len(table) - 0.3))
    axis.set_yticklabels(table.index, fontsize=8)
    axis.set_xlabel("IoU of the burnt class against the label", color=baseline._INK_2)
    handles = [Line2D([], [], color=c, marker=m, linestyle="", markersize=8, markeredgecolor="white", label=TITLES[k]) for k, (c, m) in marks.items()]
    figure.legend(handles=handles, loc="outside lower center", ncols=4, frameon=False, labelcolor=baseline._INK_2, fontsize=9)
    baseline._save(figure, path, dpi=130)


def plot_maps(fire: tuple, probabilities: np.ndarray, rules: Rules, path: Path, cfg: Config) -> None:
    """The image pair, and where each method is right, wrong or not scored on the fire's whole grid."""
    label, maps = burnt_maps(fire, probabilities, rules, cfg)
    spec, bands = cfg.alignment, cfg.imagery.figure_false_colour
    layers = dataset.read_features(fire.fire_id, [f"{role}_{b}" for role in (PRE, POST) for b in bands], cfg)
    colour = np.moveaxis(layers, 0, -1) * cfg.features.reflectance_scale / cfg.imagery.figure_false_colour_max
    colour = np.where(np.isnan(colour), 1, np.clip(colour, 0, 1))
    height, width = label.shape
    step = max(1, math.ceil(max(height, width) / spec.figure_max_pixels))
    cut = (slice(None, None, step), slice(None, None, step))
    left, bottom, right, top = imagery.fire_geobox(fire.geometry, cfg).boundingbox
    view = {"extent": (left, right, bottom, top), "interpolation": "nearest"}
    aspect = min(max(height / width, 0.4), 2.2)
    figure, axes = plt.subplots(2, 3, figsize=(16, 10.7 * aspect + 1.2), layout="constrained")
    names = list(baseline._ERROR_CLASSES)
    palette = {"cmap": ListedColormap(list(baseline._ERROR_CLASSES.values())), "norm": BoundaryNorm(np.arange(len(names) + 1) - 0.5, len(names))}
    outline = gpd.GeoSeries([fire.geometry.boundary], crs=cfg.area_crs)
    panels = [(f"{PRE} {fire.pre_date}, SWIR false colour", colour[..., :3], {}), (f"{POST} {fire.post_date}, SWIR false colour", colour[..., 3:], {})]
    for method in (MODEL, FILTERED, BASELINE, DEA):
        mapped = maps[method]
        scored = (label != IGNORE) & (mapped != NO_DATA)
        right_, burnt = mapped == label, mapped == BURNT
        classes = np.select([~scored, right_ & ~burnt, right_ & burnt, burnt], [4, 0, 1, 2], default=3)
        panels.append((TITLES[method], classes, palette))
    for axis, (title, image, options) in zip(axes.ravel(), panels):
        axis.imshow(image[cut], **options, **view)
        outline.plot(ax=axis, color="black" if options else "cyan", linewidth=0.6)
        axis.set(xticks=[], yticks=[], xlabel="", ylabel="", xlim=(left, right), ylim=(bottom, top))
        axis.set_title(title, fontsize=10)
    handles = [Patch(facecolor=c, edgecolor="#666666", linewidth=0.5, label="not scored here" if n == "ignored" else n) for n, c in baseline._ERROR_CLASSES.items()]
    figure.legend(handles=handles, loc="outside lower center", ncols=len(handles), frameon=False, fontsize=9)
    figure.suptitle(f"{fire.fire_id}  {fire.name}", fontsize=11)
    baseline._save(figure, path, dpi=80, pil_kwargs={"quality": 85})
