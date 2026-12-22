"""Phase 4 (features and label rasterisation): datasets, folds, tables, figures and metrics.

  python scripts/run_phase_04.py --step build       # datasets, folds.csv, the tables in TABLES, figures
  # inspect reports/figures/phase_04/ and record each fire in reports/phase_04/alignment_check.csv
  python scripts/run_phase_04.py --step finalise    # check everything and write reports/metrics/phase_04.json
  python scripts/run_phase_04.py --junit-xml FILE [FILE ...]   # only add the pytest counts to the JSON

"build" can be stopped and rerun: a finished fire is skipped while its inputs and parameters are unchanged.
"""

from __future__ import annotations

import argparse
import json
import time
import xml.etree.ElementTree as ET
from concurrent.futures import ProcessPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

from victoria_burnt import dataset, imagery
from victoria_burnt.areas import load_test_aoi
from victoria_burnt.config import Config, load_config
from victoria_burnt.download import read_provenance
from victoria_burnt.features import feature_names
from victoria_burnt.folds import assign_folds
from victoria_burnt.labels import other_burnt_masks
from victoria_burnt.rasterise import REASONS

ALIGNMENT_COLUMNS = ["fire_id", "verdict", "reason"]
TABLES = ("dataset_summary", "dnbr_medians", "label_slits", "residual_cloud")
VERDICTS = {imagery.VERDICT_PASS, imagery.VERDICT_REVIEW}


def phase_dir(cfg: Config) -> Path:
    path = cfg.paths.reports / "phase_04"
    path.mkdir(exist_ok=True)
    return path


def fold_table(fires, cfg: Config) -> pd.DataFrame:
    table = assign_folds(fires, cfg).merge(fires[["fire_id", "season", "area_ha", "lga"]], on="fire_id", validate="one_to_one")
    return table.assign(area_ha=table["area_ha"].round(1)).sort_values("fire_id", ignore_index=True)


def describe(fires, cfg: Config) -> dict[str, list[dict]]:
    """Draw the figures of these fires and return their table rows, all from the saved datasets."""
    rows = {name: [] for name in TABLES}
    for fire in fires.itertuples(index=False):
        dataset.plot_alignment(fire, cfg.paths.figures / "phase_04" / f"{fire.fire_id}.jpg", cfg)
        rows["dataset_summary"].append(dataset.summarise(fire, cfg))
        rows["dnbr_medians"].append(dataset.dnbr_medians(fire.fire_id, cfg))
        rows["label_slits"].append(dataset.slit_effect(fire, cfg))
        rows["residual_cloud"] += dataset.residual_cloud(fire, cfg)
    return rows


def build(cfg: Config) -> None:
    out, fires, aoi = phase_dir(cfg), dataset.load_training_fires(cfg), load_test_aoi(cfg)
    fold_table(fires, cfg).to_csv(out / "folds.csv", index=False)

    source = read_provenance(cfg, cfg.sources.fire_history)["sha256"]
    rows = list(fires.itertuples(index=False))
    tags = {fire.fire_id: dataset.signature(fire, source, cfg) for fire in rows}
    todo = [fire for fire in rows if not dataset.is_finished(fire, tags[fire.fire_id], cfg)]
    print(f"{len(rows) - len(todo)} fires are finished, {len(todo)} to build", flush=True)
    if todo:
        masks = other_burnt_masks([dataset.ignore_request(fire, cfg) for fire in todo], cfg)
        for fire in todo:
            start = time.time()
            dataset.build(fire, masks[fire.fire_id], aoi, tags[fire.fire_id], cfg)
            print(f"dataset {fire.fire_id}: {time.time() - start:.1f} s", flush=True)

    n = cfg.labels.workers
    with ProcessPoolExecutor(n) as pool:  # processes, not threads: matplotlib is not thread-safe
        parts = list(pool.map(describe, [fires.iloc[i::n] for i in range(n)], [cfg] * n))
    for name in TABLES:
        table = pd.DataFrame([row for part in parts for row in part[name]])
        table.sort_values("fire_id").to_csv(out / f"{name}.csv", index=False)
    print(f"Wrote the tables and {len(rows)} figures. Next: inspect every figure and fill in alignment_check.csv")


def read_alignment(cfg: Config, fire_ids: list[str]) -> pd.DataFrame:
    """Verdicts recorded by eye, one row per fire. This file is written by hand."""
    table = pd.read_csv(phase_dir(cfg) / "alignment_check.csv", dtype=str)
    if list(table.columns) != ALIGNMENT_COLUMNS or table.isna().any().any() or not set(table["verdict"]) <= VERDICTS:
        raise ValueError(f"alignment_check.csv needs the columns {ALIGNMENT_COLUMNS}, no blanks, and verdicts {sorted(VERDICTS)}")
    if sorted(table["fire_id"]) != sorted(fire_ids):
        raise ValueError("alignment_check.csv must have exactly one row for every training fire")
    return table


def finalise(cfg: Config) -> dict:
    out, fires = phase_dir(cfg), dataset.load_training_fires(cfg)
    rows = list(fires.itertuples(index=False))
    source = read_provenance(cfg, cfg.sources.fire_history)["sha256"]
    stale = [fire.fire_id for fire in rows if not dataset.is_finished(fire, dataset.signature(fire, source, cfg), cfg)]
    if stale:
        raise ValueError(f"Datasets are missing or out of date, run --step build: {stale}")
    folds, summary, medians = (pd.read_csv(out / f"{name}.csv") for name in ("folds", "dataset_summary", "dnbr_medians"))
    slits, residual = (pd.read_csv(out / f"{name}.csv") for name in ("label_slits", "residual_cloud"))
    alignment = read_alignment(cfg, fires["fire_id"].tolist())
    ranges = pd.DataFrame([dataset.reflectance_range(fire.fire_id, cfg) for fire in rows]).sum()
    if ranges["nan"]:
        raise ValueError(f"{ranges['nan']} valid pixels have an undefined reflectance")
    sizes = {name: [getattr(dataset.dataset_paths(f.fire_id, cfg), name).stat().st_size for f in rows] for name in ("features", "labels")}
    totals = summary.drop(columns=["fire_id", "season", "burnt_pct_of_valid", "label_ha_kept_pct"]).sum()
    valid = totals["burnt"] + totals["unburnt"]
    area = fires.set_index("fire_id")["area_ha"]  # unrounded, so that totals agree with Phase 3
    return {
        "phase": 4,
        "generated_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "area_crs": cfg.area_crs,
        "n_fires": len(fires),
        "features": {"n": len(feature_names(cfg)), "names": feature_names(cfg)},
        "folds": [
            {
                "fold": int(fold), "n_fires": len(rows_), "n_groups": int(rows_["group"].nunique()), "area_ha": round(float(area[rows_["fire_id"]].sum()), 1),
                "largest_fire_ha": float(rows_["area_ha"].max()), "seasons": rows_["season"].value_counts().sort_index().to_dict(),
            }
            for fold, rows_ in folds.groupby("fold")
        ],
        "n_groups": int(folds["group"].nunique()),
        "groups_with_several_fires": {g: r["fire_id"].tolist() for g, r in folds.groupby("group") if len(r) > 1},
        "pixels": {
            **{name: int(totals[name]) for name in ("total_pixels", "burnt", "unburnt", "ignored")},
            "ignored_by_reason": {name: int(totals[f"ignored_{name}"]) for name in REASONS},
            "ignored_pct": round(100 * totals["ignored"] / totals["total_pixels"], 1),
            "burnt_pct_of_valid": round(100 * totals["burnt"] / valid, 1),
            "min_valid_burnt_per_fire": int(summary["burnt"].min()), "min_valid_unburnt_per_fire": int(summary["unburnt"].min()),
            "valid_with_reflectance_below_0": int(ranges["below_0"]), "valid_with_reflectance_above_1": int(ranges["above_1"]),
        },
        "valid_pixels_called_water_post_fire": {name: int(totals[f"{name}_called_water_post"]) for name in ("burnt", "unburnt")},
        "label_ha": {
            "polygon_ha": round(float(area.sum()), 1),
            **{name: round(float(totals[name]), 1) for name in ("label_ha_before_masking", "label_ha_after_masking")},
            "kept_pct": round(100 * float(totals["label_ha_after_masking"] / totals["label_ha_before_masking"]), 1),
        },
        "alignment": {
            "n_by_verdict": alignment["verdict"].value_counts().to_dict(),
            "review_ids": alignment.loc[alignment["verdict"] == imagery.VERDICT_REVIEW, "fire_id"].tolist(),
        },
        "dnbr": {
            "low_difference_ids": medians.loc[medians["low_difference"], "fire_id"].tolist(),
            "median_difference_over_fires": round(float(medians["difference"].median()), 3),
        },
        "label_slits": {
            "n_fires_with_slits": int((slits["slits"] > 0).sum()), "grey_pixels_from_slits": int(slits["grey_pixels_from_slits"].sum()),
        },
        "residual_cloud": json.loads(residual.to_json(orient="records")),
        "disk_bytes": {name: sum(values) for name, values in sizes.items()},
    }  # fmt: skip


def pytest_counts(junit_files: list[Path]) -> dict:
    suites = [suite for path in junit_files for suite in ET.parse(path).getroot().iter("testsuite")]
    count = lambda *names: sum(int(suite.get(name)) for suite in suites for name in names)  # noqa: E731
    total, failed, skipped = count("tests"), count("failures", "errors"), count("skipped")
    return {"total": total, "passed": total - failed - skipped, "failed": failed, "skipped": skipped}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--step", choices=["build", "finalise"])
    parser.add_argument("--junit-xml", type=Path, nargs="+", help="one or more files; the counts are added up")
    args = parser.parse_args()
    if not args.step and not args.junit_xml:
        parser.error("give --step or --junit-xml")
    cfg = load_config()
    target = cfg.paths.metrics / "phase_04.json"
    if args.step == "build":
        build(cfg)
    elif args.step == "finalise":
        target.write_text(json.dumps(finalise(cfg), indent=2) + "\n")
        print(f"Wrote {target.relative_to(cfg.repo_root)}")
    if args.junit_xml:
        metrics = {**json.loads(target.read_text()), "pytest": pytest_counts(args.junit_xml)}
        target.write_text(json.dumps(metrics, indent=2) + "\n")


if __name__ == "__main__":
    main()
