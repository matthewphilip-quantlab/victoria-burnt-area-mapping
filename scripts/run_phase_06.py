"""Phase 6 (per-pixel model): nested selection, held-out scores and the frozen model of PRD C10.

  python scripts/run_phase_06.py --step fold --fold 4         # one outer fold, with its time
  python scripts/run_phase_06.py --step run                   # every fold, the final model, tables and phase_06.json
  python scripts/run_phase_06.py --step evidence              # figures, 5x5 majority filter and error patches
  python scripts/run_phase_06.py --step check                 # investigate the high scores, high_iou_check.csv
  python scripts/run_phase_06.py --step repeat --fold 4       # one outer fold again from nothing, with its held-out fires scrambled
  python scripts/run_phase_06.py --step rebuild               # fit the frozen model again and compare the file
  python scripts/run_phase_06.py --junit-xml FILE [FILE ...]  # only add the pytest counts to the JSON

Every fit leaves its counts in data/interim/phase_06, so an interrupted run continues where it stopped. A saved result
is used only when the pixels, the settings and the library versions are the same. The test set is not used.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import time
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path

import joblib
import lightgbm
import numpy as np
import pandas as pd
import shapely
import sklearn
from sklearn.metrics import roc_auc_score

from victoria_burnt import baseline, dataset, imagery, model
from victoria_burnt.baseline import COUNTS, METRICS
from victoria_burnt.config import Config, load_config
from victoria_burnt.features import feature_names
from victoria_burnt.rasterise import IGNORE

# Raise this when the code changes what a fit or a score is, so that saved results are not reused.
RESULT_VERSION = 1
DECIMALS = {f"{p}{n}": d for p in ("", "baseline_") for n, d in {**dict.fromkeys(METRICS, 4), "difference_pct": 1, "label_ha": 2, "predicted_ha": 2, "difference_ha": 2}.items()}


def load_samples(fires, cfg: Config) -> list[model.Sample]:
    with ThreadPoolExecutor(4) as pool:
        return list(pool.map(lambda f: model.load_sample(f.fire_id, int(f.fold), cfg), fires.itertuples(index=False)))


class Fits:
    """Fits candidates once and keeps their counts. With ``save=False`` nothing is read from or written to disk."""

    def __init__(self, samples: list[model.Sample], cfg: Config, save: bool = True):
        self.samples, self.cfg, self.save, self.memory = samples, cfg, save, {}
        self.folder = cfg.paths.interim / "phase_06"
        self.seconds = {}
        if save:
            self.folder.mkdir(parents=True, exist_ok=True)
        versions = [RESULT_VERSION, sklearn.__version__, lightgbm.__version__, np.__version__]
        spec = [cfg.seed, cfg.model.threshold_min, cfg.model.threshold_max, cfg.model.threshold_step]
        self.base_key = [versions, spec, model.samples_hash(samples)]

    def key(self, *parts) -> str:
        return hashlib.sha256(json.dumps([self.base_key, *parts]).encode()).hexdigest()

    def stored(self, name: str, key: str):
        path = self.folder / f"{name}.joblib"
        if self.save and path.exists():
            found = joblib.load(path)
            if found["key"] == key:
                return found
        return None

    def store(self, name: str, content: dict) -> None:
        if self.save:
            part = self.folder / f"{name}.part"
            joblib.dump(content, part)
            part.rename(self.folder / f"{name}.joblib")

    def _names(self, candidate: int, left_out: frozenset[int]) -> tuple[str, str]:
        spec = self.cfg.model.candidates[candidate]
        return f"inner_{spec['name']}_without_{'_'.join(map(str, sorted(left_out)))}", self.key(spec, sorted(left_out))

    def fit(self, candidate: int, left_out: frozenset[int]):
        """Fit, and keep the inner counts of every fold that was left out."""
        spec = self.cfg.model.candidates[candidate]
        name, key = self._names(candidate, left_out)
        start = time.perf_counter()
        fitted = model.fit(spec, self.samples, left_out, self.cfg)
        fit_s = time.perf_counter() - start
        counts = {fold: model.inner_counts(fitted, self.samples, fold, self.cfg) for fold in left_out}
        self.memory[candidate, left_out] = counts
        self.seconds[candidate, left_out] = time.perf_counter() - start
        self.store(name, {"key": key, "counts": counts, "seconds": self.seconds[candidate, left_out]})
        print(f"  {name}: fit {fit_s:.1f} s, with scoring {self.seconds[candidate, left_out]:.1f} s", flush=True)
        return fitted

    def counts_of(self, candidate: int, left_out: frozenset[int], fold: int) -> dict[str, np.ndarray]:
        if (candidate, left_out) not in self.memory:
            found = self.stored(*self._names(candidate, left_out))
            if found is None:
                self.fit(candidate, left_out)
            else:
                self.memory[candidate, left_out], self.seconds[candidate, left_out] = found["counts"], found["seconds"]
        return self.memory[candidate, left_out][fold]


def choose(fits: Fits, outer: int | None, cfg: Config) -> tuple[np.ndarray, dict[str, model.Choice]]:
    curves = model.selection_curves(fits.samples, outer, fits.counts_of, cfg)
    return curves, {name: model.select(curves, allowed, cfg) for name, allowed in model.selections(cfg).items()}


def score_fire(fitted, fire: tuple, grid: np.ndarray, cfg: Config) -> tuple[np.ndarray, np.ndarray]:
    """Counts (threshold, 4) and probabilities of every valid pixel. Raises when a pixel of Phase 4 is missing."""
    label, features = model.read_pixels(fire.fire_id, cfg)
    valid = np.flatnonzero(label.ravel() != IGNORE)
    probabilities = np.concatenate([model.probability(fitted, model.take(features, part)) for part in np.array_split(valid, max(1, len(valid) // 1_000_000))])
    counts = baseline.confusion_counts(label.ravel()[valid], probabilities, grid)
    tp, fp, fn, tn = counts.T
    if (tp + fn != fire.burnt).any() or (fp + tn != fire.unburnt).any():
        raise ValueError(f"{fire.fire_id}: the counts differ from the valid pixels of Phase 4")
    return counts, probabilities


def run_fold(fits: Fits, fires, outer: int, cfg: Config) -> dict:
    """Select inside the other folds, refit, and score every valid pixel of the held-out fires."""
    start, grid = time.perf_counter(), model.thresholds(cfg)
    curves, chosen = choose(fits, outer, cfg)
    primary, results = chosen[model.ALL], {}
    held_out = [f for f in fires.itertuples(index=False) if f.fold == outer]
    for candidate in sorted({c.candidate for c in chosen.values()}):
        spec, is_primary = cfg.model.candidates[candidate], candidate == primary.candidate
        name = f"outer_{outer}_{spec['name']}"
        importance = [cfg.model.importance_pixels_per_fire, cfg.model.importance_repeats, cfg.model.importance_groups]
        key = fits.key(spec, outer, primary.threshold if is_primary else None, importance)
        found = fits.stored(name, key)
        if found is None:
            fitted = fits.fit(candidate, frozenset({outer}))
            found = {"key": key, "counts": {}, "importance": []}
            for fire in held_out:
                found["counts"][fire.fire_id], probabilities = score_fire(fitted, fire, grid, cfg)
                if is_primary and fits.save:
                    np.save(fits.folder / f"probability_{fire.fire_id}.npy", probabilities)
            if is_primary and fits.save:
                for sample in fits.samples:
                    if sample.fold == outer:
                        found["importance"] += model.permutation_importance(fitted, grid[primary.threshold], sample, cfg)
            fits.store(name, found)
        results[candidate] = found
    print(f"Fold {outer}: {time.perf_counter() - start:.0f} s", flush=True)
    return {"curves": curves, "chosen": chosen, "results": results}


# --- tables -----------------------------------------------------------------------------------


def with_scores(ids, counts: np.ndarray, cfg: Config) -> pd.DataFrame:
    return baseline.fire_scores(list(ids), counts, cfg)


def compare(table: pd.DataFrame, fires: pd.DataFrame, cfg: Config) -> dict:
    """Task 7: one row of comparison.csv. ``fires`` holds the unrounded baseline IoU and the fire groups."""
    iou, base = table["iou"].to_numpy(), fires["baseline_iou"].to_numpy()
    difference = iou - base
    review, traced = (fires["verdict"] == imagery.VERDICT_REVIEW).to_numpy(), fires["traced"].to_numpy()
    low, high = model.bootstrap_mean(difference, fires["group"].to_numpy(), cfg)
    pooled, without = baseline.pooled(table), baseline.pooled(table[~table["fire_id"].isin(cfg.baseline.pooled_without)])
    return {
        "mean_iou": iou.mean(), "median_iou": np.median(iou), "lowest_iou": iou.min(), "lowest_iou_fire": table["fire_id"][iou.argmin()],
        "mean_f1": table["f1"].mean(), "mean_precision": table["precision"].mean(), "mean_recall": table["recall"].mean(),
        "wins": int((difference > 0).sum()), "ties": int((difference == 0).sum()), "losses": int((difference < 0).sum()),
        "mean_iou_difference": difference.mean(), "difference_low": low, "difference_high": high,
        "mean_iou_without_traced": iou[~traced].mean(), "mean_iou_without_review": iou[~review].mean(), "mean_iou_review_only": iou[review].mean(),
        "median_abs_difference_pct": table["difference_pct"].abs().median(),
        "pooled_iou": pooled["iou"], "pooled_f1": pooled["f1"], "pooled_precision": pooled["precision"], "pooled_recall": pooled["recall"],
        "pooled_label_ha": pooled["label_ha"], "pooled_predicted_ha": pooled["predicted_ha"], "pooled_difference_ha": pooled["difference_ha"],
        "pooled_difference_pct": pooled["difference_pct"],
        "pooled_iou_without_dominant": without["iou"], "pooled_difference_pct_without_dominant": without["difference_pct"],
    }  # fmt: skip


def baseline_tables(fires, cfg: Config) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """Baseline and dNBR above 0.10 on the same pixels, from the Phase 5 counts, and the fires with groups and flags."""
    folder, ids = cfg.paths.reports / "phase_05", fires["fire_id"].tolist()
    held_out = pd.read_csv(folder / "fire_metrics.csv").set_index("fire_id").loc[ids]
    if not (held_out["fold"].to_numpy() == fires["fold"].to_numpy()).all():
        raise ValueError("Phase 5 used other folds")
    references = pd.read_csv(folder / "reference_metrics.csv").set_index("reference")
    low = references.loc[f"dnbr_above_{cfg.baseline.reference_thresholds[0]:.2f}"].set_index("fire_id").loc[ids]
    base, low = (with_scores(ids, t[COUNTS].to_numpy(), cfg) for t in (held_out, low))
    groups = pd.read_csv(cfg.paths.reports / "phase_04" / "folds.csv").set_index("fire_id")["group"]
    traced = pd.read_csv(folder / "high_iou_check.csv").set_index("fire_id")["traced_from_raster"]
    info = pd.DataFrame(fires[["fire_id", "fold", "verdict"]]).assign(
        group=groups[ids].to_numpy(), traced=traced[ids].to_numpy(), baseline_threshold=held_out["threshold"].to_numpy(), baseline_iou=base["iou"]
    )
    return base, low, info


def run(cfg: Config) -> dict:
    out = cfg.paths.reports / "phase_06"
    out.mkdir(exist_ok=True)
    fires, grid, names = dataset.load_phase_4_fires(cfg), model.thresholds(cfg), [c["name"] for c in cfg.model.candidates]
    ids, folds = fires["fire_id"].tolist(), range(1, cfg.folds.n_folds + 1)
    fits = Fits(load_samples(fires, cfg), cfg)
    outer = {fold: run_fold(fits, fires, fold, cfg) for fold in folds}

    # Final model: the same selection with all fires, refitted on all fires. Its score is not a validation score.
    curves, chosen = choose(fits, None, cfg)
    final = chosen[model.ALL]
    spec = cfg.model.candidates[final.candidate]
    fitted = model.fit(spec, fits.samples, frozenset(), cfg)
    path = model.save_model(fitted, cfg.paths.models / "phase_06_model")
    size_mb = path.stat().st_size / 1e6
    x = np.concatenate([s.inner_x for s in fits.samples])
    if not (model.probability(model.load_model(path), x) == model.probability(fitted, x)).all():
        raise ValueError("The saved model does not predict what the fitted model predicts")

    # Selection tables
    sets = {**{str(fold): outer[fold] for fold in folds}, "final": {"curves": curves, "chosen": chosen}}
    candidate_rows, curve_rows, fold_rows = [], [], []
    for label, result in sets.items():
        for i, name in enumerate(names):
            best = model.select(result["curves"], [i], cfg)
            candidate_rows.append({"selection_for": label, "candidate": name, "family": cfg.model.candidates[i]["family"], "threshold": grid[best.threshold],
                                   "inner_mean_iou": best.mean_iou, "selected": result["chosen"][model.ALL].candidate == i})  # fmt: skip
            curve_rows.append(pd.DataFrame({"selection_for": label, "candidate": name, "threshold": grid, "inner_mean_iou": result["curves"][i]}))
        for selection, choice in result["chosen"].items():
            fold_rows.append({"selection_for": label, "selection": selection, "candidate": names[choice.candidate], "threshold": grid[choice.threshold],
                              "at_edge_of_range": choice.threshold in (0, len(grid) - 1), "inner_mean_iou": choice.mean_iou})  # fmt: skip

    # Held-out counts of every fire, for each selection
    held_out, count_rows = {}, []
    for selection in model.selections(cfg):
        rows = []
        for fire in fires.itertuples(index=False):
            choice = outer[fire.fold]["chosen"][selection]
            counts = outer[fire.fold]["results"][choice.candidate]["counts"][fire.fire_id]
            count_rows.append(pd.DataFrame(counts, columns=COUNTS).assign(selection=selection, fire_id=fire.fire_id, candidate=names[choice.candidate], threshold=grid))
            rows.append((counts[choice.threshold], names[choice.candidate], grid[choice.threshold]))
        held_out[selection] = with_scores(ids, np.stack([r[0] for r in rows]), cfg).assign(candidate=[r[1] for r in rows], threshold=[r[2] for r in rows])
    base, low, info = baseline_tables(fires, cfg)
    primary = held_out[model.ALL]
    means = primary.assign(fold=info["fold"]).groupby("fold")["iou"].mean()
    for row in fold_rows:
        if row["selection_for"] != "final":
            table = held_out[row["selection"]]
            row["held_out_mean_iou"] = table.loc[info["fold"] == int(row["selection_for"]), "iou"].mean()

    fire_table = info.merge(primary, on="fire_id").assign(
        **{f"baseline_{c}": base[c] for c in ("f1", "precision", "recall", "predicted_ha", "difference_ha", "difference_pct")},
        iou_gain=primary["iou"] - base["iou"], iou_best_random_forest=held_out[model.FOREST]["iou"], iou_best_lightgbm=held_out[model.BOOSTING]["iou"],
    )  # fmt: skip
    fire_table = fire_table[["fire_id", "fold", "group", "verdict", "traced", "candidate", "threshold", *COUNTS, *METRICS, "label_ha", "predicted_ha", "difference_ha", "difference_pct",
                             "baseline_threshold", *[f"baseline_{m}" for m in METRICS], "baseline_predicted_ha", "baseline_difference_ha", "baseline_difference_pct",
                             "iou_gain", "iou_best_random_forest", "iou_best_lightgbm"]]  # fmt: skip
    methods = {"model": primary, "best_random_forest": held_out[model.FOREST], "best_lightgbm": held_out[model.BOOSTING], "dnbr_baseline": base, "dnbr_above_0.10": low}
    comparison = {name: compare(table, info, cfg) for name, table in methods.items()}

    importance = pd.DataFrame([row for fold in folds for row in outer[fold]["results"][outer[fold]["chosen"][model.ALL].candidate]["importance"]])
    summary = importance.groupby(["grouping", "group", "n_features"], sort=False).agg(
        mean_iou_loss=("iou_loss", "mean"), median_iou_loss=("iou_loss", "median"), n_fires_with_a_loss=("iou_loss", lambda v: int((v > 0).sum()))
    ).reset_index()  # fmt: skip
    per_fold = importance.assign(fold=importance["fire_id"].map(info.set_index("fire_id")["fold"])).pivot_table(index=["grouping", "group"], columns="fold", values="iou_loss")
    for fold in folds:
        summary[f"mean_iou_loss_fold_{fold}"] = per_fold.loc[list(zip(summary["grouping"], summary["group"])), fold].to_numpy()

    pd.DataFrame(candidate_rows).round(6).to_csv(out / "candidate_scores.csv", index=False)
    pd.concat(curve_rows).round(6).to_csv(out / "inner_threshold_curves.csv", index=False)
    pd.DataFrame(fold_rows).round(6).to_csv(out / "fold_selection.csv", index=False)
    pd.concat(count_rows)[["selection", "fire_id", "candidate", "threshold", *COUNTS]].to_csv(out / "threshold_counts.csv", index=False)
    fire_table.round({**DECIMALS, "iou_gain": 6, "iou_best_random_forest": 4, "iou_best_lightgbm": 4}).to_csv(out / "fire_metrics.csv", index=False)
    pd.DataFrame([{"method": n, **row} for n, row in comparison.items()]).round(4).to_csv(out / "comparison.csv", index=False)
    summary.round(5).to_csv(out / "feature_importance.csv", index=False)

    row, targets = comparison["model"], cfg.model.targets
    gain, high = fire_table["iou_gain"], fire_table["iou"] > cfg.baseline.suspicious_iou
    clean = lambda d: {k: round(float(v), 4) if isinstance(v, (float, np.floating)) else v for k, v in d.items()}  # noqa: E731
    fit_seconds = sum(fits.seconds.values())
    return {
        "phase": 6,
        "generated_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "area_crs": cfg.area_crs,
        "hectares_cover": "valid pixels only (label 0 or 1), 0.04 ha per pixel",
        "n_fires": len(ids), "n_valid_pixels": int(primary[COUNTS].to_numpy().sum()), "n_features": len(feature_names(cfg)),
        "n_training_pixels": {"per_fire": int(len(fits.samples[0].train_y)), "all_fires": int(sum(len(s.train_y) for s in fits.samples))},
        "candidates": cfg.model.candidates,
        "fit_and_inner_scoring_minutes": round(fit_seconds / 60, 1),
        "fold_selection": {r["selection_for"]: {"candidate": r["candidate"], "threshold": r["threshold"]} for r in fold_rows if r["selection"] == model.ALL and r["selection_for"] != "final"},
        "n_thresholds_at_edge_of_range": sum(r["at_edge_of_range"] for r in fold_rows),
        "validation": {**clean(row), "mean_iou_by_fold": {str(k): round(v, 4) for k, v in means.items()}},
        "comparison": {name: clean(values) for name, values in comparison.items() if name != "model"},
        "success_targets": {
            "mean_iou": {"target": f"above {targets.mean_iou_above}", "value": round(row["mean_iou"], 4), "met": bool(row["mean_iou"] > targets.mean_iou_above)},
            "wins": {"target": f"at least {targets.min_wins} of {len(ids)}", "value": row["wins"], "met": row["wins"] >= targets.min_wins},
            "primary_target_met": bool(row["mean_iou"] > targets.mean_iou_above and row["wins"] >= targets.min_wins),
            "pooled_iou_secondary": {"target": f"above {targets.pooled_iou_above}", "value": row["pooled_iou"], "met": bool(row["pooled_iou"] > targets.pooled_iou_above)},
        },
        "suspicious_fires": fire_table.loc[high & ~fire_table["traced"] & (gain > cfg.model.suspicious_gain), "fire_id"].tolist(),
        "fires_above_suspicious_iou": fire_table.loc[high, "fire_id"].tolist(),
        "frozen_model_for_phase_8": {
            "candidate": spec["name"], "family": spec["family"], "params": spec["params"], "threshold": grid[final.threshold],
            "rule": "a valid pixel is burnt when the predicted probability is above the threshold", "features": feature_names(cfg), "seed": cfg.seed,
            "trained_on_n_fires": len(ids), "file": str(path.relative_to(cfg.repo_root)), "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
            "size_mb": round(size_mb, 2), "committed": size_mb <= cfg.model.max_committed_mb,
            "versions": {"scikit-learn": sklearn.__version__, "lightgbm": lightgbm.__version__, "numpy": np.__version__},
            "selection_mean_iou": round(final.mean_iou, 4), "note": "selection_mean_iou is not a validation score",
        },
    }  # fmt: skip


# --- evidence, figures and checks -------------------------------------------------------------


def evidence(cfg: Config) -> dict:
    """Error maps, the majority filter and the size of error patches, from the saved held-out probabilities."""
    out, figures = cfg.paths.reports / "phase_06", cfg.paths.figures / "phase_06"
    fires, folder = dataset.load_phase_4_fires(cfg), cfg.paths.interim / "phase_06"
    _, _, info = baseline_tables(fires, cfg)
    table = pd.read_csv(out / "fire_metrics.csv").set_index("fire_id")
    patch_rows = []

    def one(fire):
        label, _ = dataset.read_labels(fire.fire_id, cfg)
        valid, burnt = label != IGNORE, np.zeros(label.shape, dtype=bool)
        burnt[valid] = np.load(folder / f"probability_{fire.fire_id}.npy") > np.float32(table.loc[fire.fire_id, "threshold"])
        counts = model.grid_counts(label, burnt)
        if (counts != table.loc[fire.fire_id, COUNTS].to_numpy(dtype=int)).any():
            raise ValueError(f"{fire.fire_id}: the saved probabilities do not give the saved counts")
        return model.grid_counts(label, model.majority_filter(burnt, valid, cfg.model.majority_window)), model.error_patches(label, burnt, cfg)

    with ThreadPoolExecutor(3) as pool:
        results = list(pool.map(one, fires.itertuples(index=False)))
    for fire, (_, patches) in zip(fires.itertuples(index=False), results):
        patch_rows += [{"fire_id": fire.fire_id, "iou": table.loc[fire.fire_id, "iou"], **p} for p in patches]
    filtered = with_scores(fires["fire_id"], np.stack([r[0] for r in results]), cfg)
    patches = pd.DataFrame(patch_rows)
    patches.round(4).to_csv(out / "error_patches.csv", index=False)
    unfiltered = with_scores(fires["fire_id"], table.loc[fires["fire_id"], COUNTS].to_numpy(), cfg)
    change = filtered["iou"] - unfiltered["iou"]
    pd.DataFrame({"fire_id": fires["fire_id"], "iou": unfiltered["iou"], "iou_filtered": filtered["iou"], "change": change, **{f"{c}_filtered": filtered[c] for c in COUNTS}}).round(6).to_csv(
        out / "majority_filter.csv", index=False
    )

    total = patches[["fp_pixels", "fn_pixels"]].to_numpy().sum()
    share = patches.assign(errors=patches["fp_pixels"] + patches["fn_pixels"])
    share["share"] = share["errors"] / share.groupby("fire_id")["errors"].transform("sum")
    classes = [
        {
            "min_ha": low, "max_ha": None if np.isinf(high) else high, "error_pixels": int(rows["errors"].sum()), "pct_of_all_errors": round(100 * rows["errors"].sum() / total, 1),
            "mean_pct_of_errors_per_fire": round(100 * float(rows["share"].mean()), 1), "n_patches": int(rows[["fp_patches", "fn_patches"]].to_numpy().sum()),
            "mean_iou_if_fixed": round(float(rows["iou_if_fixed"].mean()), 4),
        }
        for (low, high), rows in share.groupby(["min_ha", "max_ha"], sort=True)
    ]  # fmt: skip

    baseline_review = json.loads((cfg.paths.metrics / "phase_05.json").read_text())["error_review"]
    exact = info.set_index("fire_id").join(unfiltered.set_index("fire_id")["iou"])
    groups = {
        "lowest_iou": exact["iou"].nsmallest(cfg.model.n_error_fires).index.tolist(),
        "largest_loss_against_baseline": (exact["iou"] - exact["baseline_iou"]).nsmallest(cfg.model.n_error_fires).index.tolist(),
        "phase_5_error_review": sorted({*baseline_review["lowest_iou"], *baseline_review["low_dnbr_difference"]}),
    }
    model.plot_comparison(table.reset_index(), figures / "model_against_baseline.png")
    model.plot_importance(pd.read_csv(out / "feature_importance.csv"), figures / "feature_importance.png")
    shown = {fire_id for members in groups.values() for fire_id in members}
    for fire in fires[fires["fire_id"].isin(shown)].itertuples(index=False):
        model.plot_error_map(fire, table.loc[fire.fire_id], np.load(folder / f"probability_{fire.fire_id}.npy"), figures / f"errors_{fire.fire_id}.jpg", cfg)
    filter_row = compare(filtered, info, cfg)
    return {
        "error_review": groups,
        "unet_evidence": {
            "majority_filter": {
                "window_pixels": cfg.model.majority_window, "mean_iou": round(filter_row["mean_iou"], 4), "mean_iou_change": round(float(change.mean()), 4),
                "largest_gain": round(float(change.max()), 4), "largest_loss": round(float(change.min()), 4),
                "n_fires_better": int((change > 0).sum()), "n_fires_worse": int((change < 0).sum()), "wins_against_baseline": filter_row["wins"],
                "pooled_iou": filter_row["pooled_iou"], "pooled_difference_pct": filter_row["pooled_difference_pct"],
            },
            "error_patches": classes,
        },
    }  # fmt: skip


def check(cfg: Config) -> dict:
    """Investigate every score, so that the suspicious ones can be compared with the rest. Nothing is chosen here."""
    out = cfg.paths.reports / "phase_06"
    fires = dataset.load_phase_4_fires(cfg)
    samples = load_samples(fires, cfg)
    table = pd.read_csv(out / "fire_metrics.csv").set_index("fire_id")
    by_name, rows = {c["name"]: c for c in cfg.model.candidates}, []
    before = model.importance_groups(cfg)["image"][imagery.PRE]  # the features of the image before the fire
    blind = [replace(s, train_x=s.train_x[:, before], inner_x=s.inner_x[:, before]) for s in samples]
    for fold in range(1, cfg.folds.n_folds + 1):
        held_out = [(f, s, b) for f, s, b in zip(fires.itertuples(index=False), samples, blind) if f.fold == fold]
        spec = by_name[table.loc[held_out[0][0].fire_id, "candidate"]]
        fitted, blind_fit = (model.fit(spec, part, frozenset({fold}), cfg) for part in (samples, blind))
        for fire, sample, hidden in held_out:
            row = model.check_fire(fire, fitted, table.loc[fire.fire_id, "threshold"], sample, cfg)
            for name, one, part in (("auc_model", fitted, sample), ("auc_only_image_before_fire", blind_fit, hidden)):
                row[name] = float(roc_auc_score(part.inner_y, model.probability(one, part.inner_x)))
            rows.append(row)
    checks = pd.DataFrame(rows).set_index("fire_id").loc[table.index]
    counts = pd.read_csv(cfg.paths.reports / "phase_05" / "threshold_counts.csv")
    counts["iou"] = counts["tp"] / (counts["tp"] + counts["fp"] + counts["fn"])
    best = counts.loc[counts.groupby("fire_id")["iou"].idxmax()].set_index("fire_id").loc[table.index]
    metrics = json.loads((cfg.paths.metrics / "phase_06.json").read_text())
    exact = table["tp"] / (table["tp"] + table["fp"] + table["fn"])
    result = pd.DataFrame({
        "investigate": table.index.isin(metrics["suspicious_fires"]), "traced": table["traced"], "iou": exact, "baseline_iou": table["baseline_iou"],
        "baseline_fp": counts.set_index(["fire_id", "threshold"]).loc[list(zip(table.index, table["baseline_threshold"])), "fp"].to_numpy(), "model_fp": table["fp"],
        "baseline_fn": counts.set_index(["fire_id", "threshold"]).loc[list(zip(table.index, table["baseline_threshold"])), "fn"].to_numpy(), "model_fn": table["fn"],
        "best_dnbr_threshold": best["threshold"], "best_dnbr_threshold_iou": best["iou"],
    }, index=table.index).join(checks)  # fmt: skip
    result.round(4).sort_values("iou", ascending=False).reset_index().to_csv(out / "high_iou_check.csv", index=False)
    boxes, folds = shapely.box(*fires.bounds.to_numpy().T), fires["fold"].to_numpy()
    apart = shapely.distance(boxes[:, None], boxes[None, :])[folds[:, None] != folds[None, :]]
    return {
        "largest_recount_difference": round(float((exact - checks["recount_iou"]).abs().max()), 6),
        "mean_iou_with_grey_zone": round(float(checks["iou_with_grey_zone"].mean()), 4),
        "mean_auc_model": round(float(checks["auc_model"].mean()), 4),
        "mean_auc_only_image_before_fire": round(float(checks["auc_only_image_before_fire"].mean()), 4),
        "mean_iou_best_dnbr_threshold_per_fire": round(float(best["iou"].mean()), 4),
        "mean_iou_best_single_feature_per_fire": round(float(checks["best_single_feature_iou"].mean()), 4),
        "smallest_distance_between_folds_km": round(float(apart.min()) / 1000, 1),
        "note": "the two best-per-fire rules are chosen with the labels of the same fire, so they are not validation scores",
    }  # fmt: skip


def repeat(fold: int, cfg: Config) -> dict:
    """Run one outer fold again without saved results, after replacing the held-out fires' samples with nonsense.

    Selection and training must not notice, and the counts must equal the saved ones exactly.
    """
    fires, rng = dataset.load_phase_4_fires(cfg), np.random.default_rng(cfg.seed)
    samples = [
        s if s.fold != fold else replace(s, train_x=rng.normal(size=s.train_x.shape).astype("float32"), train_y=1 - s.train_y,
                                         inner_x=rng.normal(size=s.inner_x.shape).astype("float32"), inner_y=1 - s.inner_y)
        for s in load_samples(fires, cfg)
    ]  # fmt: skip
    result = run_fold(Fits(samples, cfg, save=False), fires, fold, cfg)
    saved = pd.read_csv(cfg.paths.reports / "phase_06" / "threshold_counts.csv")
    saved = saved[saved["fire_id"].isin(fires.loc[fires["fold"] == fold, "fire_id"])]
    choices = pd.read_csv(cfg.paths.reports / "phase_06" / "fold_selection.csv", dtype={"selection_for": str}).set_index(["selection_for", "selection"])
    grid, same_counts, same_choice = model.thresholds(cfg), True, True
    for selection, choice in result["chosen"].items():
        row = choices.loc[(str(fold), selection)]
        same_choice &= bool(row["candidate"] == cfg.model.candidates[choice.candidate]["name"] and row["threshold"] == grid[choice.threshold])
        for fire_id, counts in result["results"][choice.candidate]["counts"].items():
            rows = saved[(saved["selection"] == selection) & (saved["fire_id"] == fire_id)]
            same_counts &= bool((rows[COUNTS].to_numpy() == counts).all())
    return {"fold": fold, "held_out_samples_replaced_with_noise_and_flipped_labels": True, "same_candidates_and_thresholds": same_choice, "same_counts_at_every_threshold": same_counts}


def rebuild(cfg: Config) -> dict:
    """Fit the frozen model again from the config and the datasets, and compare the file with the saved one."""
    frozen = json.loads((cfg.paths.metrics / "phase_06.json").read_text())["frozen_model_for_phase_8"]
    spec = next(c for c in cfg.model.candidates if c["name"] == frozen["candidate"])
    fitted = model.fit(spec, load_samples(dataset.load_phase_4_fires(cfg), cfg), frozenset(), cfg)
    path = model.save_model(fitted, cfg.paths.interim / "phase_06" / "rebuilt_model")
    return {"same_sha256": hashlib.sha256(path.read_bytes()).hexdigest() == frozen["sha256"]}


def pytest_counts(junit_files: list[Path]) -> dict:
    suites = [suite for path in junit_files for suite in ET.parse(path).getroot().iter("testsuite")]
    count = lambda *names: sum(int(suite.get(name)) for suite in suites for name in names)  # noqa: E731
    total, failed, skipped = count("tests"), count("failures", "errors"), count("skipped")
    return {"total": total, "passed": total - failed - skipped, "failed": failed, "skipped": skipped}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--step", choices=["fold", "run", "evidence", "check", "repeat", "rebuild"])
    parser.add_argument("--fold", type=int, help="for the steps fold and repeat")
    parser.add_argument("--junit-xml", type=Path, nargs="+", help="one or more files; the counts are added up")
    args = parser.parse_args()
    if not args.step and not args.junit_xml:
        parser.error("give --step or --junit-xml")
    if (args.step in ("fold", "repeat")) != (args.fold is not None):
        parser.error("--fold goes with the steps fold and repeat")
    cfg = load_config()
    target = cfg.paths.metrics / "phase_06.json"
    if args.step == "fold":
        start = time.perf_counter()
        fires = dataset.load_phase_4_fires(cfg)
        fits = Fits(load_samples(fires, cfg), cfg)
        print(f"Samples: {time.perf_counter() - start:.0f} s", flush=True)
        run_fold(fits, fires, args.fold, cfg)
        print(f"Fits: {sum(fits.seconds.values()):.0f} s. Whole step: {time.perf_counter() - start:.0f} s")
        return
    metrics = json.loads(target.read_text()) if target.exists() else {}
    if args.step == "run":
        metrics = run(cfg)
    if args.step == "evidence":
        metrics |= evidence(cfg)
    if args.step == "check":
        metrics["high_iou_check"] = check(cfg)
    if args.step == "repeat":
        metrics["repeat_check"] = repeat(args.fold, cfg)
    if args.step == "rebuild":
        metrics["rebuild_check"] = rebuild(cfg)
    if args.junit_xml:
        metrics["pytest"] = pytest_counts(args.junit_xml)
    target.write_text(json.dumps(metrics, indent=2, allow_nan=False) + "\n")
    print(f"Wrote {target.relative_to(cfg.repo_root)}")


if __name__ == "__main__":
    main()
