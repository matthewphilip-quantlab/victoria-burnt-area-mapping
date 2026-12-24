"""Per-pixel random forest and LightGBM models and their nested validation (PRD FR-6, FR-7, C10).

Nested validation. For an outer fold k, every candidate is trained on the folds other than k and j and scored on
fold j, for each j other than k. The candidate and threshold with the highest mean per-fire IoU over those fires are
refitted on every fold other than k and scored on all valid pixels of fold k. A fit is named by the set of folds
left out of it, so the fit without {k, j} serves outer fold k (scoring j) and outer fold j (scoring k). The fits
without one fold give the held-out scores and also the selection of the final model.

Counts are integer arrays with the last axis in the order of ``baseline.COUNTS``.
"""

from __future__ import annotations

import hashlib
import math
from dataclasses import dataclass
from pathlib import Path

import geopandas as gpd
import joblib
import lightgbm
import numpy as np
import pandas as pd
from matplotlib.colors import BoundaryNorm, ListedColormap
from matplotlib.lines import Line2D
from matplotlib.patches import Patch
from scipy import ndimage
from sklearn.ensemble import RandomForestClassifier

from victoria_burnt import baseline, dataset, imagery
from victoria_burnt.config import Config
from victoria_burnt.features import feature_names
from victoria_burnt.imagery import POST, PRE, plt
from victoria_burnt.labels import M2_PER_HA
from victoria_burnt.rasterise import BURNT, IGNORE, REASONS, UNBURNT

FOREST = "random_forest"
BOOSTING = "lightgbm"
ALL = "all"  # selection over every candidate: the primary result
CHANGE = "change"
_CHUNK = 5_000  # rows predicted at once; has no effect on the result


class ModelError(RuntimeError):
    """The model cannot be trained, selected or scored as C10 asks."""


# --- pixels -----------------------------------------------------------------------------------


@dataclass(frozen=True)
class Sample:
    """The pixels of one fire used for fitting and for the inner selection. x is (pixel, feature)."""

    fire_id: str
    fold: int
    train_x: np.ndarray
    train_y: np.ndarray
    inner_x: np.ndarray
    inner_y: np.ndarray


def _rng(fire_id: str, purpose: str, cfg: Config) -> np.random.Generator:
    """A generator from the config seed that does not depend on which other fires exist."""
    return np.random.default_rng([cfg.seed, *hashlib.sha256(f"{purpose}/{fire_id}".encode()).digest()])


def draw_training(label: np.ndarray, fire_id: str, cfg: Config) -> np.ndarray:
    """Flat indices of the training pixels: the same number of burnt and unburnt pixels in every fire."""
    rng, chosen = _rng(fire_id, "train", cfg), []
    for value, n in ((BURNT, cfg.model.sample_burnt_per_fire), (UNBURNT, cfg.model.sample_unburnt_per_fire)):
        pixels = np.flatnonzero(label == value)
        if len(pixels) < n:
            raise ModelError(f"{fire_id}: {len(pixels)} pixels of class {value}, {n} needed")
        chosen.append(rng.choice(pixels, n, replace=False))
    return np.concatenate(chosen)


def draw_inner(label: np.ndarray, fire_id: str, cfg: Config) -> np.ndarray:
    """Flat indices of a uniform sample of the valid pixels, in random order."""
    pixels = np.flatnonzero(label != IGNORE)
    return _rng(fire_id, "inner", cfg).permutation(pixels)[: cfg.model.inner_score_pixels_per_fire]


def read_pixels(fire_id: str, cfg: Config) -> tuple[np.ndarray, np.ndarray]:
    """The label grid (y, x) and the C10 features (feature, y, x). The features are the bands of features.tif only."""
    return dataset.read_labels(fire_id, cfg)[0], dataset.read_features(fire_id, feature_names(cfg), cfg)


def take(features: np.ndarray, index: np.ndarray) -> np.ndarray:
    """Rows (pixel, feature) at flat pixel indices. Raises when a value is missing."""
    rows = np.ascontiguousarray(features.reshape(len(features), -1)[:, index].T)
    if not np.isfinite(rows).all():
        raise ModelError("A valid pixel has a missing feature")
    return rows


def load_sample(fire_id: str, fold: int, cfg: Config) -> Sample:
    label, features = read_pixels(fire_id, cfg)
    flat = label.ravel()
    train, inner = draw_training(flat, fire_id, cfg), draw_inner(flat, fire_id, cfg)
    return Sample(fire_id, fold, take(features, train), flat[train], take(features, inner), flat[inner])


def samples_hash(samples: list[Sample]) -> str:
    digest = hashlib.sha256()
    for s in samples:
        digest.update(f"{s.fire_id}/{s.fold}".encode())
        for array in (s.train_x, s.train_y, s.inner_x, s.inner_y):
            digest.update(array.tobytes())
    return digest.hexdigest()


# --- models -----------------------------------------------------------------------------------


def fit(candidate: dict, samples: list[Sample], left_out: frozenset[int], cfg: Config):
    """Fit one candidate on the training pixels of every fire whose fold is not left out."""
    used = [s for s in samples if s.fold not in left_out]
    x, y = np.concatenate([s.train_x for s in used]), np.concatenate([s.train_y for s in used])
    if not np.isin(y, (BURNT, UNBURNT)).all():
        raise ModelError("An ignored pixel is in the training sample")
    if candidate["family"] == FOREST:
        model = RandomForestClassifier(**candidate["params"], random_state=cfg.seed, n_jobs=-1)
        return model.fit(x, y)
    params = {"deterministic": True, "force_row_wise": True, "verbose": -1}
    model = lightgbm.LGBMClassifier(**candidate["params"], **params, random_state=cfg.seed, n_jobs=cfg.model.lightgbm_fit_threads)
    return model.fit(x, y).booster_


def probability(model, x: np.ndarray) -> np.ndarray:
    """Probability of the burnt class per row, as float32."""
    if isinstance(model, lightgbm.Booster):
        return model.predict(x, num_threads=0).astype("float32")
    # scikit-learn adds up the trees in the order the threads finish, which changes the last digits. Each chunk is
    # therefore predicted by one thread, and the chunks run in parallel.
    model.n_jobs = 1
    chunks = [x[i : i + _CHUNK] for i in range(0, len(x), _CHUNK)]
    parts = joblib.Parallel(n_jobs=-1, prefer="threads")(joblib.delayed(model.predict_proba)(chunk) for chunk in chunks)
    return np.concatenate(parts)[:, list(model.classes_).index(BURNT)].astype("float32")


def save_model(model, stem: Path) -> Path:
    """LightGBM as its text format, a random forest with joblib. Returns the path with its suffix."""
    stem.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(model, lightgbm.Booster):
        path = stem.with_suffix(".txt")
        path.write_text(model.model_to_string(num_iteration=-1))
    else:
        path = stem.with_suffix(".joblib")
        joblib.dump(model, path, compress=3)
    return path


def load_model(path: Path):
    return lightgbm.Booster(model_str=path.read_text()) if path.suffix == ".txt" else joblib.load(path)


# --- selection --------------------------------------------------------------------------------


def thresholds(cfg: Config) -> np.ndarray:
    return baseline.threshold_grid(cfg.model.threshold_min, cfg.model.threshold_max, cfg.model.threshold_step)


def inner_counts(model, samples: list[Sample], fold: int, cfg: Config) -> dict[str, np.ndarray]:
    """Counts (threshold, 4) on the inner sample of every fire of one fold."""
    grid = thresholds(cfg)
    return {s.fire_id: baseline.confusion_counts(s.inner_y, probability(model, s.inner_x), grid) for s in samples if s.fold == fold}


@dataclass(frozen=True)
class Choice:
    candidate: int  # position in cfg.model.candidates
    threshold: int  # position in thresholds()
    mean_iou: float  # on the inner samples of the fires used for the choice: not a validation score


def mean_iou_curves(counts: np.ndarray) -> np.ndarray:
    """Mean per-fire IoU (candidate, threshold) from counts (candidate, fire, threshold, 4)."""
    curves = baseline.scores(counts)["iou"].mean(axis=1)
    if not np.isfinite(curves).all():
        raise ModelError("A fire without burnt pixels has no IoU")
    return curves


def select(curves: np.ndarray, allowed: list[int], cfg: Config) -> Choice:
    """The best allowed candidate and threshold. Ties take the first candidate, then the lowest threshold."""
    best = curves[allowed].max()
    for candidate in allowed:
        hits = np.flatnonzero(curves[candidate] >= best - cfg.model.tie_tolerance)
        if len(hits):
            return Choice(candidate, int(hits[0]), float(curves[candidate, hits[0]]))
    raise ModelError("No candidate can be selected")


def selections(cfg: Config) -> dict[str, list[int]]:
    """Candidates per selection: all of them (primary), and each family on its own."""
    families = [c["family"] for c in cfg.model.candidates]
    return {ALL: list(range(len(families))), **{f: [i for i, g in enumerate(families) if g == f] for f in (FOREST, BOOSTING) if f in families}}


def selection_curves(samples: list[Sample], outer: int | None, counts_of, cfg: Config) -> np.ndarray:
    """Mean IoU (candidate, threshold) over the fires outside fold ``outer``, each scored by a fit that never saw its fold.

    ``counts_of(candidate, left_out, fold)`` returns the inner counts of the fires of ``fold``. With ``outer=None``
    every fire takes part, which is the selection of the final model.
    """
    ids = [s.fire_id for s in samples if s.fold != outer]
    out = []
    for candidate in range(len(cfg.model.candidates)):
        found = {}
        for fold in range(1, cfg.folds.n_folds + 1):
            if fold != outer:
                found |= counts_of(candidate, frozenset({fold} | ({outer} if outer else set())), fold)
        out.append(np.stack([found[i] for i in ids]))
    return mean_iou_curves(np.stack(out))


# --- comparison with the baseline -------------------------------------------------------------


def bootstrap_mean(difference: np.ndarray, groups: np.ndarray, cfg: Config) -> tuple[float, float]:
    """Percentile interval of the mean per-fire difference, resampling whole spatial groups."""
    code = pd.factorize(groups)[0]
    total, size = np.bincount(code, weights=difference), np.bincount(code)
    picks = np.random.default_rng(cfg.seed).integers(0, len(size), (cfg.model.bootstrap_resamples, len(size)))
    means = total[picks].sum(axis=1) / size[picks].sum(axis=1)
    tail = (100 - cfg.model.bootstrap_interval_pct) / 2
    low, high = np.percentile(means, [tail, 100 - tail])
    return float(low), float(high)


# --- feature importance -----------------------------------------------------------------------


def importance_groups(cfg: Config) -> dict[str, dict[str, list[int]]]:
    """Feature positions per group, for two groupings that each cover every feature once: by band and by image."""
    names, plain, moment = feature_names(cfg), [], []
    for name in names:
        role = next((r for r in (PRE, POST) if name.startswith(f"{r}_")), CHANGE)
        moment.append(role)
        plain.append(name.removeprefix(f"{role}_") if role != CHANGE else name.removeprefix("d_") if name.startswith("d_") else name[1:])
    by_band = {group: [i for i, p in enumerate(plain) if p in members] for group, members in cfg.model.importance_groups.items()}
    by_image = {role: [i for i, m in enumerate(moment) if m == role] for role in (PRE, POST, CHANGE)}
    for grouping in (by_band, by_image):
        if sorted(i for members in grouping.values() for i in members) != list(range(len(names))):
            raise ModelError("The importance groups must cover every feature exactly once")
    return {"band": by_band, "image": by_image}


def permutation_importance(model, threshold: float, sample: Sample, cfg: Config) -> list[dict]:
    """Loss of IoU on one held-out fire when a group of features is shuffled between its pixels, all with one order."""
    n = cfg.model.importance_pixels_per_fire
    x, y, grid = sample.inner_x[:n], sample.inner_y[:n], np.array([threshold])
    iou = lambda rows: float(baseline.scores(baseline.confusion_counts(y, probability(model, rows), grid))["iou"][0])  # noqa: E731
    full, rng, out = iou(x), _rng(sample.fire_id, "importance", cfg), []
    for grouping, groups in importance_groups(cfg).items():
        for group, columns in groups.items():
            losses = []
            for _ in range(cfg.model.importance_repeats):
                shuffled = x.copy()
                shuffled[:, columns] = x[rng.permutation(len(x))][:, columns]
                losses.append(full - iou(shuffled))
            out.append({"fire_id": sample.fire_id, "grouping": grouping, "group": group, "n_features": len(columns), "iou": full, "iou_loss": float(np.mean(losses))})
    return out


# --- investigation of high scores -------------------------------------------------------------


def features_from_images(fire: tuple, index: np.ndarray, cfg: Config) -> np.ndarray:
    """The features at flat pixel indices, worked out again from the Phase 3 images without features.py or features.tif."""
    bands, value = list(cfg.imagery.bands), {}
    for role in (PRE, POST):
        raw = imagery.read_image(imagery.image_paths(fire.fire_id, role, getattr(fire, f"{role}_date"), cfg))[0]
        picked = raw.reshape(len(bands), -1)[:, index].astype("float64")
        value[role] = dict(zip(bands, np.where(picked == cfg.imagery.reflectance_nodata, np.nan, picked) / cfg.features.reflectance_scale))
        for name, (first, second) in cfg.features.indices.items():
            a, b = value[role][first], value[role][second]
            value[role][name] = np.divide(a - b, a + b, out=np.full_like(a, np.nan), where=a + b > 0)
    columns = []
    for name in feature_names(cfg):
        role = next((r for r in (PRE, POST) if name.startswith(f"{r}_")), None)
        if role:
            columns.append(value[role][name.removeprefix(f"{role}_")])
        else:
            plain = name.removeprefix("d_") if name.startswith("d_") else name[1:]
            columns.append(value[PRE][plain] - value[POST][plain])
    return np.stack(columns, axis=1).astype("float32")


def best_single_threshold(x: np.ndarray, y: np.ndarray, names: list[str]) -> tuple[str, float]:
    """The feature that separates the classes of one fire best with one threshold, chosen with the labels. Not a score."""
    burnt, best = (y == BURNT), ("", 0.0)
    for name, values in zip(names, x.T):
        order = np.argsort(values, kind="stable")
        for ranked, direction in ((order, "below"), (order[::-1], "above")):
            tp = np.cumsum(burnt[ranked])
            last = np.append(np.diff(values[ranked]) != 0, True)  # equal values fall on the same side
            iou = float((tp / (np.arange(1, len(y) + 1) + burnt.sum() - tp))[last].max())
            if iou > best[1]:
                best = (f"{name} {direction}", iou)
    return best


def check_fire(fire: tuple, fitted, threshold: float, sample: Sample, cfg: Config) -> dict:
    """Look for a reason why a score could be too good. Information only: nothing is chosen with it."""
    label, reason = dataset.read_labels(fire.fire_id, cfg)
    label, reason = label.ravel(), reason.ravel()
    use = np.flatnonzero((label != IGNORE) | (reason == REASONS["grey_zone"]))
    inside = imagery.polygon_mask(fire.geometry, imagery.fire_geobox(fire.geometry, cfg)).ravel()[use]
    rows = features_from_images(fire, use, cfg)
    seen, valid = np.isfinite(rows).all(axis=1), label[use] != IGNORE
    burnt = (probability(fitted, rows) > np.float32(threshold)) & seen
    iou = lambda keep: float((burnt & inside & keep).sum() / ((burnt | inside) & keep).sum())  # noqa: E731
    name, single = best_single_threshold(sample.inner_x, sample.inner_y, feature_names(cfg))
    return {"fire_id": fire.fire_id, "recount_iou": iou(valid), "iou_with_grey_zone": iou(seen), "best_single_feature": name, "best_single_feature_iou": single}


# --- evidence for the U-Net decision ----------------------------------------------------------


def majority_filter(burnt: np.ndarray, valid: np.ndarray, window: int) -> np.ndarray:
    """Each valid pixel takes the majority of the valid pixels in the window around it. A draw keeps its own value."""
    ones = np.ones(window, dtype="int32")

    def total(mask):
        rows = ndimage.convolve1d((mask & valid).astype("int32"), ones, axis=0, mode="constant")
        return ndimage.convolve1d(rows, ones, axis=1, mode="constant")

    votes, n = 2 * total(burnt), total(valid)
    return np.where(votes == n, burnt, votes > n) & valid


def grid_counts(label: np.ndarray, burnt: np.ndarray) -> np.ndarray:
    return np.array([((label == BURNT) & burnt).sum(), ((label == UNBURNT) & burnt).sum(), ((label == BURNT) & ~burnt).sum(), ((label == UNBURNT) & ~burnt).sum()])


def error_patches(label: np.ndarray, burnt: np.ndarray, cfg: Config) -> list[dict]:
    """Connected patches of false positives and false negatives by size class. Pixels touch along edges and corners.

    ``iou_if_fixed`` is the IoU of the fire if every error in patches of that size class were corrected.
    """
    edges = [0, *cfg.model.patch_edges_ha, math.inf]
    size_class, masks, patches = {}, {"fp": (label == UNBURNT) & burnt, "fn": (label == BURNT) & ~burnt}, {}
    for kind, mask in masks.items():
        found, n = ndimage.label(mask, structure=np.ones((3, 3)))
        pixels = np.bincount(found.ravel(), minlength=n + 1)[1:]
        size_class[kind] = np.digitize(pixels * cfg.resolution_m**2 / M2_PER_HA, edges[1:-1])
        patches[kind] = pixels
    tp, fp, fn, _ = grid_counts(label, burnt)
    out = []
    for i, (low, high) in enumerate(zip(edges[:-1], edges[1:])):
        fixed = {kind: int(patches[kind][size_class[kind] == i].sum()) for kind in masks}
        out.append(
            {
                "min_ha": low, "max_ha": high, "fp_pixels": fixed["fp"], "fn_pixels": fixed["fn"],
                "fp_patches": int((size_class["fp"] == i).sum()), "fn_patches": int((size_class["fn"] == i).sum()),
                "iou_if_fixed": float((tp + fixed["fn"]) / (tp + fn + fp - fixed["fp"])),
            }
        )  # fmt: skip
    return out


# --- figures ----------------------------------------------------------------------------------

_MODEL, _BASELINE = baseline._BLUE, "#8c8c8c"


def plot_comparison(table: pd.DataFrame, path: Path) -> None:
    """Held-out IoU of the model and the baseline per fire, joined by a line."""
    table = table.sort_values("iou", ascending=True, ignore_index=True)
    figure, axis = plt.subplots(figsize=(9, 11), layout="constrained")
    baseline._style(axis)
    axis.grid(axis="x", color=baseline._GRID, linewidth=0.8)
    better = table["iou"] > table["baseline_iou"]
    axis.hlines(table.index, table["baseline_iou"], table["iou"], color=np.where(better, _MODEL, baseline._ORANGE), linewidth=2, zorder=2)
    axis.plot(table["baseline_iou"], table.index, "o", color=_BASELINE, markersize=8, markeredgecolor="white", markeredgewidth=1.5, zorder=3)
    axis.scatter(table["iou"], table.index, c=np.where(better, _MODEL, baseline._ORANGE), s=72, edgecolors="white", linewidths=1.5, zorder=4)
    for column, colour, name, side in (("iou", _MODEL, "model", 5), ("baseline_iou", _BASELINE, "baseline", -5)):
        mean = table[column].mean()
        axis.axvline(mean, color=colour, linewidth=1.5, linestyle=(0, (6, 4)), zorder=1)
        axis.annotate(f"{name} mean {mean:.3f}", (mean, -1.1), (side, 0), textcoords="offset points", color=baseline._INK, va="center",
                      ha="left" if side > 0 else "right", fontsize=9)  # fmt: skip
    axis.set(ylim=(-1.8, len(table) - 0.4), xlim=(0, 1.02), yticks=table.index)
    axis.set_yticklabels([f"{f}  (fold {n})" for f, n in zip(table["fire_id"], table["fold"])], fontsize=8)
    axis.set_xlabel("IoU of the burnt class on the held-out fold", color=baseline._INK_2)
    axis.set_title(f"Per-pixel model against the dNBR baseline: higher IoU on {int(better.sum())} of {len(table)} fires", loc="left", color=baseline._INK, fontsize=11)
    dot = {"marker": "o", "markersize": 8, "markeredgecolor": "white"}
    handles = [
        Line2D([], [], color=_MODEL, linewidth=2, **dot, label="model, better than the baseline"),
        Line2D([], [], color=baseline._ORANGE, linewidth=2, **dot, label="model, worse than the baseline"),
        Line2D([], [], color=_BASELINE, linestyle="", **dot, label="dNBR baseline"),
    ]
    figure.legend(handles=handles, loc="outside lower center", ncols=3, frameon=False, labelcolor=baseline._INK_2, fontsize=9)
    baseline._save(figure, path, dpi=120)


def plot_importance(summary: pd.DataFrame, path: Path) -> None:
    """Mean loss of IoU per feature group, one panel per grouping, on one shared scale."""
    parts = {name: rows.sort_values("mean_iou_loss") for name, rows in summary.groupby("grouping", sort=False)}
    figure, axes = plt.subplots(len(parts), 1, figsize=(8.5, 6), layout="constrained", sharex=True, height_ratios=[len(p) for p in parts.values()])
    titles = {"band": "Shuffled by band or index (before, after and change together)", "image": "Shuffled by image (all bands and indices together)"}
    for axis, (name, rows) in zip(axes, parts.items()):
        baseline._style(axis)
        axis.grid(axis="x", color=baseline._GRID, linewidth=0.8)
        axis.barh(range(len(rows)), rows["mean_iou_loss"], height=0.6, color=_MODEL)
        for i, value in enumerate(rows["mean_iou_loss"]):
            axis.annotate(f"{value:.3f}", (max(value, 0), i), (5, 0), textcoords="offset points", va="center", color=baseline._INK, fontsize=9)
        axis.set_yticks(range(len(rows)), [f"{g.replace('_', ' ')} ({n})" for g, n in zip(rows["group"], rows["n_features"])])
        axis.set_title(titles[name], loc="left", color=baseline._INK, fontsize=10)
        axis.margins(x=0.1)
    axes[-1].set_xlabel("mean loss of per-fire IoU on held-out fires (number of features in brackets)", color=baseline._INK_2)
    baseline._save(figure, path, dpi=130)


def plot_error_map(fire: tuple, row: pd.Series, probabilities: np.ndarray, path: Path, cfg: Config) -> None:
    """Images before and after, dNBR, model probability, and the errors of the model and of the baseline."""
    spec, bands = cfg.alignment, cfg.imagery.figure_false_colour
    label, _ = dataset.read_labels(fire.fire_id, cfg)
    layers = dataset.read_features(fire.fire_id, [*(f"{role}_{b}" for role in (PRE, POST) for b in bands), "dnbr"], cfg)
    colour = np.moveaxis(layers[:6], 0, -1) * cfg.features.reflectance_scale / cfg.imagery.figure_false_colour_max
    colour = np.where(np.isnan(colour), 1, np.clip(colour, 0, 1))
    shown = np.full(label.shape, np.nan, dtype="float32")
    shown[label != IGNORE] = probabilities
    height, width = label.shape
    step = math.ceil(max(height, width) / spec.figure_max_pixels)
    cut = (slice(None, None, step), slice(None, None, step))
    left, bottom, right, top = imagery.fire_geobox(fire.geometry, cfg).boundingbox
    view = {"extent": (left, right, bottom, top), "interpolation": "nearest"}
    aspect = min(max(height / width, 0.4), 2.2)
    figure, axes = plt.subplots(2, 3, figsize=(16, 10.7 * aspect + 1.2), layout="constrained")
    axes = axes.ravel()
    axes[0].imshow(colour[cut][..., :3], **view)
    axes[1].imshow(colour[cut][..., 3:], **view)
    limit = spec.figure_dnbr_max
    drawn = axes[2].imshow(layers[6][cut], cmap=plt.get_cmap("PuOr_r").with_extremes(bad="black"), vmin=-limit, vmax=limit, **view)
    figure.colorbar(drawn, ax=axes[2], shrink=0.6, pad=0.01)
    drawn = axes[3].imshow(shown[cut], cmap=plt.get_cmap("Blues").with_extremes(bad="#8c8c8c"), vmin=0, vmax=1, **view)
    figure.colorbar(drawn, ax=axes[3], shrink=0.6, pad=0.01)
    classes = baseline._ERROR_CLASSES
    n = len(classes)
    palette = {"cmap": ListedColormap(list(classes.values())), "norm": BoundaryNorm(np.arange(n + 1) - 0.5, n)}
    axes[4].imshow(baseline.error_classes(label, shown, row["threshold"])[cut], **palette, **view)
    axes[5].imshow(baseline.error_classes(label, layers[6], row["baseline_threshold"])[cut], **palette, **view)
    titles = (
        f"pre {fire.pre_date}, SWIR false colour", f"post {fire.post_date}, SWIR false colour", "dNBR", "model probability of burnt",
        f"model errors at {row['threshold']:.2f}: IoU {row['iou']:.3f}", f"baseline errors at dNBR {row['baseline_threshold']:.2f}: IoU {row['baseline_iou']:.3f}",
    )  # fmt: skip
    outline = gpd.GeoSeries([fire.geometry.boundary], crs=cfg.area_crs)
    for axis, title, line in zip(axes, titles, ("cyan", "cyan", "black", "black", "black", "black")):
        outline.plot(ax=axis, color=line, linewidth=0.6)
        axis.set(xticks=[], yticks=[], xlabel="", ylabel="", xlim=(left, right), ylim=(bottom, top))
        axis.set_title(title, fontsize=10)
    handles = [Patch(facecolor=c, edgecolor="#666666", linewidth=0.5, label=name) for name, c in classes.items()]
    figure.legend(handles=handles, loc="outside lower center", ncols=n, frameon=False, fontsize=9)
    figure.suptitle(f"{fire.fire_id}  fold {row['fold']}  {row['candidate']}  precision {row['precision']:.3f}  recall {row['recall']:.3f}", fontsize=11)
    baseline._save(figure, path, dpi=80, pil_kwargs={"quality": 85})
