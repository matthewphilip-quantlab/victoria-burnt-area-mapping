"""Phase 8 (final evaluation).

Part A, no score on the test set:
  python scripts/run_phase_08.py --step known       # rehearsal 1: the scoring code against the numbers of Phases 5 and 6
  python scripts/run_phase_08.py --step dress       # rehearsal 2: the whole test pipeline on another shire
  python scripts/run_phase_08.py --step freeze      # record the hashes of rules, scoring code and model
  # set test_lock: false in configs/config.yaml
  python scripts/run_phase_08.py --step select      # test fires, end dates, scene log, downloads, figures to inspect
  # inspect reports/figures/phase_08/images and record each image in reports/phase_08/visual_log.csv, then select again
  python scripts/run_phase_08.py --step build       # public land, BurnCube, features, labels and layers
  python scripts/run_phase_08.py --step audit       # check the saved test data, write reports/metrics/phase_08_part_a.json
Part B:
  # set evaluation.scores_locked: false in configs/config.yaml
  python scripts/run_phase_08.py --step score       # once: refuses when a result exists or anything frozen has changed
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

from victoria_burnt import benchmark, dataset, evaluation, hotspots, imagery, labels, testset
from victoria_burnt.areas import OpenTestArea, load_test_aoi
from victoria_burnt.baseline import COUNTS
from victoria_burnt.benchmark import NO_DATA
from victoria_burnt.config import Config, assert_scores_unlocked, load_config
from victoria_burnt.download import DownloadError, download_source, read_provenance
from victoria_burnt.evaluation import ALL, BASELINE, DEA, DEA_DATA, DEA_SEVERE, FILTERED, LABEL, MODEL, REFERENCE
from victoria_burnt.imagery import POST, PRE
from victoria_burnt.rasterise import BURNT, IGNORE, TEST_REASONS, UNBURNT

PHASE = 8
# Raise this when the code changes what the test data hold.
BUILD_VERSION = 1
# The files that decide a score. Fetching code may still be fixed after the test set is opened, these may not.
FROZEN_CODE = ["baseline.py", "benchmark.py", "dataset.py", "evaluation.py", "features.py", "model.py", "rasterise.py", "testset.py"]
DROPPED = ["fire_id", "name", "area_ha", "reason"]
VISUAL_COLUMNS = ["fire_id", "role", "date", "verdict", "reason"]


def out_dir(cfg: Config) -> Path:
    path = cfg.paths.reports / "phase_08"
    path.mkdir(exist_ok=True)
    return path


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


# --- steps shared by the rehearsal and the test set -------------------------------------------


def to_score(region: labels.Region, cfg: Config) -> tuple[gpd.GeoDataFrame, list[dict]]:
    """The test fires that get their own images, and the others with the reason. Their burnt land stays in the label."""
    events, dropped = region.events[region.events["is_test"]], []
    for reason, bad in (
        ("no start date, so no image window", events["start_date"].isna()),
        (f"below {cfg.min_fire_area_ha} ha inside the Test AOI", events["area_ha"] < cfg.min_fire_area_ha),
    ):
        dropped += [{"fire_id": e.fire_id, "name": e.name, "area_ha": round(e.area_ha, 1), "reason": reason} for e in events[bad].itertuples(index=False)]
        events = events[~bad]
    return events.reset_index(drop=True), dropped


def timed(function, fires, workers: int, label: str) -> list:
    def run(fire):
        start = time.time()
        result = function(fire)
        print(f"{label} {fire.fire_id}: {time.time() - start:.0f} s", flush=True)
        return result

    with ThreadPoolExecutor(workers) as pool:
        return list(pool.map(run, fires.itertuples(index=False)))


def pick_images(fires, aoi, rejected: dict, cfg: Config) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """End dates, scene log and the pair per fire (C2, C6). Downloads the chosen images."""
    imagery.configure_access(cfg)
    ends_table = hotspots.end_dates(fires, aoi, cfg)
    ends = dict(zip(ends_table["fire_id"], ends_table["end_date"]))
    scenes = pd.concat(timed(lambda f: imagery.fire_scenes(f, ends[f.fire_id], aoi, cfg), fires, cfg.imagery.search_workers, "scenes"), ignore_index=True)
    scenes = imagery.decide(scenes, rejected, cfg)
    pairs = imagery.selected_pairs(scenes)

    def images(fire) -> None:
        for role in (PRE, POST) if fire.fire_id in pairs.index else ():
            imagery.download_image(fire, role, pairs.loc[fire.fire_id, role], aoi, cfg)

    timed(images, fires, cfg.imagery.download_workers, "images")
    return ends_table, scenes, pairs.rename(columns={PRE: "pre_date", POST: "post_date"})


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


def write_scores(fires, probabilities, rules: dict, folder: Path, figures: Path, cfg: Config) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Counts, summary and figures of one scoring run."""
    folder.mkdir(parents=True, exist_ok=True)
    parts = []
    for fire in fires.itertuples(index=False):
        start = time.time()
        values = probabilities(fire)
        parts.append(evaluation.score_fire(fire, values, rules[fire.fire_id], cfg))
        evaluation.plot_maps(fire, values, rules[fire.fire_id], figures / f"errors_{fire.fire_id}.jpg", cfg)
        print(f"scored {fire.fire_id}: {time.time() - start:.0f} s", flush=True)
    counts = pd.concat(parts, ignore_index=True)
    summary = evaluation.summarise(counts, cfg)
    counts.to_csv(folder / "counts.csv", index=False)
    summary.round(4).to_csv(folder / "summary.csv", index=False)
    evaluation.plot_fires(counts, figures / "iou_per_fire.png", cfg)
    return counts, summary


# --- rehearsal --------------------------------------------------------------------------------


def public_land(fires, aoi, cfg: Config) -> tuple[gpd.GeoDataFrame, list[str]]:
    """PLM25 around training fires. A fire whose public land reaches into the locked Test AOI is refused and listed."""
    parts, refused = [], []
    for fire in fires.itertuples(index=False):
        try:
            parts.append(benchmark.read_public_land(shapely.box(*imagery.fire_geobox(fire.geometry, cfg).boundingbox), aoi, cfg)[0])
        except DownloadError as error:
            print(f"public land {fire.fire_id}: {error}")
            refused.append(fire.fire_id)
    return pd.concat(parts, ignore_index=True), refused


def check_known_scores(cfg: Config) -> dict:
    """The scoring code against the committed numbers of Phases 5 and 6 and the source check, on the 2019-20 training fires."""
    aoi, fires = load_test_aoi(cfg), dataset.load_phase_4_fires(cfg)
    fires = fires[fires["season"] == cfg.test.season].reset_index(drop=True)
    land, refused = public_land(fires, aoi, cfg)
    none = gpd.GeoDataFrame({"season": [], "start": pd.to_datetime([])}, geometry=[], crs=cfg.area_crs)
    burnt = gpd.GeoDataFrame({"season": labels.season_end_year(cfg.test.season), "start": pd.to_datetime(fires["start_date"])}, geometry=fires.geometry, crs=cfg.area_crs)
    region = labels.Region(fires, burnt, none, shapely.union_all(labels.load_lga(cfg).geometry.to_numpy()), aoi)
    owned = testset.own_pixels(fires, cfg)
    imagery.configure_access(cfg)
    timed(lambda f: testset.download_burncube(f, aoi, cfg), fires, cfg.imagery.download_workers, "burncube")
    boxes = shapely.box(*np.array([imagery.fire_geobox(g, cfg).boundingbox for g in fires.geometry]).T)
    n_owned, n_joined, n_boxes = (round(v) for v in (sum(m.sum() for m in owned.values()), shapely.union_all(boxes).area / cfg.resolution_m**2, shapely.area(boxes).sum() / cfg.resolution_m**2))
    for fire in fires.itertuples(index=False):
        grid = imagery.fire_geobox(fire.geometry, cfg)
        # Phases 5 and 6 scored whole boxes, so for this comparison a fire keeps the pixels it shares with another box.
        testset.write_layers(fire, np.ones(grid.shape, dtype=bool), testset.public_mask(land, grid), testset.label_masks(fire, region, cfg), cfg)

    reports = cfg.paths.reports
    six, five = (pd.read_csv(reports / f"phase_0{n}" / "fire_metrics.csv").set_index("fire_id") for n in (6, 5))
    filtered = pd.read_csv(reports / "phase_06" / "majority_filter.csv").set_index("fire_id")[[f"{c}_filtered" for c in COUNTS]]
    references = pd.read_csv(reports / "phase_05" / "reference_metrics.csv")
    references = references[references["reference"] == f"dnbr_above_{cfg.evaluation.reference_threshold:.2f}"].set_index("fire_id")
    rules = {i: evaluation.Rules(six.loc[i, "threshold"], five.loc[i, "threshold"], cfg.evaluation.reference_threshold) for i in fires["fire_id"]}
    saved = cfg.paths.interim / "phase_06"
    counts, summary = write_scores(
        fires, lambda f: np.load(saved / f"probability_{f.fire_id}.npy"), rules, out_dir(cfg) / "rehearsal", cfg.paths.figures / "phase_08" / "rehearsal", cfg
    )
    ids = fires["fire_id"].tolist()
    got = lambda method: counts[(counts["reference"] == LABEL) & (counts["subset"] == ALL) & (counts["method"] == method)].set_index("fire_id").loc[ids, COUNTS].to_numpy()  # noqa: E731
    expected = {MODEL: six[COUNTS], BASELINE: five[COUNTS], REFERENCE: references[COUNTS], FILTERED: filtered}
    exact = {method: bool((got(method) == table.loc[ids].to_numpy()).all()) for method, table in expected.items()}

    source = json.loads((cfg.paths.metrics / "phase_08_sources.json").read_text())["burncube"]
    cube = counts[(counts["fire_id"] == source["fire_id"]) & (counts["subset"] == DEA_DATA) & (counts["reference"] == LABEL)].set_index("method")
    share = {}
    for method, layer in ((DEA, cfg.burncube.burnt_layer), (DEA_SEVERE, cfg.burncube.second_layer)):
        row, known = cube.loc[method], source["candidate_layers"][layer]
        mine = (round(100 * row["tp"] / (row["tp"] + row["fn"]), 1), round(100 * row["fp"] / (row["fp"] + row["tn"]), 1))
        share[method] = {"found": mine, "same_as_source_check": mine == (known["burnt_pct_of_label_burnt_pixels"], known["burnt_pct_of_label_unburnt_pixels"])}
    overall = counts[(counts["reference"] == LABEL)].pivot_table(index="fire_id", columns=["subset", "method"], values=COUNTS, aggfunc="sum")
    n = lambda subset: sum(overall[c][subset][MODEL] for c in COUNTS)  # noqa: E731
    groups = {g: [s for s in summary["subset"].unique() if s.startswith(g)] for g in ("label edge", "cloud", "NDVI before")}
    parts_add_up = {g: bool((sum(n(s) if (s, MODEL) in overall["tp"].columns else 0 for s in counts["subset"].unique() if s.startswith(g)) == n(ALL)).all()) for g in groups}
    parts_add_up["public and private"] = bool((n("public") + n("private") == n(ALL)).all())
    return {
        "fires": ids, "counts_equal_to_phases_5_and_6": exact, "burncube_shares": share, "subsets_add_up": parts_add_up,
        "ownership": {"pixels_in_boxes": n_boxes, "pixels_in_joined_boxes": n_joined, "pixels_owned": n_owned, "each_pixel_has_one_owner": n_owned == n_joined},
        "public_land_refused": refused,
        "verdict_on_these_fires": evaluation.verdict(counts, summary, cfg),
    }  # fmt: skip


def cached_region(kind: str, cfg: Config, load) -> labels.Region:
    """Reading the raw records takes minutes. The cache is used only for the same label download."""
    path = cfg.paths.interim / "phase_08" / f"region_{kind}.pkl"
    key = [read_provenance(cfg, s)["sha256"] for s in (cfg.sources.fire_history, cfg.sources.lga)]
    key += [cfg.evaluation.rehearsal_lga, asdict(cfg.test)]
    if path.exists():
        saved = pickle.loads(path.read_bytes())
        if saved["key"] == key:
            return saved["region"]
    region = load()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(pickle.dumps({"key": key, "region": region}))
    return region


def dress_rehearsal(cfg: Config) -> dict:
    """The whole test pipeline on another shire of the same season: labels, images, datasets, frozen model, scores."""
    aoi = load_test_aoi(cfg)
    region = cached_region("rehearsal", cfg, lambda: labels.load_rehearsal_region(cfg))
    base = cfg.paths.interim / "phase_08" / "rehearsal"  # fetched again, so that nothing of Phases 3 and 4 is reused or changed
    own_cfg = replace(cfg, paths=replace(cfg.paths, raw=base / "raw", interim=base / "interim", processed=base / "processed"))
    fires, dropped = to_score(region, cfg)
    ends, scenes, pairs = pick_images(fires, aoi, {}, own_cfg)
    fires = fires.merge(pairs, left_on="fire_id", right_index=True)
    land, refused = public_land(fires, aoi, cfg)
    sources = [read_provenance(cfg, s)["sha256"] for s in (cfg.sources.fire_history, cfg.sources.lga)]
    build_all(fires, region, land, aoi, own_cfg, sources)
    fitted, rules = evaluation.load_frozen_model(cfg), evaluation.frozen_rules(cfg)
    counts, summary = write_scores(
        fires, lambda f: evaluation.predict(fitted, f.fire_id, own_cfg), {i: rules for i in fires["fire_id"]},
        out_dir(cfg) / "dress_rehearsal", cfg.paths.figures / "phase_08" / "dress_rehearsal", own_cfg,
    )  # fmt: skip
    before = pd.read_csv(cfg.paths.reports / "phase_03" / "image_pairs.csv").set_index("fire_id")
    known = [i for i in fires["fire_id"] if i in before.index]
    chosen, end = fires.set_index("fire_id"), ends.set_index("fire_id")["end_date"].astype(str)
    same = {}
    for fire_id in known:
        (a, _), (b, reason) = dataset.read_labels(fire_id, cfg), dataset.read_labels(fire_id, own_cfg)
        names = evaluation.model.feature_names(cfg)
        equal = np.array_equal(dataset.read_features(fire_id, names, cfg), dataset.read_features(fire_id, names, own_cfg), equal_nan=True)
        same[fire_id] = {
            "same_dates": bool((chosen.loc[fire_id, ["pre_date", "post_date"]] == before.loc[fire_id, ["pre_date", "post_date"]]).all()),
            "same_end_date": end[fire_id] == before.loc[fire_id, "end_date"], "same_features": equal,
            "labels_that_differ": int((a != b).sum()), "of_these_other_bushfires_now_labelled": int(((a != b) & (a == IGNORE)).sum()),
        }  # fmt: skip
    return {
        "shire": cfg.evaluation.rehearsal_lga, "fires": fires["fire_id"].tolist(), "dropped": dropped, "public_land_refused": refused,
        "n_events_in_box": len(region.events), "compared_with_phases_3_and_4": same,
        "scores_are_not_validation_scores": "the frozen model was trained on these fires", "verdict": evaluation.verdict(counts, summary, cfg),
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
    path = out_dir(cfg) / "frozen_rules.json"
    if not cfg.test_lock:
        raise ValueError("The rules are frozen before the test set is opened: test_lock must be true")
    if path.exists():
        raise ValueError(f"{path.name} exists: the rules are frozen once")
    path.write_text(json.dumps({"frozen_utc": now(), "test_lock": cfg.test_lock, "scores_locked": cfg.evaluation.scores_locked, **frozen_state(cfg)}, indent=2) + "\n")
    print(f"Wrote {path.relative_to(cfg.repo_root)}")


def assert_frozen(cfg: Config) -> dict:
    saved = json.loads((out_dir(cfg) / "frozen_rules.json").read_text())
    changed = [name for name, value in frozen_state(cfg).items() if saved[name] != value]
    if changed:
        raise ValueError(f"Changed since the rules were frozen: {changed}")
    return saved


# --- test data --------------------------------------------------------------------------------


def test_region(cfg: Config) -> tuple[labels.Region, OpenTestArea]:
    aoi = OpenTestArea(load_test_aoi(cfg), PHASE, cfg)  # raises while the test set is locked
    assert_frozen(cfg)
    return cached_region("test", cfg, lambda: labels.load_test_region(PHASE, cfg)), aoi


def read_visual_log(cfg: Config) -> pd.DataFrame:
    path = out_dir(cfg) / "visual_log.csv"
    log = pd.read_csv(path, dtype=str) if path.exists() else pd.DataFrame(columns=VISUAL_COLUMNS)
    if list(log.columns) != VISUAL_COLUMNS or log.isna().any().any() or log.duplicated(["fire_id", "role", "date"]).any():
        raise ValueError(f"visual_log.csv needs the columns {VISUAL_COLUMNS}, no blanks and one row per image")
    return log


def select(cfg: Config) -> None:
    region, aoi = test_region(cfg)
    out, log = out_dir(cfg), read_visual_log(cfg)
    fires, dropped = to_score(region, cfg)
    rejects = log[log["verdict"] == imagery.VERDICT_REJECT]
    rejected = dict(zip(zip(rejects["fire_id"], rejects["role"], rejects["date"]), rejects["reason"]))
    ends, scenes, pairs = pick_images(fires, aoi, rejected, cfg)
    scenes.round(3)[imagery.SCENE_COLUMNS].to_csv(out / "scene_log.csv", index=False)
    ends.to_csv(out / "fire_end_dates.csv", index=False)
    pd.DataFrame(region.events.drop(columns="geometry")).round({"area_ha": 1}).to_csv(out / "events_in_aoi.csv", index=False)
    end = dict(zip(ends["fire_id"], ends["end_date"]))
    rows, seen = [], set(zip(log["fire_id"], log["role"], log["date"]))
    for fire in fires.itertuples(index=False):
        if fire.fire_id not in pairs.index:
            dropped.append({"fire_id": fire.fire_id, "name": fire.name, "area_ha": round(fire.area_ha, 1), "reason": imagery.missing_reason(scenes, fire.fire_id, cfg)})
            continue
        days = {PRE: pairs.loc[fire.fire_id, "pre_date"], POST: pairs.loc[fire.fire_id, "post_date"]}
        stats = imagery.check_pair(fire, end[fire.fire_id], days, cfg)
        height, width = imagery.fire_geobox(fire.geometry, cfg).shape
        rows.append(
            {"fire_id": fire.fire_id, "name": fire.name, "area_ha": round(fire.area_ha, 1), "start_date": fire.start_date, "end_date": end[fire.fire_id],
             "pre_date": days[PRE], "post_date": days[POST],
             **{f"{r}_{k}": round(stats[r][k], 2) for r in stats for k in ("clear_pct_polygon", "clear_pct_bbox")}, "width_px": width, "height_px": height}
        )  # fmt: skip
        new = [f"{role} {day}" for role, day in days.items() if (fire.fire_id, role, day) not in seen]
        if new:
            imagery.plot_images(fire, list(days.items()), cfg.paths.figures / "phase_08" / "images" / f"{fire.fire_id}.jpg", cfg)
            print(f"TO INSPECT {fire.fire_id}: {', '.join(new)}")
    pd.DataFrame(rows).to_csv(out / "image_pairs.csv", index=False)
    pd.DataFrame(dropped, columns=DROPPED).to_csv(out / "dropped_fires.csv", index=False)
    print(f"{len(rows)} fires with a pair, {len(dropped)} without")


def test_fires(region: labels.Region, cfg: Config) -> gpd.GeoDataFrame:
    """The test fires with a pair that passed the visual check."""
    pairs, log = pd.read_csv(out_dir(cfg) / "image_pairs.csv", dtype={"pre_date": str, "post_date": str}), read_visual_log(cfg)
    accepted = set(zip(*(log.loc[log["verdict"] != imagery.VERDICT_REJECT, c] for c in ("fire_id", "role", "date"))))
    missing = [(p.fire_id, role) for p in pairs.itertuples() for role in (PRE, POST) if (p.fire_id, role, getattr(p, f"{role}_date")) not in accepted]
    if missing:
        raise ValueError(f"These images have no verdict in visual_log.csv: {missing}")
    fires = region.events.merge(pairs[["fire_id", "pre_date", "post_date"]], on="fire_id", validate="one_to_one")
    if len(fires) != len(pairs):
        raise ValueError("image_pairs.csv lists a fire that is not in the test region")
    return fires


def test_sources(cfg: Config) -> list[str]:
    return [read_provenance(cfg, s)["sha256"] for s in (cfg.sources.fire_history, cfg.sources.lga, cfg.sources.plm25)]


def build(cfg: Config) -> None:
    region, aoi = test_region(cfg)
    fires = test_fires(region, cfg)
    download_source(cfg, cfg.sources.plm25)
    land = labels._read_pages(cfg, cfg.sources.plm25.folder, cfg.labels.columns.geometry)
    land = land[land.intersects(aoi.polygon)].reset_index(drop=True)
    build_all(fires, region, land, aoi, cfg, test_sources(cfg))


def audit(cfg: Config) -> dict:
    """Check the saved test data and count its pixels. Label and image facts only: no model, baseline or BurnCube value is used."""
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
            cube = list(src.descriptions)
            count = src.read(cube.index(cfg.burncube.count_layer) + 1)
        burnt, unburnt = own & (label == BURNT), own & (label == UNBURNT)
        inside = imagery.polygon_mask(testset.label_masks(fire, region, cfg)["burnt"], imagery.fire_geobox(fire.geometry, cfg))
        rows.append(
            {
                "fire_id": fire.fire_id, "name": fire.name, "own_pixels": int(own.sum()), "burnt": int(burnt.sum()), "unburnt": int(unburnt.sum()),
                "ignored": int((own & (label == IGNORE)).sum()), **{f"ignored_{n}": int((own & (reason == c)).sum()) for n, c in TEST_REASONS.items()},
                "label_ha_before_masking": round(int((own & inside & (reason != TEST_REASONS["outside_victoria"])).sum()) * pixel_ha, 1),
                "label_ha": round(int(burnt.sum()) * pixel_ha, 1), "burnt_outside_pair": int((burnt & (layers["outside_pair"] == 1)).sum()),
                "burnt_public": int((burnt & (layers["public"] == 1)).sum()), "unburnt_public": int((unburnt & (layers["public"] == 1)).sum()),
                "burncube_pixels_without_data": int((count < cfg.burncube.min_observations).sum()), "burncube_layers": " ".join(cube),
            }
        )  # fmt: skip
    table = pd.DataFrame(rows)
    table.to_csv(out / "dataset_summary.csv", index=False)
    if (table["burnt"] + table["unburnt"] + table["ignored"] != table["own_pixels"]).any():
        raise ValueError("Pixel counts do not add up")
    boxes = shapely.union_all([shapely.box(*imagery.fire_geobox(g, cfg).boundingbox) for g in fires.geometry])
    if int(table["own_pixels"].sum()) != round(boxes.area / cfg.resolution_m**2):
        raise ValueError("The owned pixels are not the joined boxes counted once")
    label_all = shapely.union_all(region.bushfires.geometry.to_numpy()).intersection(aoi.polygon).intersection(region.victoria)
    dropped = pd.read_csv(out / "dropped_fires.csv")
    lost = region.events[region.events["fire_id"].isin(dropped["fire_id"])]
    total = table.drop(columns=["fire_id", "name", "burncube_layers"]).sum()
    ha = lambda geometry: round(geometry.area / labels.M2_PER_HA, 1)  # noqa: E731
    return {
        "test_lock": cfg.test_lock, "scores_locked": cfg.evaluation.scores_locked, "frozen_rules_unchanged": bool(assert_frozen(cfg)),
        "events_in_aoi": len(region.events), "test_events": int(region.events["is_test"].sum()),
        "fires_with_pair": len(fires), "fires_without_pair": len(dropped),
        "area_of_fires_without_pair_ha": round(float(lost["area_ha"].sum()), 1), "area_of_fires_with_pair_ha": round(float(fires["area_ha"].sum()), 1),
        "label_in_aoi_ha": ha(label_all), "label_inside_scored_boxes_ha": ha(label_all.intersection(boxes)),
        "label_inside_scored_boxes_pct": round(100 * label_all.intersection(boxes).area / label_all.area, 1),
        "scored_boxes_share_of_aoi_pct": round(100 * boxes.area / aoi.polygon.area, 1),
        "totals": {k: float(v) if k.endswith("_ha") or "ha_" in k else int(v) for k, v in total.items()},
        "burnt_outside_pair_pct": round(100 * total["burnt_outside_pair"] / total["burnt"], 2),
        "public_share_of_burnt_pct": round(100 * total["burnt_public"] / total["burnt"], 1),
        "n_images_rejected_by_eye": int((read_visual_log(cfg)["verdict"] == imagery.VERDICT_REJECT).sum()),
        "plm25": {k: v for k, v in read_provenance(cfg, cfg.sources.plm25).items() if k in ("sha256", "downloaded_utc", "n_records", "licence")},
    }  # fmt: skip


# --- Part B -----------------------------------------------------------------------------------


def score(cfg: Config) -> dict:
    """The only step that scores the test set, and it runs once."""
    assert_scores_unlocked(PHASE, cfg)
    frozen, folder = assert_frozen(cfg), out_dir(cfg) / "test"
    if folder.exists():
        raise ValueError(f"{folder.relative_to(cfg.repo_root)} exists: the test set is scored once")
    region, _ = test_region(cfg)
    fires = test_fires(region, cfg)
    owned, sources = testset.own_pixels(fires, cfg), test_sources(cfg)
    stale = [f.fire_id for f in fires.itertuples(index=False) if not dataset.is_finished(f, build_tag(f, owned[f.fire_id], cfg, sources), cfg)]
    if stale:
        raise ValueError(f"Test data are missing or out of date: {stale}")
    fitted, rules = evaluation.load_frozen_model(cfg), evaluation.frozen_rules(cfg)
    counts, summary = write_scores(
        fires, lambda f: evaluation.predict(fitted, f.fire_id, cfg), {i: rules for i in fires["fire_id"]}, folder, cfg.paths.figures / "phase_08" / "test", cfg
    )
    return {"scored_utc": now(), "rules": asdict(rules), "frozen_utc": frozen["frozen_utc"], "verdict": evaluation.verdict(counts, summary, cfg)}


def pytest_counts(junit_files: list[Path]) -> dict:
    suites = [suite for path in junit_files for suite in ET.parse(path).getroot().iter("testsuite")]
    count = lambda *names: sum(int(suite.get(name)) for suite in suites for name in names)  # noqa: E731
    total, failed, skipped = count("tests"), count("failures", "errors"), count("skipped")
    return {"total": total, "passed": total - failed - skipped, "failed": failed, "skipped": skipped}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--step", choices=["known", "dress", "freeze", "select", "build", "audit", "score"])
    parser.add_argument("--junit-xml", type=Path, nargs="+", help="one or more files; the counts are added up")
    args = parser.parse_args()
    if not args.step and not args.junit_xml:
        parser.error("give --step or --junit-xml")
    cfg = load_config()
    target = cfg.paths.metrics / ("phase_08.json" if args.step == "score" else "phase_08_part_a.json")
    steps = {
        "known": ("rehearsal_known_scores", check_known_scores), "dress": ("rehearsal_other_shire", dress_rehearsal),
        "audit": ("test_data", audit), "score": ("test", score),
    }  # fmt: skip
    new = {}
    if args.step in steps:
        key, function = steps[args.step]
        new[key] = {"generated_utc": now(), "area_crs": cfg.area_crs, **function(cfg)}
    elif args.step:
        {"freeze": freeze, "select": select, "build": build}[args.step](cfg)
        return
    if args.junit_xml:
        new["pytest"] = pytest_counts(args.junit_xml)
    metrics = (json.loads(target.read_text()) if target.exists() else {"phase": PHASE}) | new
    target.write_text(json.dumps(metrics, indent=2, allow_nan=False) + "\n")
    print(f"Wrote {target.relative_to(cfg.repo_root)}")


if __name__ == "__main__":
    main()
