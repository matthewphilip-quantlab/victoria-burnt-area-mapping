"""Phase 5 (dNBR baseline): tune, validate and freeze the dNBR threshold of PRD C9.

  python scripts/run_phase_05.py --step baseline              # tables, figures and reports/metrics/phase_05.json
  python scripts/run_phase_05.py --step check                 # investigate the high scores, high_iou_check.csv
  python scripts/run_phase_05.py --junit-xml FILE [FILE ...]  # only add the pytest counts to the JSON

Reads the Phase 4 datasets and folds and changes neither. The test set is not used.
"""

from __future__ import annotations

import argparse
import json
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

from victoria_burnt import baseline, dataset, imagery
from victoria_burnt.baseline import COUNTS, EVERYTHING_BURNT
from victoria_burnt.config import Config, load_config
from victoria_burnt.download import read_provenance
from victoria_burnt.labels import load_labels

DECIMALS = {**{name: 4 for name in baseline.METRICS}, "difference_pct": 1, **{f"{n}_ha": 2 for n in ("label", "predicted", "difference")}}


def load_fires(cfg: Config):
    """The Phase 4 fires with fold and verdict. Raises when a saved dataset is not the one Phase 4 describes."""
    fires = dataset.load_training_fires(cfg)
    source = read_provenance(cfg, cfg.sources.fire_history)["sha256"]
    stale = [f.fire_id for f in fires.itertuples(index=False) if not dataset.is_finished(f, dataset.signature(f, source, cfg), cfg)]
    if stale:
        raise ValueError(f"Datasets are missing or out of date, run scripts/run_phase_04.py: {stale}")
    phase_4 = cfg.paths.reports / "phase_04"
    for name, columns in (("folds", ["fold"]), ("alignment_check", ["verdict"]), ("dnbr_medians", ["low_difference"]), ("dataset_summary", ["burnt", "unburnt"])):
        table = pd.read_csv(phase_4 / f"{name}.csv")[["fire_id", *columns]]
        if sorted(table["fire_id"]) != fires["fire_id"].tolist():
            raise ValueError(f"{name}.csv does not list the training fires")
        fires = fires.merge(table, on="fire_id", validate="one_to_one")
    return fires


def count_fires(fires, grid: np.ndarray, cfg: Config) -> np.ndarray:
    """Counts of every fire over ``grid``. Raises when they do not add up to the valid pixels of Phase 4."""
    counts = []
    for fire in fires.itertuples(index=False):
        label, _ = dataset.read_labels(fire.fire_id, cfg)
        counts.append(baseline.confusion_counts(label, dataset.read_features(fire.fire_id, ["dnbr"], cfg)[0], grid))
        tp, fp, fn, tn = counts[-1].T
        if (tp + fn != fire.burnt).any() or (fp + tn != fire.unburnt).any():
            raise ValueError(f"{fire.fire_id}: the counts differ from the valid pixels of Phase 4")
    return np.stack(counts)


def references(ids: list[str], counts: np.ndarray, grid: np.ndarray, cfg: Config) -> dict[str, pd.DataFrame]:
    out = {f"dnbr_above_{value:.2f}": counts[:, np.flatnonzero(grid == value).item()] for value in cfg.baseline.reference_thresholds}
    out[EVERYTHING_BURNT] = baseline.everything_burnt(counts[:, 0])
    return {name: baseline.fire_scores(ids, chosen, cfg) for name, chosen in out.items()}


def run(cfg: Config) -> dict:
    out, figures = cfg.paths.reports / "phase_05", cfg.paths.figures / "phase_05"
    out.mkdir(exist_ok=True)
    fires, grid = load_fires(cfg), baseline.thresholds(cfg)
    ids, folds, review = fires["fire_id"].tolist(), fires["fold"].to_numpy(), fires["verdict"] == imagery.VERDICT_REVIEW
    counts = count_fires(fires, grid, cfg)

    # Validation: every fire is scored with the threshold of the folds it is not in.
    chosen = baseline.cross_validate(counts, folds, grid, cfg)
    index = np.array([chosen[fold] for fold in folds])
    held_out = baseline.fire_scores(ids, counts[np.arange(len(ids)), index], cfg)
    held_out.insert(1, "fold", folds)
    held_out.insert(2, "threshold", grid[index])
    held_out.insert(3, "verdict", fires["verdict"])

    # Final threshold: all fires. Its score on the same fires is not a validation score.
    final = baseline.best_threshold(counts, grid, cfg)
    refs = references(ids, counts, grid, cfg)

    iou = baseline.scores(counts)["iou"]
    curve = pd.DataFrame({"threshold": grid, "mean_iou_all_fires": iou.mean(axis=0)})
    for fold in chosen:
        curve[f"mean_iou_without_fold_{fold}"] = iou[folds != fold].mean(axis=0)
    per_fold = pd.DataFrame(
        [
            {
                "fold": fold, "threshold": grid[i], "n_tuning_fires": int((folds != fold).sum()), "n_held_out_fires": int((folds == fold).sum()),
                "tuning_mean_iou": iou[folds != fold, i].mean(), "held_out_mean_iou": iou[folds == fold, i].mean(),
            }
            for fold, i in chosen.items()
        ]
    )  # fmt: skip
    all_counts = pd.DataFrame(counts.reshape(-1, len(COUNTS)), columns=COUNTS)
    all_counts.insert(0, "fire_id", np.repeat(ids, len(grid)))
    all_counts.insert(1, "threshold", np.tile(grid, len(ids)))

    curve.round(6).to_csv(out / "threshold_curve.csv", index=False)
    per_fold.round(4).to_csv(out / "fold_thresholds.csv", index=False)
    held_out.round(DECIMALS).to_csv(out / "fire_metrics.csv", index=False)
    pd.concat([t.assign(reference=n) for n, t in refs.items()])[["reference", *refs[EVERYTHING_BURNT].columns]].round(DECIMALS).to_csv(
        out / "reference_metrics.csv", index=False
    )
    all_counts.to_csv(out / "threshold_counts.csv", index=False)

    lowest = held_out.nsmallest(cfg.baseline.n_lowest_iou, "iou")["fire_id"].tolist()
    low_dnbr = fires.loc[fires["low_difference"], "fire_id"].tolist()
    baseline.plot_threshold_curve(curve, {fold: grid[i] for fold, i in chosen.items()}, grid[final], figures / "threshold_curve.png", cfg)
    baseline.plot_fire_iou(held_out, refs[EVERYTHING_BURNT], set(fires.loc[review, "fire_id"]), figures / "fire_iou.png")
    rows = held_out.set_index("fire_id")
    for fire in fires[fires["fire_id"].isin([*lowest, *low_dnbr])].itertuples(index=False):
        baseline.plot_error_map(fire, rows.loc[fire.fire_id], figures / f"errors_{fire.fire_id}.jpg", cfg)

    dominant = held_out["fire_id"].isin(cfg.baseline.pooled_without)
    without = lambda table: baseline.pooled(table[~table["fire_id"].isin(cfg.baseline.pooled_without)])  # noqa: E731
    values = [grid[i] for i in chosen.values()]
    return {
        "phase": 5,
        "generated_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "area_crs": cfg.area_crs,
        "hectares_cover": "valid pixels only (label 0 or 1), 0.04 ha per pixel",
        "n_fires": len(ids),
        "n_valid_pixels": int(counts[:, 0].sum()),
        "search": {"min": grid[0], "max": grid[-1], "step": cfg.baseline.threshold_step, "n_thresholds": len(grid)},
        "fold_thresholds": {
            "by_fold": {str(fold): grid[i] for fold, i in chosen.items()},
            "min": min(values), "max": max(values), "range": round(max(values) - min(values), 2), "std": round(float(np.std(values, ddof=1)), 4),
        },
        "validation": {
            **baseline.summarise(held_out, cfg),
            "mean_iou_by_fold": {str(row.fold): round(row.held_out_mean_iou, 4) for row in per_fold.itertuples()},
            "pooled_without_dominant_fire": {"left_out": held_out.loc[dominant, "fire_id"].tolist(), **baseline.pooled(held_out[~dominant])},
            "mean_iou_without_review_fires": round(float(held_out.loc[~review, "iou"].mean()), 4),
            "mean_iou_review_fires_only": round(float(held_out.loc[review, "iou"].mean()), 4),
            "n_review_fires": int(review.sum()),
            "fires_above_suspicious_iou": held_out.loc[held_out["iou"] > cfg.baseline.suspicious_iou, "fire_id"].tolist(),
        },
        "references": {
            name: {
                **baseline.summarise(table, cfg), "pooled_without_dominant_fire": without(table),
                "mean_iou_without_review_fires": round(float(table.loc[~review, "iou"].mean()), 4),
                "n_fires_where_baseline_iou_is_higher": int((held_out["iou"] > table["iou"]).sum()),
                "fires_where_baseline_iou_is_not_higher": table.loc[held_out["iou"] <= table["iou"], "fire_id"].tolist(),
            }
            for name, table in refs.items()
        },
        "frozen_baseline_for_phase_8": {
            "rule": "a valid pixel is burnt when dNBR is above the threshold",
            "threshold": grid[final], "tuned_on_n_fires": len(ids),
            "tuning_mean_iou": round(float(iou[:, final].mean()), 4), "note": "tuning_mean_iou is not a validation score",
        },
        "error_review": {"lowest_iou": lowest, "low_dnbr_difference": low_dnbr},
    }  # fmt: skip


def check(cfg: Config) -> dict:
    """Investigate every score, so that the high ones can be compared with the rest."""
    out, fires = cfg.paths.reports / "phase_05", dataset.load_training_fires(cfg)
    held_out = pd.read_csv(out / "fire_metrics.csv").set_index("fire_id")
    threshold = held_out["threshold"]
    table = pd.DataFrame([baseline.check_fire(fire, threshold[fire.fire_id], cfg) for fire in fires.itertuples(index=False)])

    records, column = load_labels(cfg).records, cfg.baseline.label_method_column  # test and leakage records are already removed
    records = records[records["event_id"].isin(table["fire_id"]) & (records[cfg.labels.columns.fire_type] == cfg.labels.bushfire_type)]
    method = records.groupby("event_id")[column].agg(lambda values: "; ".join(sorted(set(values.dropna()))) or "not recorded")
    table.insert(1, "iou", held_out["iou"].reindex(table["fire_id"]).to_numpy())
    table["traced_from_raster"] = table["edges_on_grid_pct"] >= cfg.baseline.traced_min_share_pct
    table["label_method"] = method.reindex(table["fire_id"]).to_numpy()
    table.sort_values("iou", ascending=False).to_csv(out / "high_iou_check.csv", index=False)

    high, traced = table["iou"] > cfg.baseline.suspicious_iou, table["traced_from_raster"]
    return {
        "largest_recount_difference": round(float((table["iou"] - table["recount_iou"]).abs().max()), 4),
        "n_above_suspicious_iou": int(high.sum()), "traced_ids": table.loc[traced, "fire_id"].tolist(),
        "n_above_suspicious_iou_not_traced": int((high & ~traced).sum()),
        "mean_iou_without_traced_fires": round(float(table.loc[~traced, "iou"].mean()), 4), "n_fires_without_traced_fires": int((~traced).sum()),
        "mean_iou_with_grey_zone": round(float(table["iou_with_grey_zone"].mean()), 4),
    }  # fmt: skip


def pytest_counts(junit_files: list[Path]) -> dict:
    suites = [suite for path in junit_files for suite in ET.parse(path).getroot().iter("testsuite")]
    count = lambda *names: sum(int(suite.get(name)) for suite in suites for name in names)  # noqa: E731
    total, failed, skipped = count("tests"), count("failures", "errors"), count("skipped")
    return {"total": total, "passed": total - failed - skipped, "failed": failed, "skipped": skipped}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--step", choices=["baseline", "check"])
    parser.add_argument("--junit-xml", type=Path, nargs="+", help="one or more files; the counts are added up")
    args = parser.parse_args()
    if not args.step and not args.junit_xml:
        parser.error("give --step or --junit-xml")
    cfg = load_config()
    target = cfg.paths.metrics / "phase_05.json"
    metrics = run(cfg) if args.step == "baseline" else json.loads(target.read_text())
    if args.step == "check":
        metrics["high_iou_check"] = check(cfg)
    if args.junit_xml:
        metrics["pytest"] = pytest_counts(args.junit_xml)
    target.write_text(json.dumps(metrics, indent=2, allow_nan=False) + "\n")
    print(f"Wrote {target.relative_to(cfg.repo_root)}")


if __name__ == "__main__":
    main()
