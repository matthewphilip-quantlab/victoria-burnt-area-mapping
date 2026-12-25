"""Phase 8 (final evaluation), PRD C11 and C12.

Part A, no score on the test set:
  python scripts/run_phase_08.py --step rehearse    # the whole path, scoring included, on fires outside the Test AOI
  python scripts/run_phase_08.py --step freeze      # record the hashes of rules, scoring code and model
  python scripts/run_phase_08.py --step select --hold 2020-W202045016
                                                    # test fires, end dates, images of tier 1 and 2, figures to inspect
  # inspect reports/figures/phase_08/images, record every image in reports/phase_08/visual_check.csv, then select again
  python scripts/run_phase_08.py --step build       # public land, BurnCube, features, labels, layers, alignment figures
  python scripts/run_phase_08.py --step audit       # check the saved test data, write reports/metrics/phase_08_data.json
Part B, after Philip's audit:
  # set evaluation.scores_locked: false in configs/config.yaml
  python scripts/run_phase_08.py --step score --final-run   # once: refuses when results exist or anything frozen changed
"""

from __future__ import annotations

import argparse
import hashlib
import json
import pickle
import time
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, replace
from datetime import datetime, timezone
from pathlib import Path

import geopandas as gpd
import lightgbm
import numpy as np
import pandas as pd
import rasterio
import shapely

from victoria_burnt import composite, dataset, evaluation, hotspots, imagery, labels, testset
from victoria_burnt.areas import OpenTestArea, load_test_aoi
from victoria_burnt.baseline import COUNTS
from victoria_burnt.config import Config, assert_scores_unlocked, assert_test_unlocked, load_config
from victoria_burnt.download import download_source, read_provenance
from victoria_burnt.evaluation import ALL, BASELINE, GRID, LABEL, MODEL
from victoria_burnt.imagery import POST, PRE
from victoria_burnt.rasterise import BURNT, IGNORE, TEST_REASONS, UNBURNT

PHASE = 8
# Raise these when the code changes what the test data or the cached outlines hold.
BUILD_VERSION, REGION_VERSION = 2, 2
# The files that decide a score. Fetching code may still be fixed after the test set is opened, these may not.
FROZEN_CODE = ["baseline.py", "benchmark.py", "composite.py", "dataset.py", "evaluation.py", "features.py", "labels.py", "model.py", "rasterise.py", "testset.py"]
FROZEN_FILE = "frozen_rules_c12_v2.json"  # the versions before it stay on file, see frozen_rules_note.md
VISUAL_COLUMNS = ["fire_id", "role", "date", "verdict", "reason"]
COMPOSITE = "composite"  # decision in the scene log: the date fills part of a tier 2 image


def out_dir(cfg: Config) -> Path:
    path = cfg.paths.reports / "phase_08"
    path.mkdir(exist_ok=True)
    return path


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


# --- steps shared by the rehearsal and the test set -------------------------------------------


def timed(function, fires, workers: int, label: str) -> list:
    def run(fire):
        start = time.time()
        result = function(fire)
        print(f"{label} {fire.fire_id}: {time.time() - start:.0f} s", flush=True)
        return result

    with ThreadPoolExecutor(workers) as pool:
        return list(pool.map(run, fires.itertuples(index=False)))


def choose_images(fires, aoi, rejected: dict, hold: set[str], cfg: Config) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """End dates, scene log and one row per fire with its images and tiers (C2, C6, C12). Downloads what is chosen.

    Tier 1: one qualifying date. Tier 2: a composite, only when no single date qualifies. Tier 3: no image. A fire on hold
    gets no composite, and its tier stays empty.
    """
    imagery.configure_access(cfg)
    ends_table = hotspots.end_dates(fires, aoi, cfg)
    ends = dict(zip(ends_table["fire_id"], ends_table["end_date"]))
    scenes = pd.concat(timed(lambda f: imagery.fire_scenes(f, ends[f.fire_id], aoi, cfg), fires, cfg.imagery.search_workers, "scenes"), ignore_index=True)
    considered = set(zip(scenes["fire_id"], scenes["role"], scenes["date"]))
    scenes = imagery.decide(scenes, {k: v for k, v in rejected.items() if k in considered}, cfg)
    taken = scenes[scenes["decision"] == imagery.ACCEPTED].set_index(["fire_id", "role"])["date"].to_dict()

    def images(fire) -> dict:
        row = {"fire_id": fire.fire_id}
        for role in (PRE, POST):
            day, tier, note = taken.get((fire.fire_id, role)), 1, ""
            if day is None and fire.fire_id in hold:
                tier, note = None, "waiting for a decision on the end date"
            elif day is None:
                days = composite.candidates(scenes, fire.fire_id, role, rejected)
                found = composite.build(fire, role, days, aoi, cfg) if days else {"day": None, "failures": ["no date left"], "share_pct": {}}
                day, tier, note = found["day"], 2 if found["day"] else 3, "; ".join(found["failures"])
                row[f"{role}_share"] = found["share_pct"]
            row |= {f"{role}_date": day, f"{role}_tier": tier, f"{role}_note": note}
        if row["pre_date"] and row["post_date"]:
            for role in (PRE, POST):
                if row[f"{role}_tier"] == 1:
                    imagery.download_image(fire, role, row[f"{role}_date"], aoi, cfg)
        return row

    chosen = pd.DataFrame(timed(images, fires, cfg.imagery.download_workers, "images"))
    for row in chosen.to_dict("records"):
        for role in (PRE, POST):
            if row[f"{role}_tier"] not in (2, 3):
                continue
            for day, share in (row.get(f"{role}_share") or {}).items():
                here = (scenes["fire_id"] == row["fire_id"]) & (scenes["role"] == role) & (scenes["date"] == day)
                if row[f"{role}_tier"] == 2 and share > 0:
                    scenes.loc[here, "decision"] = COMPOSITE
                    scenes.loc[here, "reason"] += f"; tier 2 composite: fills {share:.2f}% of the grid"
                elif row[f"{role}_tier"] == 3:
                    scenes.loc[here, "reason"] += f"; the composite fails: {row[f'{role}_note']}"
    return ends_table, scenes, chosen.drop(columns=[c for c in chosen if c.endswith("_share")])


def build_tag(fire: tuple, own: np.ndarray, cfg: Config, sources: list[str]) -> str:
    parts = [BUILD_VERSION, dataset.signature(fire, sources[0], cfg), sources, hashlib.sha256(own.tobytes()).hexdigest(), TEST_REASONS]
    return hashlib.sha256(json.dumps(parts).encode()).hexdigest()


def build_all(fires, region: labels.Region, land, aoi, cfg: Config, sources: list[str]) -> None:
    owned = testset.own_pixels(fires, cfg)
    imagery.configure_access(cfg)
    timed(lambda f: testset.download_burncube(f, aoi, cfg), fires, cfg.imagery.download_workers, "burncube")
    for fire in fires.itertuples(index=False):
        tag, start = build_tag(fire, owned[fire.fire_id], cfg, sources), time.time()
        if dataset.is_finished(fire, tag, cfg) and (testset.folder(fire.fire_id, cfg) / "layers.tif").exists():
            continue
        testset.build(fire, region, owned[fire.fire_id], land, aoi, tag, cfg)
        print(f"dataset {fire.fire_id}: {time.time() - start:.0f} s", flush=True)


def write_scores(fires, probabilities, rules: evaluation.Rules, folder: Path, figures: Path, cfg: Config) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Counts, summary and figures of one scoring run."""
    folder.mkdir(parents=True, exist_ok=True)
    parts = []
    for fire in fires.itertuples(index=False):
        start = time.time()
        values = probabilities(fire)
        parts.append(evaluation.score_fire(fire, values, rules, cfg))
        evaluation.plot_maps(fire, values, rules, figures / f"errors_{fire.fire_id}.jpg", cfg)
        print(f"scored {fire.fire_id}: {time.time() - start:.0f} s", flush=True)
    counts = pd.concat(parts, ignore_index=True)
    summary = evaluation.summarise(counts, set(fires.loc[fires["tier"] == 1, "fire_id"]), cfg)
    counts.to_csv(folder / "counts.csv", index=False)
    summary.round(4).to_csv(folder / "summary.csv", index=False)
    evaluation.plot_fires(counts, figures / "iou_per_fire.png", cfg)
    return counts, summary


def with_images(fires, chosen: pd.DataFrame) -> gpd.GeoDataFrame:
    """The fires that have both images, with their dates and tier."""
    ready = chosen.dropna(subset=["pre_date", "post_date"]).copy()
    ready["tier"] = ready[["pre_tier", "post_tier"]].max(axis=1).astype(int)
    return fires.merge(ready[["fire_id", "pre_date", "post_date", "pre_tier", "post_tier", "tier"]], on="fire_id", validate="one_to_one")


def public_land(area: shapely.Geometry, cfg: Config) -> gpd.GeoDataFrame:
    download_source(cfg, cfg.sources.plm25)
    land = labels._read_pages(cfg, cfg.sources.plm25.folder, cfg.labels.columns.geometry)
    return land[land.intersects(area)].reset_index(drop=True)


# --- rehearsal --------------------------------------------------------------------------------


def cached_region(kind: str, cfg: Config, load) -> labels.Region:
    """Reading the raw records takes minutes. The cache is used only for the same label download."""
    path = cfg.paths.interim / "phase_08" / f"region_{kind}.pkl"
    key = [read_provenance(cfg, s)["sha256"] for s in (cfg.sources.fire_history, cfg.sources.lga)]
    key += [REGION_VERSION, cfg.evaluation.rehearsal_fires, asdict(cfg.test)]
    if path.exists():
        saved = pickle.loads(path.read_bytes())
        if saved["key"] == key:
            return saved["region"]
    region = load()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(pickle.dumps({"key": key, "region": region}))
    return region


def rehearsal_config(cfg: Config) -> Config:
    """Images and datasets go to their own folder, so nothing of Phases 3 and 4 is reused or changed."""
    base = cfg.paths.interim / "phase_08" / "rehearsal"
    return replace(cfg, paths=replace(cfg.paths, raw=base / "raw", interim=base / "interim", processed=base / "processed"))


def test_config(cfg: Config) -> Config:
    """The test datasets stay out of data/processed, which holds training fires only: no earlier step can read them by mistake."""
    return replace(cfg, paths=replace(cfg.paths, processed=cfg.paths.interim / "phase_08" / "test_datasets"))


def rehearse(cfg: Config) -> dict:
    """Labels, images of both tiers, datasets, frozen model and scores for the rehearsal fires, against Phases 3 to 6.

    The scores stay in data/interim: the model was trained on some of these fires, so they are not results.
    """
    aoi, own_cfg = load_test_aoi(cfg), rehearsal_config(cfg)
    region = cached_region("rehearsal", cfg, lambda: labels.load_rehearsal_region(cfg))
    log = pd.read_csv(cfg.paths.reports / "phase_03" / "visual_log.csv", dtype=str)
    log = log[(log["verdict"] == imagery.VERDICT_REJECT) & log["fire_id"].isin(region.events["fire_id"])]
    rejected = dict(zip(zip(log["fire_id"], log["role"], log["date"]), log["reason"]))
    ends, scenes, chosen = choose_images(region.events, aoi, rejected, set(), own_cfg)
    fires = with_images(region.events, chosen)
    land = public_land(shapely.union_all([shapely.box(*g.bounds) for g in fires.geometry]), cfg)
    sources = [read_provenance(cfg, s)["sha256"] for s in (cfg.sources.fire_history, cfg.sources.lga, cfg.sources.plm25)]
    build_all(fires, region, land, aoi, own_cfg, sources)
    fitted, folder = evaluation.load_frozen_model(cfg), own_cfg.paths.interim / "scores"
    counts, summary = write_scores(fires, lambda f: evaluation.predict(fitted, f.fire_id, own_cfg), evaluation.frozen_rules(cfg), folder, folder, own_cfg)
    evaluation.verdict(counts, summary, cfg)  # must run; the outcome is not a result and is not reported

    reports, whole = cfg.paths.reports, counts[(counts["scope"] == GRID) & (counts["reference"] == LABEL) & (counts["subset"] == ALL)]
    before = pd.read_csv(reports / "phase_03" / "image_pairs.csv").set_index("fire_id")
    five = pd.read_csv(reports / "phase_05" / "threshold_counts.csv")
    five = five[np.isclose(five["threshold"], cfg.evaluation.baseline_threshold)].set_index("fire_id")
    six = pd.read_csv(reports / "phase_06" / "fire_metrics.csv").set_index("fire_id")
    names, checks = evaluation.model.feature_names(cfg), {}
    for fire in fires.itertuples(index=False):
        if fire.fire_id not in before.index:
            continue
        (a, old), (b, new) = dataset.read_labels(fire.fire_id, cfg), dataset.read_labels(fire.fire_id, own_cfg)
        moved = pd.Series(list(zip(old[a != b].tolist(), new[a != b].tolist())), dtype=object).value_counts()
        saved = np.load(cfg.paths.interim / "phase_06" / f"probability_{fire.fire_id}.npy")  # out-of-fold predictions of Phase 6
        row = six.loc[fire.fire_id]
        held_out = evaluation.score_fire(fire, saved, replace(evaluation.frozen_rules(cfg), model=row["threshold"]), own_cfg) if len(saved) == (b != IGNORE).sum() else None
        mine = lambda table, method: table[(table["fire_id"] == fire.fire_id) & (table["method"] == method)][COUNTS].iloc[0].tolist()  # noqa: B023, E731
        checks[fire.fire_id] = {
            "same_dates": [fire.pre_date, fire.post_date] == before.loc[fire.fire_id, ["pre_date", "post_date"]].tolist(),
            "same_end_date": str(ends.set_index("fire_id").loc[fire.fire_id, "end_date"]) == before.loc[fire.fire_id, "end_date"],
            "same_features": bool(np.array_equal(dataset.read_features(fire.fire_id, names, cfg), dataset.read_features(fire.fire_id, names, own_cfg), equal_nan=True)),
            "label_pixels_that_differ_from_phase_4": int((a != b).sum()), "old_reason_to_new_reason": {str(k): int(v) for k, v in moved.items()},
            "ignored_as_other_burnt_land": int((new == TEST_REASONS["other_burnt_land"]).sum()),
            "baseline_counts_equal_phase_5": mine(whole, BASELINE) == five.loc[fire.fire_id, COUNTS].tolist(),
            "held_out_model_counts_equal_phase_6": held_out is not None
            and mine(held_out[(held_out["scope"] == GRID) & (held_out["reference"] == LABEL) & (held_out["subset"] == ALL)], MODEL) == row[COUNTS].tolist(),
        }  # fmt: skip
    used, failed = scenes[scenes["decision"] == COMPOSITE], chosen[chosen[["pre_tier", "post_tier"]].max(axis=1) == 3]
    return {
        "tier_3": failed[["fire_id", "pre_note", "post_note"]].to_dict("records"),
        "fires": fires.drop(columns="geometry").astype(str).to_dict("records"), "checks_against_phases_3_to_6": checks,
        "composite_dates": used[["fire_id", "role", "date", "reason"]].to_dict("records"), "rows_in_the_count_table": len(counts),
        "scores": "not reported: the model was trained on these fires",
    }  # fmt: skip


# --- freeze -----------------------------------------------------------------------------------


def frozen_state(cfg: Config) -> dict:
    """Hashes of everything that decides a score. The two locks are left out, because opening them changes no rule."""
    rules = {k: v for k, v in asdict(cfg).items() if k not in ("paths", "repo_root", "config_path", "test_lock")}
    rules["evaluation"].pop("scores_locked")
    package = cfg.repo_root / "src" / "victoria_burnt"
    return {
        "config_without_locks": hashlib.sha256(json.dumps(rules, sort_keys=True, default=str).encode()).hexdigest(),
        "model": hashlib.sha256((cfg.paths.models / cfg.evaluation.model_file).read_bytes()).hexdigest(),
        "code": {name: hashlib.sha256((package / name).read_bytes()).hexdigest() for name in FROZEN_CODE},
        "versions": {"lightgbm": lightgbm.__version__, "numpy": np.__version__, "rasterio": rasterio.__version__},
    }


def freeze(cfg: Config) -> None:
    path = out_dir(cfg) / FROZEN_FILE
    if path.exists():
        raise ValueError(f"{path.name} exists: the rules are frozen once")
    built = [f for f in (cfg.paths.interim / "phase_08").glob("*/layers.tif") if f.parent.name in set(test_region(cfg, frozen=False)[0].events["fire_id"])]
    state = {"test_lock": cfg.test_lock, "scores_locked": cfg.evaluation.scores_locked, "test_label_grids_that_exist": len(built)}
    path.write_text(json.dumps({"frozen_utc": now(), **state, **frozen_state(cfg)}, indent=2) + "\n")
    print(f"Wrote {path.relative_to(cfg.repo_root)}")


def assert_frozen(cfg: Config) -> dict:
    saved = json.loads((out_dir(cfg) / FROZEN_FILE).read_text())
    changed = [name for name, value in frozen_state(cfg).items() if saved[name] != value]
    if changed:
        raise ValueError(f"Changed since the rules were frozen: {changed}")
    return saved


# --- test data --------------------------------------------------------------------------------


def test_region(cfg: Config, frozen: bool = True) -> tuple[labels.Region, OpenTestArea]:
    assert_test_unlocked(PHASE, cfg)
    if frozen:
        assert_frozen(cfg)
    return cached_region("test", cfg, lambda: labels.load_test_region(PHASE, cfg)), OpenTestArea(load_test_aoi(cfg), PHASE, cfg)


def read_visual_check(cfg: Config) -> pd.DataFrame:
    path = out_dir(cfg) / "visual_check.csv"
    log = pd.read_csv(path, dtype=str) if path.exists() else pd.DataFrame(columns=VISUAL_COLUMNS)
    if list(log.columns) != VISUAL_COLUMNS or log.isna().any().any() or log.duplicated(["fire_id", "role", "date"]).any():
        raise ValueError(f"visual_check.csv needs the columns {VISUAL_COLUMNS}, no blanks and one row per image")
    return log


def select(cfg: Config, hold: set[str]) -> None:
    region, aoi = test_region(cfg)
    out, log, events = out_dir(cfg), read_visual_check(cfg), region.events
    if not hold <= set(events["fire_id"]):
        raise ValueError(f"Not test fires: {sorted(hold - set(events['fire_id']))}")
    rejects = log[log["verdict"] == imagery.VERDICT_REJECT]
    rejected = dict(zip(zip(rejects["fire_id"], rejects["role"], rejects["date"]), rejects["reason"]))
    fires = events[events["area_ha"] >= cfg.min_fire_area_ha].reset_index(drop=True)
    ends, scenes, chosen = choose_images(fires, aoi, rejected, hold, cfg)
    scenes.round(3)[imagery.SCENE_COLUMNS].to_csv(out / "scene_log.csv", index=False)
    ends.to_csv(out / "fire_end_dates.csv", index=False)
    end, ready = dict(zip(ends["fire_id"], ends["end_date"])), with_images(fires, chosen)
    status = {f: f"tier {t}" for f, t in zip(ready["fire_id"], ready["tier"])}
    for row in chosen.itertuples():
        notes = [f"{role}-fire image: {note}" for role, note in ((PRE, row.pre_note), (POST, row.post_note)) if note]
        status.setdefault(row.fire_id, ("waiting for Philip: " if row.fire_id in hold else "tier 3, not scored: ") + "; ".join(notes))
    table = pd.DataFrame(events.drop(columns="geometry")).round({"area_ha": 1})
    table["end_date"] = table["fire_id"].map(end)
    table["evaluated"] = np.where(table["area_ha"] >= cfg.min_fire_area_ha, "yes", "no")
    table["status"] = table["fire_id"].map(status).fillna(f"listed only: below {cfg.min_fire_area_ha} ha in the Test AOI and Victoria")
    table.to_csv(out / "test_fires.csv", index=False)

    rows, seen = [], set(zip(log["fire_id"], log["role"], log["date"]))
    for fire in ready.itertuples(index=False):
        days = {PRE: fire.pre_date, POST: fire.post_date}
        stats = imagery.check_pair(fire, end[fire.fire_id], days, cfg)
        height, width = imagery.fire_geobox(fire.geometry, cfg).shape
        rows.append(
            {"fire_id": fire.fire_id, "name": fire.name, "area_ha": round(fire.area_ha, 1), "start_date": fire.start_date, "end_date": end[fire.fire_id],
             "pre_date": days[PRE], "post_date": days[POST], "pre_tier": int(fire.pre_tier), "post_tier": int(fire.post_tier), "tier": fire.tier,
             **{f"{r}_{k}": round(stats[r][k], 2) for r in stats for k in ("clear_pct_polygon", "clear_pct_bbox")}, "width_px": width, "height_px": height}
        )  # fmt: skip
        needed = images_to_inspect(fire, scenes)
        new = [f"{role} {day}" for role, day in needed if (fire.fire_id, role, day) not in seen]
        if new:
            for number in range(0, len(needed), 2):
                name = fire.fire_id if len(needed) == 2 else f"{fire.fire_id}_{number // 2 + 1}"
                imagery.plot_images(fire, needed[number : number + 2], cfg.paths.figures / "phase_08" / "images" / f"{name}.jpg", cfg)
            print(f"TO INSPECT {fire.fire_id}: {', '.join(new)}")
    pd.DataFrame(rows).to_csv(out / "image_pairs.csv", index=False)
    print(table.loc[table["evaluated"] == "yes", ["fire_id", "area_ha", "status"]].to_string(index=False))


def images_to_inspect(fire: tuple, scenes: pd.DataFrame) -> list[tuple[str, str]]:
    """Both images, and for a composite also every date that fills a part of it."""
    parts = scenes[(scenes["fire_id"] == fire.fire_id) & (scenes["decision"] == COMPOSITE)]
    return [(PRE, fire.pre_date), (POST, fire.post_date), *((r.role, r.date) for r in parts.itertuples())]


def test_fires(region: labels.Region, cfg: Config) -> gpd.GeoDataFrame:
    """The test fires whose images all passed the visual check."""
    pairs, log = pd.read_csv(out_dir(cfg) / "image_pairs.csv", dtype={"pre_date": str, "post_date": str}), read_visual_check(cfg)
    fires = with_images(region.events, pairs)
    scenes = pd.read_csv(out_dir(cfg) / "scene_log.csv", dtype={"date": str})
    accepted = set(zip(*(log.loc[log["verdict"] != imagery.VERDICT_REJECT, c] for c in ("fire_id", "role", "date"))))
    missing = [(f.fire_id, role, day) for f in fires.itertuples() for role, day in images_to_inspect(f, scenes) if (f.fire_id, role, day) not in accepted]
    if missing or len(fires) != len(pairs):
        raise ValueError(f"These images have no passing verdict in visual_check.csv: {missing}")
    return fires


def test_sources(cfg: Config) -> list[str]:
    return [read_provenance(cfg, s)["sha256"] for s in (cfg.sources.fire_history, cfg.sources.lga, cfg.sources.plm25)]


def build(cfg: Config) -> None:
    cfg = test_config(cfg)
    region, aoi = test_region(cfg)
    fires, land = test_fires(region, cfg), public_land(region.aoi, cfg)
    build_all(fires, region, land, aoi, cfg, test_sources(cfg))
    severity = testset.severity_file(cfg)
    for fire in fires.itertuples(index=False):
        if severity:
            testset.write_severity(fire, severity, cfg)
        dataset.plot_alignment(fire, cfg.paths.figures / "phase_08" / "alignment" / f"{fire.fire_id}.jpg", cfg)
    print("severity map:", severity.name if severity else "not available")


def audit(cfg: Config) -> dict:
    """Check the saved test data and count its pixels. Label and image facts only: no model, baseline or BurnCube value is used."""
    cfg = test_config(cfg)
    region, aoi = test_region(cfg)
    fires, out = test_fires(region, cfg), out_dir(cfg)
    owned, sources, pixel_ha = testset.own_pixels(fires, cfg), test_sources(cfg), cfg.resolution_m**2 / labels.M2_PER_HA
    rows = []
    for fire in fires.itertuples(index=False):
        if not dataset.is_finished(fire, build_tag(fire, owned[fire.fire_id], cfg, sources), cfg):
            raise ValueError(f"{fire.fire_id}: the dataset is missing or out of date")
        label, reason = dataset.read_labels(fire.fire_id, cfg)
        layers = testset.read_layers(fire.fire_id, cfg)
        own = layers["own"] == 1
        if (own != owned[fire.fire_id]).any():
            raise ValueError(f"{fire.fire_id}: the saved owner layer is out of date")
        features = dataset.read_features(fire.fire_id, evaluation.model.feature_names(cfg), cfg)
        if not np.isfinite(features[:, label != IGNORE]).all():
            raise ValueError(f"{fire.fire_id}: a valid pixel has a missing feature")
        del features
        with rasterio.open(testset.folder(fire.fire_id, cfg) / "burncube.tif") as src:
            count = src.read(src.descriptions.index(cfg.burncube.count_layer) + 1)
        burnt, unburnt = label == BURNT, label == UNBURNT
        severity = testset.read_severity(fire.fire_id, cfg)
        rows.append(
            {
                "fire_id": fire.fire_id, "name": fire.name, "tier": fire.tier, "area_ha": round(fire.area_ha, 1), "pixels": label.size,
                "burnt": int(burnt.sum()), "unburnt": int(unburnt.sum()), "ignored": int((label == IGNORE).sum()),
                **{f"ignored_{n}": int((reason == c).sum()) for n, c in TEST_REASONS.items()},
                "burnt_ha": round(int(burnt.sum()) * pixel_ha, 1), "owned_pixels": int(own.sum()), "owned_burnt": int((own & burnt).sum()), "owned_unburnt": int((own & unburnt).sum()),
                "burnt_public": int((burnt & (layers["public"] == 1)).sum()), "unburnt_public": int((unburnt & (layers["public"] == 1)).sum()),
                "burncube_pixels_never_observed": int((count < cfg.burncube.min_observations).sum()),
                "severity_map_coverage_pct": None if severity is None else round(100 * float((severity[imagery.polygon_mask(fire.geometry, imagery.fire_geobox(fire.geometry, cfg))] != testset.OUTSIDE_SEVERITY_MAP).mean()), 1),
            }
        )  # fmt: skip
    table = pd.DataFrame(rows)
    table.to_csv(out / "dataset_summary.csv", index=False)
    if (table["burnt"] + table["unburnt"] + table["ignored"] != table["pixels"]).any():
        raise ValueError("Pixel counts do not add up")
    boxes = shapely.union_all([shapely.box(*imagery.fire_geobox(g, cfg).boundingbox) for g in fires.geometry])
    if int(table["owned_pixels"].sum()) != round(boxes.area / cfg.resolution_m**2):
        raise ValueError("The owned pixels are not the joined boxes counted once")
    listed = pd.read_csv(out / "test_fires.csv").set_index("fire_id")
    evaluated = listed[listed["evaluated"] == "yes"]
    waiting = evaluated[evaluated["status"].str.startswith("waiting")]
    total, ready_ha = float(evaluated["area_ha"].sum()), float(fires["area_ha"].sum())
    return {
        "test_lock": cfg.test_lock, "scores_locked": cfg.evaluation.scores_locked, "frozen_rules_unchanged": bool(assert_frozen(cfg)),
        "test_fires": len(listed), "evaluated": len(evaluated), "listed_only": len(listed) - len(evaluated), "listed_only_ha": round(float(listed["area_ha"].sum()) - total, 1),
        "fires_per_tier": {str(k): int(v) for k, v in fires["tier"].value_counts().sort_index().items()},
        "tier_3": evaluated.index[evaluated["status"].str.startswith("tier 3")].tolist(), "waiting": waiting.index.tolist(),
        "evaluated_ha": round(total, 1), "ready_ha": round(ready_ha, 1), "ready_share_pct": round(100 * ready_ha / total, 1),
        "waiting_ha": round(float(waiting["area_ha"].sum()), 1), "share_if_the_waiting_fires_are_added_pct": round(100 * (ready_ha + float(waiting["area_ha"].sum())) / total, 1),
        "ready_share_of_all_test_fires_pct": round(100 * ready_ha / float(listed["area_ha"].sum()), 1),
        "images_rejected_by_eye": int((read_visual_check(cfg)["verdict"] == imagery.VERDICT_REJECT).sum()),
        "severity_map_available": testset.severity_file(cfg) is not None,
        "plm25": {k: v for k, v in read_provenance(cfg, cfg.sources.plm25).items() if k in ("sha256", "downloaded_utc", "n_records", "licence")},
    }  # fmt: skip


# --- Part B -----------------------------------------------------------------------------------


def score(cfg: Config, final_run: bool) -> dict:
    """The only step that scores the test set, and it runs once."""
    if not final_run:
        raise ValueError("Scoring the test set happens once: add --final-run")
    assert_scores_unlocked(PHASE, cfg)
    folder = out_dir(cfg) / "test"
    if folder.exists():
        raise ValueError(f"{folder.name} exists: the test set is scored once")
    cfg = test_config(cfg)
    frozen, (region, _) = assert_frozen(cfg), test_region(cfg)
    fires = test_fires(region, cfg)
    owned, sources = testset.own_pixels(fires, cfg), test_sources(cfg)
    stale = [f.fire_id for f in fires.itertuples(index=False) if not dataset.is_finished(f, build_tag(f, owned[f.fire_id], cfg, sources), cfg)]
    stale += [f"{f} (severity)" for f in fires["fire_id"] if testset.read_severity(f, cfg) is None]
    if stale:
        raise ValueError(f"Test data are missing or out of date: {stale}")
    fitted, rules = evaluation.load_frozen_model(cfg), evaluation.frozen_rules(cfg)
    counts, summary = write_scores(fires, lambda f: evaluation.predict(fitted, f.fire_id, cfg), rules, folder, cfg.paths.figures / "phase_08" / "test", cfg)
    return {"scored_utc": now(), "rules": asdict(rules), "frozen_utc": frozen["frozen_utc"], "verdict": evaluation.verdict(counts, summary, cfg)}


def pytest_counts(junit_files: list[Path]) -> dict:
    suites = [suite for path in junit_files for suite in ET.parse(path).getroot().iter("testsuite")]
    count = lambda *names: sum(int(suite.get(name)) for suite in suites for name in names)  # noqa: E731
    total, failed, skipped = count("tests"), count("failures", "errors"), count("skipped")
    return {"total": total, "passed": total - failed - skipped, "failed": failed, "skipped": skipped}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--step", choices=["rehearse", "freeze", "select", "build", "audit", "score"])
    parser.add_argument("--hold", nargs="*", default=[], help="select: fires that get no composite until a decision is made")
    parser.add_argument("--final-run", action="store_true", help="score: needed, because the test set is scored once")
    parser.add_argument("--junit-xml", type=Path, nargs="+", help="one or more files; the counts are added up")
    args = parser.parse_args()
    if not args.step and not args.junit_xml:
        parser.error("give --step or --junit-xml")
    cfg = load_config()
    target = cfg.paths.metrics / ("phase_08.json" if args.step == "score" else "phase_08_data.json")
    new = {}
    if args.step in ("rehearse", "audit", "score"):
        key, found = {"rehearse": ("rehearsal", rehearse), "audit": ("test_data", audit), "score": ("test", lambda c: score(c, args.final_run))}[args.step]
        new[key] = {"generated_utc": now(), "area_crs": cfg.area_crs, **found(cfg)}
    elif args.step == "select":
        return select(cfg, set(args.hold))
    elif args.step:
        return {"freeze": freeze, "build": build}[args.step](cfg)
    if args.junit_xml:
        new["pytest"] = pytest_counts(args.junit_xml)
    metrics = (json.loads(target.read_text()) if target.exists() else {"phase": PHASE}) | new
    target.write_text(json.dumps(metrics, indent=2, allow_nan=False) + "\n")
    print(f"Wrote {target.relative_to(cfg.repo_root)}")


if __name__ == "__main__":
    main()
