"""Phase 3 (imagery access and areas): end dates, image selection, downloads, figures and metrics.

Every step can be stopped and rerun: finished downloads and scene statistics are reused.

  python scripts/run_phase_03.py --step select      # end dates, scene log, downloads, figures to inspect
  python scripts/run_phase_03.py --step verify      # check every selected image on disk, write interim tables and metrics
  # inspect reports/figures/phase_03/ and record each image in reports/phase_03/visual_log.csv
  python scripts/run_phase_03.py --step finalise    # check the saved images, write the final tables and metrics
  python scripts/run_phase_03.py --junit-xml FILE   # only add the pytest counts to the JSON

Rejecting a date in visual_log.csv and running "select" again moves to the next qualifying date.
"""

from __future__ import annotations

import argparse
import json
import time
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import numpy as np
import pandas as pd
import shapely

from victoria_burnt import hotspots, imagery
from victoria_burnt.areas import load_candidates, load_test_aoi
from victoria_burnt.config import Config, load_config

VISUAL_COLUMNS = ["fire_id", "role", "date", "verdict", "reason"]


def phase_dir(cfg: Config) -> Path:
    path = cfg.paths.reports / "phase_03"
    path.mkdir(exist_ok=True)
    return path


def read_visual_log(cfg: Config) -> pd.DataFrame:
    """Verdicts recorded by eye, one row per inspected image. This file is written by hand."""
    path = phase_dir(cfg) / "visual_log.csv"
    log = pd.read_csv(path, dtype=str) if path.exists() else pd.DataFrame(columns=VISUAL_COLUMNS)
    verdicts = {imagery.VERDICT_PASS, imagery.VERDICT_REJECT, imagery.VERDICT_REVIEW}
    if list(log.columns) != VISUAL_COLUMNS or log.isna().any().any() or not set(log["verdict"]) <= verdicts:
        raise ValueError(f"visual_log.csv needs the columns {VISUAL_COLUMNS}, no blanks, and verdicts {sorted(verdicts)}")
    if log.duplicated(["fire_id", "role", "date"]).any():
        raise ValueError("visual_log.csv has more than one verdict for the same image")
    return log


def rejections(log: pd.DataFrame) -> dict[tuple[str, str, str], str]:
    rows = log[log["verdict"] == imagery.VERDICT_REJECT]
    return dict(zip(zip(rows["fire_id"], rows["role"], rows["date"]), rows["reason"]))


def folder_bytes(folder: Path) -> int:
    return sum(p.stat().st_size for p in folder.rglob("*") if p.is_file())


def timed_map(function, fires, workers: int, label: str) -> list:
    """Run ``function`` per fire in parallel and print one line per finished fire."""

    def run(fire):
        start = time.time()
        result = function(fire)
        print(f"{label} {fire.fire_id}: {time.time() - start:.0f} s", flush=True)
        return result

    with ThreadPoolExecutor(workers) as pool:
        return list(pool.map(run, fires.itertuples(index=False)))


def scene_table(fires, ends: dict[str, date], aoi, cfg: Config) -> pd.DataFrame:
    return pd.concat(
        timed_map(lambda f: imagery.fire_scenes(f, ends[f.fire_id], aoi, cfg), fires, cfg.imagery.search_workers, "scenes"), ignore_index=True
    )


def select(cfg: Config, fires, aoi) -> None:
    imagery.configure_access(cfg)
    ends_table = hotspots.end_dates(fires, aoi, cfg)
    ends = dict(zip(ends_table["fire_id"], ends_table["end_date"]))
    log = read_visual_log(cfg)
    rejected = {k: v for k, v in rejections(log).items() if k[0] in ends}
    scenes = imagery.decide(scene_table(fires, ends, aoi, cfg), rejected, cfg)
    pairs = imagery.selected_pairs(scenes)
    figures = cfg.paths.figures / "phase_03"

    def images(fire) -> None:
        if fire.fire_id not in pairs.index:
            return
        days = pairs.loc[fire.fire_id]
        for role in (imagery.PRE, imagery.POST):
            imagery.download_image(fire, role, days[role], aoi, cfg)

    timed_map(images, fires, cfg.imagery.download_workers, "images")
    seen = set(zip(log["fire_id"], log["role"], log["date"]))
    for fire in fires.itertuples(index=False):  # matplotlib is not thread-safe
        if fire.fire_id in pairs.index:
            days = [(role, pairs.loc[fire.fire_id, role]) for role in (imagery.PRE, imagery.POST)]
            imagery.plot_images(fire, days, figures / f"{fire.fire_id}.jpg", cfg)
            new = [f"{role} {day}" for role, day in days if (fire.fire_id, role, day) not in seen]
            if new:
                print(f"TO INSPECT {fire.fire_id}: {', '.join(new)}")
        else:
            print(f"NO PAIR {fire.fire_id}: {imagery.missing_reason(scenes, fire.fire_id, cfg)}")


def verify(cfg: Config, fires, aoi) -> dict:
    """Check every selected pair on disk before the visual check. Raises if an image is missing, unreadable,
    off the fire grid, outside its window or below the C6 thresholds."""
    out, rejected = phase_dir(cfg), rejections(read_visual_log(cfg))
    imagery.configure_access(cfg)
    ends_table = hotspots.end_dates(fires, aoi, cfg)
    ends = dict(zip(ends_table["fire_id"], ends_table["end_date"]))
    scenes = imagery.decide(scene_table(fires, ends, aoi, cfg), rejected, cfg)
    chosen = imagery.selected_pairs(scenes)
    rows, without = [], []
    for fire in fires.itertuples(index=False):
        if fire.fire_id not in chosen.index:
            without.append({"fire_id": fire.fire_id, "name": fire.name, "area_ha": round(fire.area_ha, 1),
                            "reason": imagery.missing_reason(scenes, fire.fire_id, cfg)})  # fmt: skip
            continue
        days = {role: chosen.loc[fire.fire_id, role] for role in (imagery.PRE, imagery.POST)}
        stats = imagery.check_pair(fire, ends[fire.fire_id], days, cfg)  # reads every pixel of all files
        rows.append(
            {"fire_id": fire.fire_id, "name": fire.name, "start_date": fire.start_date, "end_date": ends[fire.fire_id],
             "pre_date": days["pre"], "post_date": days["post"],
             **{f"{r}_{k}": round(stats[r][k], 2) for r in stats for k in ("clear_pct_polygon", "clear_pct_bbox", "snow_pct_polygon")}}
        )  # fmt: skip
    selected = pd.DataFrame(rows)
    scenes.round(3)[imagery.SCENE_COLUMNS].to_csv(out / "scene_log.csv", index=False)
    ends_table.to_csv(out / "fire_end_dates.csv", index=False)
    selected.to_csv(out / "selected_before_visual_check.csv", index=False)
    pd.DataFrame(without).to_csv(out / "without_pair_before_visual_check.csv", index=False)
    coverage = hotspots.archive_coverage(aoi, cfg)
    coverage.to_csv(out / "hotspot_archive_coverage.csv", index=False)
    count = lambda flag: int(ends_table["flags"].str.contains(flag, regex=False).sum())  # noqa: E731
    clear = [c for c in selected.columns if "_clear_" in c]
    return {
        "phase": 3,
        "status": "in progress: before the visual check",
        "generated_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "hotspots": hotspots.provenance(cfg),
        "pilot": json.loads((cfg.paths.interim / cfg.imagery.folder / "pilot.json").read_text()),
        "end_dates": {"n_flagged_no_detections": count(hotspots.FLAG_NONE), "n_flagged_early_detections": count(hotspots.FLAG_EARLY)},
        "scenes": {"n_dates_considered": len(scenes)},
        "before_visual_check": {
            "n_candidates": len(fires), "n_with_pair": len(selected), "n_without_pair": len(without),
            "n_images_verified": 2 * len(selected),
            "min_clear_pct_polygon": float(selected[[c for c in clear if c.endswith("polygon")]].min().min()),
            "min_clear_pct_bbox": float(selected[[c for c in clear if c.endswith("bbox")]].min().min()),
        },
        "sensitivity_polygon_threshold": imagery.sensitivity(scenes, rejected, cfg),
        "disk_bytes": {
            "imagery": folder_bytes(cfg.paths.interim / cfg.imagery.folder),
            "hotspots": folder_bytes(cfg.paths.raw / cfg.hotspots.folder),
        },
    }  # fmt: skip


def season_coverage(fires, aoi, cfg: Config) -> list[dict]:
    """C3 check: acquisition dates per season and satellite over two fires at opposite ends of the state."""
    first_year, last_year = int(cfg.fire_seasons.first[:4]), int(cfg.fire_seasons.last[:4])

    def one(task) -> dict:
        fire, year = task
        begin = date(year, cfg.labels.season_first_month, 1)
        finish = date(year + 1, cfg.labels.season_first_month, 1) - timedelta(days=1)
        items = imagery.search_items(imagery.fire_geobox(fire.geometry, cfg), begin, finish, aoi, cfg)
        days = {(i.properties["platform"], imagery.item_date(i, cfg)) for i in items}
        every = sorted({d for _, d in days})
        return {
            "fire_id": fire.fire_id,
            "season": f"{year}-{(year + 1) % 100:02d}",
            "dates": len(every),
            "sentinel_2a": sum(p == "sentinel-2a" for p, _ in days),
            "sentinel_2b": sum(p == "sentinel-2b" for p, _ in days),
            "first": str(every[0]) if every else None,
            "last": str(every[-1]) if every else None,
            "longest_gap_days": max(((b - a).days for a, b in zip(every, every[1:])), default=None),
        }

    chosen = fires[fires["fire_id"].isin(cfg.imagery.coverage_fires)]
    tasks = [(fire, year) for fire in chosen.itertuples(index=False) for year in range(first_year, last_year + 1)]
    with ThreadPoolExecutor(cfg.imagery.search_workers) as pool:
        return list(pool.map(one, tasks))


def finalise(cfg: Config, fires, aoi) -> dict:
    out, log = phase_dir(cfg), read_visual_log(cfg)
    imagery.configure_access(cfg)
    ends_table = hotspots.end_dates(fires, aoi, cfg)
    ends = dict(zip(ends_table["fire_id"], ends_table["end_date"]))
    rejected = rejections(log)
    scenes = imagery.decide(scene_table(fires, ends, aoi, cfg), rejected, cfg)
    chosen = imagery.selected_pairs(scenes)
    verdicts = {(r.fire_id, r.role, r.date): r for r in log.itertuples(index=False)}
    pairs, dropped, visual, deltas = [], [], [], []
    for fire in fires.itertuples(index=False):
        mine = [r for r in log.itertuples(index=False) if r.fire_id == fire.fire_id and r.verdict == imagery.VERDICT_REJECT]
        out_dates = "; ".join(f"{r.role} {r.date}: {r.reason}" for r in mine)
        if fire.fire_id not in chosen.index:
            reason = imagery.missing_reason(scenes, fire.fire_id, cfg)
            dropped.append({"fire_id": fire.fire_id, "name": fire.name, "area_ha": round(fire.area_ha, 1), "reason": reason})
            visual.append(
                {"fire_id": fire.fire_id, "name": fire.name, "pre_date": "", "post_date": "", "verdict": "dropped",
                 "reason": reason, "rejected_dates": out_dates}
            )  # fmt: skip
            continue
        days = {role: chosen.loc[fire.fire_id, role] for role in (imagery.PRE, imagery.POST)}
        rows = [verdicts.get((fire.fire_id, role, day)) for role, day in days.items()]
        if None in rows:
            raise ValueError(f"{fire.fire_id}: a selected image has no verdict in visual_log.csv: {days}")
        stats = imagery.check_pair(fire, ends[fire.fire_id], days, cfg)
        measured = scenes[(scenes["fire_id"] == fire.fire_id) & (scenes["decision"] == imagery.ACCEPTED)].set_index("role")
        deltas += [abs(stats[r]["clear_pct_polygon"] - measured.loc[r, "clear_pct_polygon"]) for r in stats]
        review = any(r.verdict == imagery.VERDICT_REVIEW for r in rows)
        verdict = imagery.VERDICT_REVIEW if review else imagery.VERDICT_PASS
        visual.append(
            {"fire_id": fire.fire_id, "name": fire.name, "pre_date": days["pre"], "post_date": days["post"],
             "verdict": verdict, "reason": "; ".join(f"{r.role}: {r.reason}" for r in rows), "rejected_dates": out_dates}
        )  # fmt: skip
        height, width = imagery.fire_geobox(fire.geometry, cfg).shape
        pairs.append(
            {
                "fire_id": fire.fire_id, "name": fire.name, "season": fire.season, "area_ha": round(fire.area_ha, 1),
                "start_date": fire.start_date, "end_date": ends[fire.fire_id],
                "pre_date": days["pre"], "post_date": days["post"],
                "pre_days_before_start": measured.loc["pre", "days_from_anchor"],
                "post_days_after_end": measured.loc["post", "days_from_anchor"],
                "pre_satellite": measured.loc["pre", "satellite"], "post_satellite": measured.loc["post", "satellite"],
                **{f"{role}_{key}": round(stats[role][key], 2) for role in stats for key in ("clear_pct_polygon", "clear_pct_bbox")},
                "width_px": width, "height_px": height, "visual_verdict": verdict,
            }
        )  # fmt: skip
    pairs, dropped = pd.DataFrame(pairs), pd.DataFrame(dropped, columns=["fire_id", "name", "area_ha", "reason"])
    if set(pairs["fire_id"]) & set(dropped["fire_id"]) or len(pairs) + len(dropped) != len(fires):
        raise ValueError("Pairs and dropped fires do not add up to the candidate list")

    # Rejected dates keep a figure as evidence, if the image was downloaded.
    evidence = cfg.paths.figures / "phase_03" / "rejected"
    for fire in fires.itertuples(index=False):
        for key in (k for k in rejected if k[0] == fire.fire_id):
            if imagery.image_paths(*key, cfg).reflectance.exists():
                imagery.plot_images(fire, [key[1:]], evidence / f"{'_'.join(key)}.jpg", cfg)

    scenes.round(3)[imagery.SCENE_COLUMNS].to_csv(out / "scene_log.csv", index=False)
    ends_table.to_csv(out / "fire_end_dates.csv", index=False)
    pairs.to_csv(out / "image_pairs.csv", index=False)
    dropped.to_csv(out / "dropped_fires.csv", index=False)
    pd.DataFrame(visual).to_csv(out / "visual_check.csv", index=False)
    lost = imagery.area_lost(fires, set(dropped["fire_id"]), cfg)
    lost.to_csv(out / "area_lost.csv", index=False)
    coverage = hotspots.archive_coverage(aoi, cfg)
    coverage.to_csv(out / "hotspot_archive_coverage.csv", index=False)

    boxes = [shapely.box(*imagery.fire_geobox(g, cfg).boundingbox) for g in fires.geometry]
    flagged = ends_table[ends_table["flags"] != ""]
    pilot = cfg.paths.interim / cfg.imagery.folder / "pilot.json"
    return {
        "phase": 3,
        "generated_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "area_crs": cfg.area_crs,
        "hotspots": {
            **hotspots.provenance(cfg),
            "archive_check_months": int(coverage["month"].nunique()),
            "archive_check_months_without_detections": {
                sensor: rows.loc[rows["days_with_detections"] == 0, "month"].tolist() for sensor, rows in coverage.groupby("sensor")
            },
            "archive_check_fewest_days_in_a_month": coverage.groupby("sensor")["days_with_detections"].min().to_dict(),
            "archive_check_months_checked_over_wide_area": int(coverage["days_with_detections_wide_area"].notna().sum() / coverage["sensor"].nunique()),
            "archive_check_fewest_days_in_a_month_wide_area": coverage.groupby("sensor")["days_with_detections_wide_area"].min().astype(int).to_dict(),
        },
        "stac": {
            "url": cfg.imagery.stac_url, "collections": cfg.imagery.collections, "licence": cfg.imagery.licence,
            "bands": cfg.imagery.bands, "mask_band": cfg.imagery.mask_band, "mask_classes": cfg.imagery.mask_classes,
            "season_coverage": season_coverage(fires, aoi, cfg),
        },
        "pilot": json.loads(pilot.read_text()) if pilot.exists() else None,
        "end_dates": {
            "n_from_hotspots": int((ends_table["anchor"] == hotspots.ANCHOR_HOTSPOT).sum()),
            "n_from_start_date": int((ends_table["anchor"] == hotspots.ANCHOR_START).sum()),
            "median_duration_days": float(ends_table["duration_days"].median()),
            "max_duration_days": int(ends_table["duration_days"].max()),
            "n_flagged_no_detections": int(ends_table["flags"].str.contains(hotspots.FLAG_NONE, regex=False).sum()),
            "n_flagged_early_detections": int(ends_table["flags"].str.contains(hotspots.FLAG_EARLY, regex=False).sum()),
            "flagged": json.loads(flagged[["fire_id", "start_date", "end_date", "flags", "n_early_detections", "first_early_date"]].astype(str).to_json(orient="records")),
        },
        "scenes": {
            "n_dates_considered": len(scenes),
            "n_accepted": int((scenes["decision"] == imagery.ACCEPTED).sum()),
            "n_qualifying_by_mask": sum(not imagery.threshold_failures(r.clear_pct_polygon, r.clear_pct_bbox, cfg) for r in scenes.itertuples()),
            "n_rejected_by_eye": len(rejected),
            "maturity": scenes["maturity"].value_counts().to_dict(),
        },
        "result": {
            "n_candidates": len(fires), "n_pairs": len(pairs), "n_dropped": len(dropped),
            "pairs_area_ha": round(float(fires.loc[fires["fire_id"].isin(pairs["fire_id"]), "area_ha"].sum()), 1),
            "dropped_area_ha": round(float(fires.loc[fires["fire_id"].isin(dropped["fire_id"]), "area_ha"].sum()), 1),
            "pairs_by_season": pairs["season"].value_counts().sort_index().to_dict(),
            "dropped_ids": dropped["fire_id"].tolist(),
            "dropped_after_visual_rejection_ids": [f for f in dropped["fire_id"] if any(k[0] == f for k in rejected)],
            "review_ids": pairs.loc[pairs["visual_verdict"] == imagery.VERDICT_REVIEW, "fire_id"].tolist(),
            "median_pre_days_before_start": float(pairs["pre_days_before_start"].median()),
            "median_post_days_after_end": float(pairs["post_days_after_end"].median()),
        },
        "visual_check": {
            "n_images_inspected": len(log),
            "n_by_verdict": log["verdict"].value_counts().to_dict(),
            "n_fires_with_rejected_image": len({k[0] for k in rejected}),
        },
        "area_lost": lost.to_dict(orient="records"),
        "checks_on_saved_images": {
            "n_pairs_checked": len(pairs),
            "crs": cfg.area_crs, "resolution_m": cfg.resolution_m,
            "min_clear_pct_polygon": float(pairs[["pre_clear_pct_polygon", "post_clear_pct_polygon"]].min().min()),
            "min_clear_pct_bbox": float(pairs[["pre_clear_pct_bbox", "post_clear_pct_bbox"]].min().min()),
            "max_difference_from_scene_log_pct": round(float(np.max(deltas)), 4),
            "min_distance_box_to_test_aoi_km": round(min(b.distance(aoi) for b in boxes) / 1000, 2),
        },
        "sensitivity_polygon_threshold": imagery.sensitivity(scenes, rejected, cfg),
        "disk_bytes": {
            "imagery": folder_bytes(cfg.paths.interim / cfg.imagery.folder),
            "hotspots": folder_bytes(cfg.paths.raw / cfg.hotspots.folder),
        },
    }  # fmt: skip


def run_pilot(cfg: Config, fires, aoi) -> None:
    """The full flow on the pilot fires, one at a time, with time and size per fire."""
    imagery.configure_access(cfg)
    rows = []
    for fire in fires[fires["fire_id"].isin(cfg.imagery.pilot_fires)].itertuples(index=False):
        clock = [time.time()]
        end = hotspots.fire_end_date(fire, aoi, cfg)["end_date"]
        clock.append(time.time())
        scenes = imagery.decide(imagery.fire_scenes(fire, end, aoi, cfg), {}, cfg)
        clock.append(time.time())
        pairs = imagery.selected_pairs(scenes)
        size = 0
        for role, day in (pairs.iloc[0].items() if len(pairs) else ()):
            paths = imagery.download_image(fire, role, day, aoi, cfg)
            size += paths.reflectance.stat().st_size + paths.mask.stat().st_size
        clock.append(time.time())
        rows.append(
            {"fire_id": fire.fire_id, "area_ha": round(fire.area_ha, 1), "pixels": n_pixels(fire.geometry, cfg),
             "dates_considered": len(scenes), "has_pair": bool(len(pairs)), "image_bytes": size,
             "seconds_hotspots": round(clock[1] - clock[0], 1), "seconds_scenes": round(clock[2] - clock[1], 1),
             "seconds_images": round(clock[3] - clock[2], 1)}
        )  # fmt: skip
        print(rows[-1], flush=True)
    all_pixels = sum(n_pixels(g, cfg) for g in fires.geometry)
    done = [r for r in rows if r["has_pair"]]
    projected = sum(r["image_bytes"] for r in done) / sum(r["pixels"] for r in done) * all_pixels
    result = {"fires": rows, "all_candidates_pixels": all_pixels, "projected_image_bytes": round(projected)}
    (cfg.paths.interim / cfg.imagery.folder / "pilot.json").write_text(json.dumps(result, indent=2))
    print(result)


def n_pixels(polygon, cfg: Config) -> int:
    height, width = imagery.fire_geobox(polygon, cfg).shape
    return height * width


def pytest_counts(junit_xml: Path) -> dict:
    root = ET.parse(junit_xml).getroot()
    suite = root if root.tag == "testsuite" else root.find("testsuite")
    total, skipped = int(suite.get("tests")), int(suite.get("skipped"))
    failed = int(suite.get("failures")) + int(suite.get("errors"))
    return {"total": total, "passed": total - failed - skipped, "failed": failed, "skipped": skipped}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--step", choices=["pilot", "select", "verify", "finalise"])
    parser.add_argument("--junit-xml", type=Path)
    args = parser.parse_args()
    if not args.step and not args.junit_xml:
        parser.error("give --step or --junit-xml")
    cfg = load_config()
    target = cfg.paths.metrics / "phase_03.json"
    if args.step:
        aoi, fires = load_test_aoi(cfg), load_candidates(cfg)
        if args.step == "pilot":
            run_pilot(cfg, fires, aoi)
        elif args.step == "select":
            select(cfg, fires, aoi)
        else:
            step = verify if args.step == "verify" else finalise
            target.write_text(json.dumps(step(cfg, fires, aoi), indent=2) + "\n")
            print(f"Wrote {target.relative_to(cfg.repo_root)}")
    if args.junit_xml:
        metrics = {**json.loads(target.read_text()), "pytest": pytest_counts(args.junit_xml)}
        target.write_text(json.dumps(metrics, indent=2) + "\n")


if __name__ == "__main__":
    main()
