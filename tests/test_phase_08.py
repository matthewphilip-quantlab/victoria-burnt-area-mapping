"""Phase 8 checks: the two locks, the test labels, one owner per pixel, and the counts behind every score."""

from __future__ import annotations

import importlib.util
import json
from dataclasses import replace

import geopandas as gpd
import numpy as np
import pandas as pd
import pytest
import shapely

from victoria_burnt import baseline, dataset, evaluation, hotspots, imagery, labels, testset
from victoria_burnt.areas import OpenTestArea, assert_outside_test_aoi, request_boxes
from victoria_burnt.baseline import COUNTS
from victoria_burnt.benchmark import NO_DATA
from victoria_burnt.config import TestSetLockedError, assert_scores_unlocked, load_config
from victoria_burnt.evaluation import ALL, BASELINE, DEA, DEA_DATA, DEA_SEVERE, FILTERED, LABEL, METHODS, MODEL, REFERENCE
from victoria_burnt.features import feature_names
from victoria_burnt.rasterise import BURNT, IGNORE, REASONS, TEST_REASONS, UNBURNT

CFG = load_config()
LOCKED = replace(CFG, test_lock=True)
OPEN = replace(CFG, test_lock=False)
X, Y = 1_000_000, -4_000_000


def load_script():
    spec = importlib.util.spec_from_file_location("run_phase_08", CFG.repo_root / "scripts" / "run_phase_08.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


SCRIPT = load_script()


def square(x, y, size):
    return shapely.box(X + x, Y + y, X + x + size, Y + y + size)


def table(**columns):
    geometry = columns.pop("geometry")
    return gpd.GeoDataFrame(columns, geometry=geometry, crs=CFG.area_crs)


# --- locks ------------------------------------------------------------------------------------


def test_the_open_area_cannot_be_made_while_the_test_set_is_locked():
    with pytest.raises(TestSetLockedError):
        OpenTestArea(square(0, 0, 100), 8, LOCKED)
    with pytest.raises(TestSetLockedError):
        OpenTestArea(square(0, 0, 100), 7, OPEN)
    with pytest.raises(TestSetLockedError):
        labels.load_test_region(8, LOCKED)


def test_only_the_open_area_lifts_the_guard():
    aoi, inside = square(0, 0, 50_000), square(10_000, 10_000, 1_000)
    with pytest.raises(TestSetLockedError):
        assert_outside_test_aoi(inside, aoi, "test")
    area = OpenTestArea(aoi, 8, OPEN)
    assert_outside_test_aoi(inside, area, "test")
    assert len(request_boxes(inside, area, CFG, CFG.hotspots.source_crs)) == 1
    with pytest.raises(ValueError):
        assert_outside_test_aoi(shapely.Polygon(), area, "test")
    point = gpd.GeoSeries([inside.centroid], crs=CFG.area_crs).to_crs(CFG.hotspots.source_crs).iloc[0]
    raw = pd.DataFrame({"id": [1], "longitude": [point.x], "latitude": [point.y], "sensor": ["VIIRS"], "datetime": ["2020-01-01T00:00:00"]})
    assert len(hotspots.select_detections(raw, inside, area, CFG)) == 1
    assert len(hotspots.select_detections(raw, inside, aoi, CFG)) == 0


def test_scores_need_both_locks_open(monkeypatch):
    closed, both_open = (replace(OPEN, evaluation=replace(CFG.evaluation, scores_locked=value)) for value in (True, False))
    with pytest.raises(TestSetLockedError, match="Scores"):
        assert_scores_unlocked(8, closed)
    with pytest.raises(TestSetLockedError):
        assert_scores_unlocked(8, replace(both_open, test_lock=True))
    assert_scores_unlocked(8, both_open)
    monkeypatch.setattr(SCRIPT, "assert_frozen", lambda cfg: pytest.fail("the lock comes first"))
    with pytest.raises(TestSetLockedError, match="Scores"):
        SCRIPT.score(closed)


def test_the_frozen_rules_are_those_of_the_prd_and_of_phases_5_and_6():
    rules = evaluation.frozen_rules(CFG)
    assert (rules.model, rules.baseline, rules.reference) == (0.60, 0.07, 0.10)
    five, six = (json.loads((CFG.paths.metrics / f"phase_0{n}.json").read_text()) for n in (5, 6))
    frozen = six["frozen_model_for_phase_8"]
    assert five["frozen_baseline_for_phase_8"]["threshold"] == rules.baseline
    assert (frozen["threshold"], frozen["sha256"]) == (rules.model, CFG.evaluation.model_sha256)
    assert frozen["file"].endswith(CFG.evaluation.model_file) and frozen["features"] == feature_names(CFG)
    assert (CFG.model.majority_window, CFG.evaluation.area_error_target_pct) == (5, 15)
    with pytest.raises(evaluation.EvaluationError):
        evaluation.load_frozen_model(replace(CFG, evaluation=replace(CFG.evaluation, model_sha256="0" * 64)))


def test_the_frozen_state_ignores_the_locks_and_notices_a_rule():
    state = SCRIPT.frozen_state(CFG)
    flipped = replace(CFG, test_lock=not CFG.test_lock, evaluation=replace(CFG.evaluation, scores_locked=not CFG.evaluation.scores_locked))
    assert SCRIPT.frozen_state(flipped) == state
    changed = replace(CFG, evaluation=replace(CFG.evaluation, model_threshold=0.59))
    assert SCRIPT.frozen_state(changed)["config_without_locks"] != state["config_without_locks"]


# --- labels (C1) ------------------------------------------------------------------------------


def record(rid, geometry, **changes):
    row = {
        "globalid": rid, "firekey": rid, "fire_no": "1", "name": rid, "firetype": "Bushfire", "season": 2020, "start_date": "2020-01-01Z",
        "dse_id": "0", "cfa_id": "0", "event_id": f"2020-{rid}", "geometry": geometry,
    }  # fmt: skip
    return row | changes


def region():
    rows = [
        record("TEST", square(0, 0, 4_000)),
        record("TEST2", square(3_000, 0, 6_000), event_id="2020-TEST"),  # same fire: dissolved, the overlap counts once
        record("NEAR", square(11_000, 0, 2_000), start_date="2020-03-01Z"),  # in the AOI, not in the shire
        record("FAR", square(90_000, 0, 2_000)),
        record("PLANNED", square(0, 7_000, 1_000), firetype="Burn"),
        record("OLD", square(0, 9_000, 1_000), season=2015, start_date="2015-01-01Z"),
        record("UNDATED", square(2_000, 7_000, 1_000), firetype="Burn", start_date=None),
    ]
    records = gpd.GeoDataFrame(rows, crs=CFG.area_crs)
    lga = gpd.GeoDataFrame({"lga_name": [CFG.test.lga.upper(), "OTHER"]}, geometry=[square(-1_000, -5_000, 9_000), square(8_000, -5_000, 20_000)], crs=CFG.area_crs)
    test = labels.identify_test_fires(records, lga, CFG)
    return labels.region_labels(records, lga, test, CFG), test


def test_every_bushfire_of_the_season_in_the_aoi_is_burnt():
    found, test = region()
    assert test.test_ids == ("TEST", "TEST2")
    events = found.events.set_index("fire_id")
    assert events["is_test"].to_dict() == {"2020-NEAR": False, "2020-TEST": True}
    assert events.loc["2020-TEST", "area_ha"] == pytest.approx((4_000**2 + 6_000**2 - 1_000 * 4_000) / 10_000)
    assert len(found.bushfires) == 3 and len(found.others) == 3
    fires, dropped = SCRIPT.to_score(found, CFG)
    assert fires["fire_id"].tolist() == ["2020-TEST"] and dropped == []
    fires, dropped = SCRIPT.to_score(replace(found, events=found.events.assign(area_ha=499.9)), CFG)
    assert len(fires) == 0 and "below 500 ha" in dropped[0]["reason"]


def test_label_masks_follow_c1_and_c7():
    found, _ = region()
    fire = found.events[found.events["is_test"]].assign(geometry=[shapely.box(X, Y, X + 14_000, Y + 11_000)], pre_date="2019-12-20", post_date="2020-02-01")
    fire = next(fire.itertuples(index=False))
    masks = testset.label_masks(fire, found, CFG)
    at = lambda name, x, y: bool(masks[name][-1 - int(y // 20), int(x // 20)])  # noqa: E731
    inside = imagery.polygon_mask(masks["burnt"], imagery.fire_geobox(fire.geometry, CFG))
    assert inside.sum() == (4_000**2 + 6_000**2 - 1_000 * 4_000 + 2_000**2) / 400  # the fire and its neighbour
    assert at("outside_pair", 12_000, 1_000) and not at("outside_pair", 5_000, 1_000)  # the neighbour started after the post image
    assert at("other_burnt", 500, 7_500) and at("other_burnt", 2_500, 7_500)  # planned burn, and one without a date
    assert not at("other_burnt", 500, 9_500)  # an old fire
    assert not at("outside_victoria", 5_000, 1_000)
    assert at("outside_victoria", 5_000, 5_000) and not at("outside_victoria", 12_000, 5_000)  # no shire at 5 km, the second shire at 12 km
    assert masks["edge_m"][-1 - 100, 100] == pytest.approx(2_000, abs=20)  # 2 km from the west and south edge


def test_outside_victoria_has_the_highest_priority():
    from victoria_burnt.rasterise import label_classes

    masks = {name: np.array([[True, False]]) for name in TEST_REASONS}
    label, reason = label_classes(np.array([[True, True]]), masks, TEST_REASONS)
    assert label.tolist() == [[IGNORE, BURNT]] and reason.tolist() == [[TEST_REASONS["outside_victoria"], 0]]
    assert set(TEST_REASONS) - set(REASONS) == {"outside_victoria"} and len(set(TEST_REASONS.values())) == len(TEST_REASONS)


# --- one owner per pixel ----------------------------------------------------------------------


def test_every_pixel_of_overlapping_boxes_has_exactly_one_owner():
    bent = shapely.union_all([square(0, 0, 1_000), shapely.box(X, Y, X + 6_000, Y + 400)])
    fires = table(fire_id=["A", "B", "C"], area_ha=[300.0, 400.0, 100.0], geometry=[bent, square(2_000, 200, 3_000), square(20_000, 0, 400)])
    owned = testset.own_pixels(fires, CFG)
    boxes = {f.fire_id: imagery.fire_geobox(f.geometry, CFG) for f in fires.itertuples()}
    joined = shapely.union_all([shapely.box(*b.boundingbox) for b in boxes.values()])
    assert sum(int(m.sum()) for m in owned.values()) == joined.area / 400
    assert owned["C"].all()
    inside = {f.fire_id: imagery.polygon_mask(f.geometry, boxes[f.fire_id]) for f in fires.itertuples()}
    assert owned["B"][inside["B"]].all()  # both polygons hold some pixels: the larger fire keeps them
    assert not owned["A"][inside["A"]].all()
    row = -1 - 700 // 20  # 700 m above the lower edge of A's box
    assert owned["A"][row, 1_100 // 20]  # 100 m from A, 900 m from B
    assert not owned["A"][row, 4_500 // 20]  # inside B


# --- counts -----------------------------------------------------------------------------------


@pytest.fixture()
def scene(tmp_path):
    """One 40 x 40 pixel fire with known features, labels, layers and BurnCube files."""
    cfg = replace(CFG, paths=replace(CFG.paths, interim=tmp_path / "interim", processed=tmp_path / "processed"))
    fire = next(table(fire_id=["F"], name=["F"], area_ha=[64.0], pre_date=["2019-12-20"], post_date=["2020-02-01"], geometry=[square(0, 0, 800)]).itertuples(index=False))
    geobox, rng = imagery.fire_geobox(fire.geometry, cfg), np.random.default_rng(1)
    names = feature_names(cfg)
    features = rng.uniform(-0.2, 0.5, (len(names), 40, 40)).astype("float32")
    label = rng.choice([BURNT, UNBURNT, IGNORE], (40, 40), p=(0.4, 0.4, 0.2)).astype("uint8")
    reason = np.where(label == IGNORE, rng.choice([1, 3], (40, 40)), 0).astype("uint8")
    paths = dataset.dataset_paths("F", cfg)
    dataset._write(paths.features, features, names, geobox, np.nan, 3, {})
    dataset._write(paths.labels, np.stack([label, reason]), dataset.LABEL_BANDS, geobox, None, 1, {})
    layers = {"own": rng.random((40, 40)) < 0.8, "public": rng.random((40, 40)) < 0.5, "outside_pair": rng.random((40, 40)) < 0.1, "edge_m": rng.integers(0, 900, (40, 40)).astype(float)}
    testset.write_layers(fire, layers["own"], layers["public"], layers, cfg)
    coarse = imagery.GeoBox((27, 27), imagery.rasterio.Affine(30, 0, X, 0, -30, Y + 810), cfg.area_crs)
    cube = [rng.integers(0, 2, (27, 27)).astype("float32"), rng.integers(0, 2, (27, 27)).astype("float32"), rng.integers(0, 4, (27, 27)).astype("float32")]
    testset._write(testset.folder("F", cfg) / "burncube.tif", cube, testset.burncube_layers(cfg), coarse)
    probabilities = rng.random(int((label != IGNORE).sum())).astype("float32")
    return cfg, fire, label, features[names.index("dnbr")], layers, probabilities


def test_counts_equal_a_plain_recount(scene):
    cfg, fire, label, dnbr, layers, probabilities = scene
    counts = evaluation.score_fire(fire, probabilities, evaluation.frozen_rules(cfg), cfg)
    assert not counts.duplicated(["fire_id", "reference", "subset", "method"]).any()
    rows = counts.set_index(["reference", "subset", "method"])[COUNTS]
    by_model = np.zeros(label.shape, bool)
    by_model[label != IGNORE] = probabilities > np.float32(0.6)

    def recount(burnt, truth, mask):
        pairs = [(bool(b), int(t)) for b, t, m in zip(burnt.ravel(), truth.ravel(), mask.ravel()) if m and t != IGNORE]
        return [pairs.count((True, BURNT)), pairs.count((True, UNBURNT)), pairs.count((False, BURNT)), pairs.count((False, UNBURNT))]

    cube = testset.read_burncube(fire, cfg)[cfg.burncube.burnt_layer]
    has = cube != NO_DATA
    assert 0 < has.sum() < has.size
    own, public = layers["own"], layers["public"]
    for method, burnt in ((MODEL, by_model), (BASELINE, dnbr > np.float32(0.07)), (REFERENCE, dnbr > np.float32(0.10))):
        assert rows.loc[(LABEL, ALL, method)].tolist() == recount(burnt, label, own)
        assert rows.loc[(LABEL, DEA_DATA, method)].tolist() == recount(burnt, label, own & has)
        assert rows.loc[(LABEL, "public", method)].tolist() == recount(burnt, label, own & public)
    assert rows.loc[(LABEL, "in_pair", MODEL)].tolist() == recount(by_model, label, own & ~layers["outside_pair"])
    assert rows.loc[(LABEL, DEA_DATA, DEA)].tolist() == recount(cube == BURNT, label, own & has)
    assert rows.loc[(DEA, DEA_DATA, MODEL)].tolist() == recount(by_model, np.where(label == IGNORE, IGNORE, cube), own & has)
    total = lambda *names: sum(int(rows.loc[(LABEL, n, MODEL)].sum()) for n in names)  # noqa: E731
    for group in ("label edge", "cloud", "NDVI before"):
        names = [n for n in counts["subset"].unique() if n.startswith(group)]
        assert total(*names) == total(ALL) == total("public", "private")


def test_burncube_is_never_scored_where_it_has_no_data(scene):
    cfg, fire, _, _, _, probabilities = scene
    counts = evaluation.score_fire(fire, probabilities, evaluation.frozen_rules(cfg), cfg)
    used = counts[counts["method"].isin([DEA, DEA_SEVERE])]
    assert used["subset"].str.endswith(DEA_DATA).all()
    same = counts[counts["subset"] == DEA_DATA].assign(n=lambda t: t[COUNTS].sum(axis=1))
    assert same["n"].nunique() == 1  # the three-way comparison uses the same pixels for every method
    with pytest.raises(evaluation.EvaluationError, match="probabilities"):
        evaluation.score_fire(fire, probabilities[:-1], evaluation.frozen_rules(cfg), cfg)


def tidy(rows):
    return pd.DataFrame([{"fire_id": f, "reference": LABEL, "subset": ALL, "method": m, **dict(zip(COUNTS, c))} for f, m, c in rows])


def test_summary_and_verdict_by_hand():
    rows = []
    for method in METHODS[:4]:
        better = method in (MODEL, FILTERED)
        rows += [("big", method, (900, 100, 0, 1000) if better else (900, 0, 0, 1100)), ("small", method, (10, 0, 0, 10) if better else (5, 5, 5, 5)), ("bare", method, (0, 3, 0, 7))]
    counts = tidy(rows)
    summary = evaluation.summarise(counts, CFG).set_index("method")
    row = summary.loc[MODEL]
    assert (row["n_fires"], row["n_fires_scored"]) == (3, 2)  # a fire without burnt pixels has no IoU of its own
    assert row["mean_iou"] == pytest.approx((0.9 + 1) / 2)
    assert row["pooled_iou"] == pytest.approx(910 / 1013)
    assert row["difference_pct"] == pytest.approx(100 * 103 / 910)
    found = evaluation.verdict(counts, summary.reset_index(), CFG)
    assert found["beats_baseline_mean_iou"] and not found["beats_baseline_pooled_iou"]
    assert (found["fires_better_than_baseline"], found["fires_scored"]) == (1, 2)
    assert found["area_error_within_target"] and found["area_error_pct"] == pytest.approx(11.32)
    json.dumps(found, allow_nan=False)
    assert baseline.pooled(baseline.fire_scores(["a"], np.array([[910, 103, 0, 0]]), CFG))["iou"] == round(910 / 1013, 4)


# --- scene list from the bucket ---------------------------------------------------------------


def test_tiles_that_cover_a_box():
    box = shapely.box(147.5, -37.6, 148.0, -37.2)
    tiles = imagery.sentinel_tiles(box)
    assert ("55", "HEV") in tiles or ("55", "HEU") in tiles
    zone_54 = imagery.sentinel_tiles(shapely.box(141.1, -38.0, 141.3, -37.8))
    assert ("54", "HWD") in zone_54 and all(len(square) == 3 for _, square in zone_54)


def test_bucket_records_keep_only_the_newest_processing_run(monkeypatch):
    day = imagery.date(2020, 1, 3)
    # (processing run, acquisition time): two runs of one scene, and a second scene of the same tile and date
    scenes = [("20200103T013635", "2020-01-03T00:12:00Z"), ("20200301T000000", "2020-01-03T00:12:00Z"), ("20200103T013635", "2020-01-03T00:12:40Z")]
    files = {f"baseline/ga_s2am_ard_3/55/HFU/2020/01/03/{run}/{n}.stac-item.json": (run, when) for n, (run, when) in enumerate(scenes)}
    other_day = "baseline/ga_s2am_ard_3/55/HFU/2020/01/13/x/x.stac-item.json"

    def answer(url, _cfg):
        if "list-type" in url:
            keys = [*files, other_day] if "55%2FHFU" in url and "ga_s2am" in url else []
            return ("<ListBucketResult xmlns='http://s3.amazonaws.com/doc/2006-03-01/'>" + "".join(f"<Contents><Key>{k}</Key></Contents>" for k in keys) + "</ListBucketResult>").encode()
        key = url.split(".amazonaws.com/")[1]
        run, when = files[key]
        record = {
            "type": "Feature", "stac_version": "1.0.0", "id": key, "geometry": shapely.geometry.mapping(shapely.box(148, -38, 149, -37)), "bbox": [148, -38, 149, -37],
            "properties": {"title": "tile and date", "datetime": when}, "links": [], "assets": {"oa_fmask": {"href": "fmask.tif"}},
        }  # fmt: skip
        return json.dumps(record).encode()

    monkeypatch.setattr(imagery, "_get", answer)
    found = imagery.bucket_items(shapely.box(148.2, -37.8, 148.4, -37.6), day, day, CFG)
    assert sorted(i.assets["oa_fmask"].href.split("/")[-2] for i in found) == ["20200103T013635", "20200301T000000"]
    assert all(i.assets["oa_fmask"].href.startswith("s3://dea-public-data/baseline/") for i in found)
    assert all(i.assets["oa_fmask"].extra_fields["raster:bands"][0]["data_type"] == "uint8" for i in found)
