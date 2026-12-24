"""dNBR threshold baseline and its validation protocol (PRD FR-5, FR-7, C9).

Each fire is counted once: TP, FP, FN and TN at every threshold, over valid pixels only. Thresholds and
scores come from these counts, so pixels are read once and a fire can only affect a threshold through its
own row of counts.

``counts`` is an integer array (fire, threshold, 4), with the last axis in the order of ``COUNTS``.
"""

from __future__ import annotations

from decimal import Decimal
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd
import shapely
from matplotlib.colors import BoundaryNorm, ListedColormap
from matplotlib.lines import Line2D
from matplotlib.patches import Patch

from victoria_burnt import dataset, imagery
from victoria_burnt.config import Config
from victoria_burnt.imagery import POST, PRE, plt
from victoria_burnt.labels import M2_PER_HA
from victoria_burnt.rasterise import BURNT, IGNORE, REASONS, UNBURNT

COUNTS = ["tp", "fp", "fn", "tn"]
METRICS = ["iou", "f1", "precision", "recall"]
EVERYTHING_BURNT = "everything_burnt"


class BaselineError(RuntimeError):
    """The baseline cannot be tuned or scored as C9 asks."""


# --- counts and metrics -----------------------------------------------------------------------


def threshold_grid(low: float, high: float, step: float) -> np.ndarray:
    """Both ends included. Decimal steps, so that 0.15 is 0.15 and not 0.15000000000000002."""
    low, high, step = (Decimal(str(v)) for v in (low, high, step))
    if (high - low) % step:
        raise BaselineError(f"The range {low} to {high} is not a whole number of steps of {step}")
    return np.array([float(low + i * step) for i in range(int((high - low) / step) + 1)])


def thresholds(cfg: Config) -> np.ndarray:
    """The search grid of C9."""
    return threshold_grid(cfg.baseline.threshold_min, cfg.baseline.threshold_max, cfg.baseline.threshold_step)


def confusion_counts(label: np.ndarray, dnbr: np.ndarray, grid: np.ndarray) -> np.ndarray:
    """TP, FP, FN and TN at every threshold of the rising ``grid``. Pixels that are neither burnt nor unburnt are left out."""
    grid = np.asarray(grid, dtype="float32")  # the type of dNBR: a value equal to a threshold is not above it
    if (np.diff(grid) <= 0).any():
        raise ValueError("thresholds must rise")
    above = {}
    for value in (BURNT, UNBURNT):
        values = dnbr[label == value].astype("float32")
        if not np.isfinite(values).all():
            raise BaselineError("A valid pixel has no dNBR")
        passed = np.searchsorted(grid, values, side="left")  # number of thresholds strictly below the value
        n = np.bincount(passed, minlength=len(grid) + 1)
        above[value] = len(values) - np.cumsum(n)[:-1], len(values)
    (tp, burnt), (fp, unburnt) = above[BURNT], above[UNBURNT]
    return np.stack([tp, fp, burnt - tp, unburnt - fp], axis=-1)


def everything_burnt(counts: np.ndarray) -> np.ndarray:
    """The counts when every valid pixel is called burnt."""
    tp, fp, fn, tn = np.moveaxis(counts, -1, 0)
    none = np.zeros_like(tp)
    return np.stack([tp + fn, fp + tn, none, none], axis=-1)


def scores(counts: np.ndarray) -> dict[str, np.ndarray]:
    """IoU, F1, precision and recall of the burnt class. NaN where a denominator is zero."""
    tp, fp, fn, _ = np.moveaxis(np.asarray(counts, dtype="float64"), -1, 0)

    def ratio(top, bottom):
        return np.divide(top, bottom, out=np.full_like(top, np.nan), where=bottom > 0)

    return {"iou": ratio(tp, tp + fp + fn), "f1": ratio(2 * tp, 2 * tp + fp + fn), "precision": ratio(tp, tp + fp), "recall": ratio(tp, tp + fn)}


# --- C9 protocol ------------------------------------------------------------------------------


def best_threshold(counts: np.ndarray, grid: np.ndarray, cfg: Config) -> int:
    """Index of the threshold with the highest mean per-fire IoU over these fires. Ties take the lowest threshold."""
    mean = scores(counts)["iou"].mean(axis=0)
    if not np.isfinite(mean).all():
        raise BaselineError("A fire without burnt pixels has no IoU")
    chosen = int(np.flatnonzero(mean >= mean.max() - cfg.baseline.tie_tolerance)[0])
    if chosen in (0, len(grid) - 1):
        raise BaselineError(f"The best threshold {grid[chosen]} is at the edge of the search range")
    return chosen


def cross_validate(counts: np.ndarray, folds: np.ndarray, grid: np.ndarray, cfg: Config) -> dict[int, int]:
    """Threshold index per held-out fold, tuned only on the fires of the other folds."""
    folds = np.asarray(folds)
    if set(folds) != set(range(1, cfg.folds.n_folds + 1)) or len(folds) != len(counts):
        raise BaselineError(f"Every fire needs one fold from 1 to {cfg.folds.n_folds}, and every fold needs fires")
    return {fold: best_threshold(counts[folds != fold], grid, cfg) for fold in range(1, cfg.folds.n_folds + 1)}


# --- tables -----------------------------------------------------------------------------------


def fire_scores(fire_ids: list[str], counts: np.ndarray, cfg: Config) -> pd.DataFrame:
    """One row per fire from its (4,) counts: scores and hectares over valid pixels. The grid is in cfg.area_crs."""
    table = pd.DataFrame({"fire_id": fire_ids, **dict(zip(COUNTS, counts.T, strict=True)), **scores(counts)})
    pixel_ha = cfg.resolution_m**2 / M2_PER_HA
    table["label_ha"] = (table["tp"] + table["fn"]) * pixel_ha
    table["predicted_ha"] = (table["tp"] + table["fp"]) * pixel_ha
    table["difference_ha"] = table["predicted_ha"] - table["label_ha"]
    table["difference_pct"] = 100 * table["difference_ha"] / table["label_ha"]
    return table


def summarise(table: pd.DataFrame, cfg: Config) -> dict:
    """Per-fire and pooled scores of a ``fire_scores`` table."""
    iou = table["iou"]
    return {
        "n_fires": len(table),
        "mean_iou": round(float(iou.mean()), 4), "median_iou": round(float(iou.median()), 4),
        "lowest_iou": round(float(iou.min()), 4), "lowest_iou_fire": table.loc[iou.idxmin(), "fire_id"],
        "highest_iou": round(float(iou.max()), 4), "highest_iou_fire": table.loc[iou.idxmax(), "fire_id"],
        **{f"mean_{name}": round(float(table[name].mean()), 4) for name in METRICS[1:]},
        "median_abs_difference_pct": round(float(table["difference_pct"].abs().median()), 1),
        "pooled": pooled(table),
    }  # fmt: skip


def pooled(table: pd.DataFrame) -> dict:
    """Scores and hectares of all pixels of these fires together."""
    total = scores(table[COUNTS].sum().to_numpy())
    label_ha, predicted_ha = float(table["label_ha"].sum()), float(table["predicted_ha"].sum())
    return {
        "n_fires": len(table), **{name: round(float(total[name]), 4) for name in METRICS},
        "label_ha": round(label_ha, 1), "predicted_ha": round(predicted_ha, 1),
        "difference_ha": round(predicted_ha - label_ha, 1), "difference_pct": round(100 * (predicted_ha - label_ha) / label_ha, 1),
    }  # fmt: skip


# --- investigation of high scores -------------------------------------------------------------


def traced_edge_share(polygon: shapely.Geometry, cfg: Config) -> float:
    """Percentage of polygon edges whose length is a whole multiple of ``traced_edge_m``."""
    rings = [shapely.get_coordinates(line) for line in shapely.get_parts(polygon.boundary)]
    length = np.concatenate([np.hypot(*np.diff(ring, axis=0).T) for ring in rings])
    length = length[length > cfg.baseline.traced_edge_tolerance_m]
    off = np.abs(length - cfg.baseline.traced_edge_m * np.round(length / cfg.baseline.traced_edge_m))
    return 100 * float((off <= cfg.baseline.traced_edge_tolerance_m).mean())


def check_fire(fire: tuple, threshold: float, cfg: Config) -> dict:
    """Look for a reason why a score could be too good. Information only: nothing is tuned or dropped with it.

    The score is counted again from the Phase 3 images, without features.tif and ``confusion_counts``. The grey
    zone is then put back, and the overlap of the two classes in dNBR is measured.
    """
    near, short = (list(cfg.imagery.bands).index(band) for band in cfg.features.indices["nbr"])
    nbr = {}
    for role in (PRE, POST):
        raw = imagery.read_image(imagery.image_paths(fire.fire_id, role, getattr(fire, f"{role}_date"), cfg))[0]
        a, b = raw[near].astype("float64"), raw[short].astype("float64")
        nbr[role] = np.divide(a - b, a + b, out=np.full_like(a, np.nan), where=(raw != cfg.imagery.reflectance_nodata).all(axis=0) & (a + b > 0))
    dnbr = nbr[PRE] - nbr[POST]
    label, reason = dataset.read_labels(fire.fire_id, cfg)
    inside, burnt = imagery.polygon_mask(fire.geometry, imagery.fire_geobox(fire.geometry, cfg)), dnbr > threshold
    iou = lambda use: float((burnt & inside & use).sum() / ((burnt | inside) & use).sum())  # noqa: E731
    grey = reason == REASONS["grey_zone"]
    return {
        "fire_id": fire.fire_id, "recount_iou": round(iou(label != IGNORE), 4), "iou_with_grey_zone": round(iou((label != IGNORE) | grey), 4),
        "ignored_pct": round(100 * float((label == IGNORE).mean()), 1),
        "ignored_pct_not_grey_zone": round(100 * float(((label == IGNORE) & ~grey).mean()), 1),
        "dnbr_burnt_p1": round(float(np.percentile(dnbr[label == BURNT], 1)), 3),
        "dnbr_unburnt_p99": round(float(np.percentile(dnbr[label == UNBURNT], 99)), 3),
        "edges_on_grid_pct": round(traced_edge_share(fire.geometry, cfg), 1),
    }  # fmt: skip


# --- figures ----------------------------------------------------------------------------------

_INK, _INK_2, _GRID = "#191919", "#666666", "#e7e7e7"
_BLUE, _ORANGE, _AQUA = "#257de0", "#f47230", "#00b894"
_ERROR_CLASSES = {
    "true negative": "#efefef", "true positive": _BLUE, "false positive": _ORANGE, "false negative": _AQUA, "ignored": "#8c8c8c",
}  # fmt: skip


def _style(axis) -> None:
    axis.spines[["top", "right"]].set_visible(False)
    axis.spines[["left", "bottom"]].set_color("#c2c2c2")
    axis.tick_params(colors=_INK_2, length=0)
    axis.set_axisbelow(True)


def _save(figure, path: Path, **options) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    figure.savefig(path, **options)
    plt.close(figure)


def plot_threshold_curve(curve: pd.DataFrame, chosen: dict[int, float], final: float, path: Path, cfg: Config) -> None:
    figure, axis = plt.subplots(figsize=(9, 5), layout="constrained")
    _style(axis)
    axis.grid(axis="y", color=_GRID, linewidth=0.8)
    x = curve["threshold"]
    for fold, threshold in chosen.items():
        y = curve[f"mean_iou_without_fold_{fold}"]
        axis.plot(x, y, color="#b5b5b5", linewidth=1.2)
        axis.plot(threshold, y[x == threshold].item(), "o", color="#8c8c8c", markersize=7, markeredgecolor="white", markeredgewidth=1.5, zorder=4)
    best = curve.loc[x == final, "mean_iou_all_fires"].item()
    axis.plot(x, curve["mean_iou_all_fires"], color=_BLUE, linewidth=2)
    axis.plot(final, best, "o", color=_BLUE, markersize=9, markeredgecolor="white", markeredgewidth=1.5, zorder=5)
    axis.annotate(f"all 45 fires: {final:.2f}", (final, best), (-10, 6), textcoords="offset points", color=_INK, ha="right")
    axis.set(ylim=(0, None), xlim=(x.min(), x.max()))
    for value in cfg.baseline.reference_thresholds:
        axis.axvline(value, color=_INK_2, linewidth=1.2, linestyle=(0, (6, 4)), zorder=1)
        axis.annotate(f"reference {value:.2f}", (value, 0), (4, 6), textcoords="offset points", color=_INK_2, fontsize=9)
    axis.set_xlabel("dNBR threshold", color=_INK_2)
    axis.set_ylabel("mean per-fire IoU of the tuning fires", color=_INK_2)
    axis.set_title("Mean IoU against the dNBR threshold (scores on tuning fires, not validation)", loc="left", color=_INK, fontsize=11)
    handles = [
        Line2D([], [], color=_BLUE, linewidth=2, marker="o", label="all 45 fires, and the final threshold"),
        Line2D([], [], color="#b5b5b5", marker="o", markerfacecolor="#8c8c8c", label="without one fold, and the threshold chosen for that fold"),
    ]
    axis.legend(handles=handles, frameon=False, loc="upper right", labelcolor=_INK_2, fontsize=9)
    _save(figure, path, dpi=130)


def plot_fire_iou(table: pd.DataFrame, reference: pd.DataFrame, review_ids: set[str], path: Path) -> None:
    """Held-out IoU per fire, with the IoU of calling everything burnt as a mark on each bar."""
    table = table.sort_values("iou", ascending=True, ignore_index=True)
    burnt_share = reference.set_index("fire_id")["iou"].reindex(table["fire_id"])
    figure, axis = plt.subplots(figsize=(9, 11), layout="constrained")
    _style(axis)
    axis.grid(axis="x", color=_GRID, linewidth=0.8)
    review = table["fire_id"].isin(review_ids)
    axis.barh(table.index, table["iou"], height=0.66, color=np.where(review, _ORANGE, _BLUE))
    axis.plot(burnt_share.to_numpy(), table.index, "|", color=_INK, markersize=9, markeredgewidth=2)
    mean = table["iou"].mean()
    axis.axvline(mean, color=_INK_2, linewidth=1.5, linestyle=(0, (6, 4)))
    axis.annotate(f"mean {mean:.3f}", (mean, -0.9), (5, 0), textcoords="offset points", color=_INK, va="center", fontsize=9)
    axis.set(ylim=(-1.6, len(table) - 0.4), xlim=(0, 1), yticks=table.index)
    axis.set_yticklabels([f"{f}  (fold {n})" for f, n in zip(table["fire_id"], table["fold"])], fontsize=8)
    axis.set_xlabel("IoU of the burnt class on the held-out fold", color=_INK_2)
    axis.set_title("dNBR baseline: validation IoU per fire", loc="left", color=_INK, fontsize=11)
    handles = [
        Patch(facecolor=_BLUE, label="Phase 4 label check: pass"), Patch(facecolor=_ORANGE, label="Phase 4 label check: review"),
        Line2D([], [], color=_INK, marker="|", linestyle="", markersize=9, markeredgewidth=2, label="IoU if everything is called burnt"),
    ]  # fmt: skip
    figure.legend(handles=handles, loc="outside lower center", ncols=3, frameon=False, labelcolor=_INK_2, fontsize=9)
    _save(figure, path, dpi=120)


def error_classes(label: np.ndarray, dnbr: np.ndarray, threshold: float) -> np.ndarray:
    """0 to 4 in the order of ``_ERROR_CLASSES``."""
    burnt = dnbr > np.float32(threshold)
    return np.select(
        [(label == UNBURNT) & ~burnt, (label == BURNT) & burnt, (label == UNBURNT) & burnt, (label == BURNT) & ~burnt], [0, 1, 2, 3], default=4
    )


def plot_error_map(fire: tuple, row: pd.Series, path: Path, cfg: Config) -> None:
    """SWIR false colour before and after, dNBR, and where the held-out prediction is right, wrong or ignored."""
    spec, bands = cfg.alignment, cfg.imagery.figure_false_colour
    label, _ = dataset.read_labels(fire.fire_id, cfg)
    layers = dataset.read_features(fire.fire_id, [*(f"{role}_{b}" for role in (PRE, POST) for b in bands), "dnbr"], cfg)
    colour = np.moveaxis(layers[:6], 0, -1) * cfg.features.reflectance_scale / cfg.imagery.figure_false_colour_max
    colour = np.where(np.isnan(colour), 1, np.clip(colour, 0, 1))
    classes = error_classes(label, layers[6], row["threshold"])
    height, width = label.shape
    step = int(np.ceil(max(height, width) / spec.figure_max_pixels))
    cut = (slice(None, None, step), slice(None, None, step))
    left, bottom, right, top = imagery.fire_geobox(fire.geometry, cfg).boundingbox
    view = {"extent": (left, right, bottom, top), "interpolation": "nearest"}
    aspect = min(max(height / width, 0.4), 2.2)
    figure, axes = plt.subplots(2, 2, figsize=(13, 13 * aspect + 1.2), layout="constrained")
    axes = axes.ravel()
    axes[0].imshow(colour[cut][..., :3], **view)
    axes[1].imshow(colour[cut][..., 3:], **view)
    limit = spec.figure_dnbr_max
    shown = axes[2].imshow(layers[6][cut], cmap=plt.get_cmap("PuOr_r").with_extremes(bad="black"), vmin=-limit, vmax=limit, **view)
    figure.colorbar(shown, ax=axes[2], shrink=0.6, pad=0.01)
    n = len(_ERROR_CLASSES)
    axes[3].imshow(classes[cut], cmap=ListedColormap(list(_ERROR_CLASSES.values())), norm=BoundaryNorm(np.arange(n + 1) - 0.5, n), **view)
    outline = gpd.GeoSeries([fire.geometry.boundary], crs=cfg.area_crs)
    titles = (f"pre {fire.pre_date}, SWIR false colour", f"post {fire.post_date}, SWIR false colour", "dNBR", f"errors at threshold {row['threshold']:.2f}")
    for axis, title, line in zip(axes, titles, ("cyan", "cyan", "black", "black")):
        outline.plot(ax=axis, color=line, linewidth=0.6)
        axis.set(xticks=[], yticks=[], xlabel="", ylabel="", xlim=(left, right), ylim=(bottom, top))
        axis.set_title(title, fontsize=10)
    handles = [Patch(facecolor=c, edgecolor=_INK_2, linewidth=0.5, label=name) for name, c in _ERROR_CLASSES.items()]
    figure.legend(handles=handles, loc="outside lower center", ncols=n, frameon=False, fontsize=9)
    figure.suptitle(
        f"{fire.fire_id}  fold {row['fold']}  IoU {row['iou']:.3f}  precision {row['precision']:.3f}  recall {row['recall']:.3f}", fontsize=11
    )
    _save(figure, path, dpi=90, pil_kwargs={"quality": 85})
