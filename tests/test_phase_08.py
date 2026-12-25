"""Phase 8 checks: the two locks, the test labels, one owner per pixel, and the counts behind every score."""

from __future__ import annotations

import importlib.util
import json
import sys
from dataclasses import replace
from datetime import date, timedelta

import geopandas as gpd
import numpy as np
import pandas as pd
import pytest
import shapely

from victoria_burnt import baseline, composite, dataset, evaluation, hotspots, imagery, labels, supplement, testset
from victoria_burnt.areas import OpenTestArea, assert_outside_test_aoi, request_boxes
from victoria_burnt.baseline import COUNTS
from victoria_burnt.benchmark import NO_DATA
from victoria_burnt.config import TestSetLockedError, assert_scores_unlocked, load_config
from victoria_burnt.evaluation import ALL, ALL_FIRES, BASELINE, DEA, DEA_DATA, DEA_SEVERE, FILTERED, GRID, LABEL, METHODS, MODEL, OWN, REFERENCE, TIER_1
from victoria_burnt.features import feature_names
from victoria_burnt.rasterise import BURNT, IGNORE, REASONS, TEST_REASONS, UNBURNT, label_classes

CFG = load_config()
LOCKED = replace(CFG, test_lock=True)
OPEN = replace(CFG, test_lock=False)
X, Y = 1_000_000, -4_000_000


def load_script():
    spec = importlib.util.spec_from_file_location("run_phase_08", CFG.repo_root / "scripts" / "run_phase_08.py")
    module = sys.modules[spec.name] = importlib.util.module_from_spec(spec)  # dataclasses look their module up by name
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


def test_scores_need_both_locks_the_flag_and_no_earlier_run(monkeypatch, tmp_path):
    closed, both_open = (replace(OPEN, evaluation=replace(CFG.evaluation, scores_locked=value)) for value in (True, False))
    with pytest.raises(TestSetLockedError, match="Scores"):
        assert_scores_unlocked(8, closed)
    with pytest.raises(TestSetLockedError):
        assert_scores_unlocked(8, replace(both_open, test_lock=True))
    assert_scores_unlocked(8, both_open)
    monkeypatch.setattr(SCRIPT, "assert_frozen", lambda cfg: pytest.fail("the lock comes first"))
    with pytest.raises(TestSetLockedError, match="Scores"):
        SCRIPT.score(closed, True)
    with pytest.raises(ValueError, match="--final-run"):
        SCRIPT.score(both_open, False)
    done = replace(both_open, paths=replace(CFG.paths, reports=tmp_path))
    (tmp_path / "phase_08" / "test").mkdir(parents=True)
    with pytest.raises(ValueError, match="scored once"):
        SCRIPT.score(done, True)


def test_the_frozen_rules_are_those_of_the_prd_and_of_phases_5_and_6():
    rules = evaluation.frozen_rules(CFG)
    assert (rules.model, rules.baseline, rules.reference) == (0.60, 0.07, 0.10)
    five, six = (json.loads((CFG.paths.metrics / f"phase_0{n}.json").read_text()) for n in (5, 6))
    frozen = six["frozen_model_for_phase_8"]
    assert five["frozen_baseline_for_phase_8"]["threshold"] == rules.baseline
    assert (frozen["threshold"], frozen["sha256"]) == (rules.model, CFG.evaluation.model_sha256)
    assert frozen["file"].endswith(CFG.evaluation.model_file) and frozen["features"] == feature_names(CFG)
    assert (CFG.model.majority_window, CFG.evaluation.area_error_target_pct) == (5, 15)
    assert evaluation.load_frozen_model(CFG).num_feature() == len(feature_names(CFG))  # the file has the recorded SHA-256
    with pytest.raises(evaluation.EvaluationError):
        evaluation.load_frozen_model(replace(CFG, evaluation=replace(CFG.evaluation, model_sha256="0" * 64)))


def test_the_frozen_state_ignores_the_locks_and_notices_a_rule():
    state = SCRIPT.frozen_state(CFG)
    flipped = replace(CFG, test_lock=not CFG.test_lock, evaluation=replace(CFG.evaluation, scores_locked=not CFG.evaluation.scores_locked))
    assert SCRIPT.frozen_state(flipped) == state
    changed = replace(CFG, evaluation=replace(CFG.evaluation, model_threshold=0.59))
    assert SCRIPT.frozen_state(changed)["config_without_locks"] != state["config_without_locks"]
    changed = replace(CFG, corrected_dates=replace(CFG.corrected_dates, end_share_pct=98))
    assert SCRIPT.frozen_state(changed)["config_without_locks"] != state["config_without_locks"]
    assert {"imagery.py", "hotspots.py", "supplement.py", "run_phase_08.py"} <= set(state["code"])


# --- fires and masks (C12) --------------------------------------------------------------------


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
        record("LATE", square(11_000, 0, 2_000), start_date="2020-03-01Z"),  # another bushfire, after the post-fire image
        record("EARLY", square(10_000, 5_000, 600), start_date="2019-08-01Z"),  # another bushfire, long before the pre-fire image
        record("BORDER", shapely.box(X + 18_000, Y, X + 24_000, Y + 1_000)),  # two thirds outside Victoria
        record("FAR", square(90_000, 0, 2_000)),
        record("PLANNED", square(0, 7_000, 1_000), firetype="Burn"),
        record("PLANNED2", square(4_000, 7_000, 1_000), firetype="Burn", start_date="2020-03-01Z"),
        record("OLD", square(0, 9_000, 1_000), season=2015, start_date="2015-01-01Z", event_id="2015-OLD"),
        record("UNDATED", square(2_000, 7_000, 1_000), firetype="Burn", start_date=None),
    ]
    records = gpd.GeoDataFrame(rows, crs=CFG.area_crs)
    victoria = shapely.union_all([square(-1_000, -5_000, 9_000), square(8_000, -8_000, 20_000)]).intersection(shapely.box(X - 1_000, Y - 9_000, X + 20_000, Y + 12_000))
    aoi = shapely.box(X - 5_000, Y - 5_000, X + 30_000, Y + 10_000)
    return labels.region_labels(records, victoria, aoi, {"2020-TEST", "2020-BORDER"}, CFG)


def test_test_fires_are_events_clipped_to_the_aoi_and_victoria():
    events = region().events.set_index("fire_id")
    assert events.loc["2020-TEST", "area_ha"] == pytest.approx(3_800)  # 1,600 + 1,600 west of 8 km and below 4 km, 600 east of it
    assert events.loc["2020-BORDER", "area_ha"] == pytest.approx(200)
    assert events["n_records"].to_dict() == {"2020-BORDER": 1, "2020-TEST": 2}
    with pytest.raises(labels.LabelError):
        labels.region_labels(gpd.GeoDataFrame([record("A", square(0, 0, 100))], crs=CFG.area_crs), square(0, 0, 100), square(0, 0, 100), {"2020-B"}, CFG)


def fire_on(geometry, pre="2019-12-20", post="2020-02-01"):
    return next(table(fire_id=["2020-TEST"], name=["T"], season=["2019-20"], area_ha=[1.0], pre_date=[pre], post_date=[post], geometry=[geometry]).itertuples(index=False))


def test_other_fires_are_ignored_and_never_burnt():
    fire = fire_on(shapely.box(X, Y, X + 14_000, Y + 11_000).difference(shapely.box(X + 50, Y + 50, X + 13_950, Y + 10_950)))  # a thin frame: its box is the grid
    masks = testset.label_masks(fire, region(), CFG)
    at = lambda name, x, y: bool(masks[name][-1 - int(y // 20), int(x // 20)])  # noqa: E731
    assert at("other_burnt", 12_000, 1_000)  # started after the post-fire image
    assert at("other_burnt", 10_300, 5_300)  # started months before the pre-fire image
    assert at("other_burnt", 500, 7_500) and at("other_burnt", 2_500, 7_500)  # planned burns: inside the window, and without a date
    assert not at("other_burnt", 4_500, 7_500) and not at("other_burnt", 500, 9_500)  # planned burn after the window, fire of an old season
    assert not at("other_burnt", 2_000, 2_000)  # the fire's own records
    # the window of a composite runs from its first pre-fire date to its last post-fire date
    masks = testset.label_masks(fire_on(fire.geometry, post="composite_2020-02-01_2020-03-01"), region(), CFG)
    assert at("other_burnt", 4_500, 7_500)


def test_land_outside_victoria_and_outside_the_aoi_is_ignored():
    fire = fire_on(shapely.box(X, Y, X + 14_000, Y + 11_000))
    masks = testset.label_masks(fire, region(), CFG)
    at = lambda name, x, y: bool(masks[name][-1 - int(y // 20), int(x // 20)])  # noqa: E731
    assert at("outside_victoria", 5_000, 5_000) and not at("outside_victoria", 12_000, 5_000)  # no shire at 5 km, a shire at 12 km
    assert at("outside_aoi", 12_000, 10_500) and not at("outside_aoi", 12_000, 9_500)
    everything = {name: np.zeros((2, 2), bool) for name in REASONS} | {"outside_victoria": np.array([[1, 0], [0, 0]], bool), "outside_aoi": np.array([[1, 1], [0, 0]], bool)}
    everything["grey_zone"] = np.array([[1, 1], [1, 0]], bool)
    label, reason = label_classes(np.ones((2, 2), bool), everything, TEST_REASONS)
    assert label.tolist() == [[IGNORE, IGNORE], [IGNORE, BURNT]] and reason.tolist() == [[8, 9], [1, 0]]
    assert len(set(TEST_REASONS.values())) == len(TEST_REASONS)


def test_edge_classes_use_the_exact_distance():
    fire = fire_on(shapely.box(X, Y, X + 4_000, Y + 4_000))
    classes = testset.edge_class(fire.geometry, imagery.fire_geobox(fire.geometry, CFG), CFG)
    middle = classes[100]  # pixel centres 10, 30, 50, ... m from the edge
    assert middle[:6].tolist() == [0, 0, 1, 1, 1, 2]
    assert (middle[24], middle[25], middle[100]) == (2, 3, 3)  # 490 m, 510 m, the centre


# --- composites (C12) -------------------------------------------------------------------------


def test_a_composite_takes_the_usable_date_closest_to_the_anchor():
    clear, cloud, shadow, snow, water = 1, 2, 3, 4, 5
    shape, full = (40, 60), np.ones((40, 60), bool)
    first, second, third = (np.full(shape, clear, "uint8") for _ in range(3))
    first[20, 0], first[0, 40], first[0, 50], first[39, 59] = cloud, water, snow, water
    second[0, 40], second[0, 50] = snow, shadow
    second[39, 59] = water
    third[39, 59] = water
    holes = full.copy()
    holes[0, 20] = False
    found = composite.choose_dates([(first, holes), (second, full), (third, full)], imagery.PRE, CFG)
    assert found.number[10, 30] == 1  # clear everywhere: the date closest to the anchor
    assert found.number[20, 5] == 2 and found.number[20, 6] == 1  # 100 m of growth around the cloud, then the first date again
    assert found.number[0, 20] == 2  # no data on the first date
    assert found.number[0, 40] == 3  # water, then snow, then clear
    assert found.number[0, 50] == 3  # snow, then shadow, then clear
    assert (found.number[39, 59], found.fmask[39, 59]) == (1, water)  # never usable: kept as water, so C7 ignores it as water
    assert found.near_cloud[20, 25] and not found.near_cloud[20, 35]  # cloud grown to 100 m, plus 500 m
    after = composite.choose_dates([(first, full), (second, full)], imagery.POST, CFG)
    assert (after.number[0, 40], after.fmask[0, 40]) == (1, water)  # C7 excludes water in the pre-fire image only
    empty = composite.choose_dates([(np.full(shape, cloud, "uint8"), full)], imagery.POST, CFG)
    assert (empty.number == 0).all() and (empty.fmask == 0).all()


@pytest.fixture()
def choosing(monkeypatch):
    """choose_images without a network: two fires, one of them without a qualifying post-fire date."""
    fires = table(fire_id=["A", "B"], geometry=[square(0, 0, 400), square(5_000, 0, 400)])
    rows = [("A", "pre", "2020-01-01", 95), ("A", "post", "2020-02-01", 95), ("B", "pre", "2020-01-01", 95), ("B", "post", "2020-02-01", 60), ("B", "post", "2020-02-06", 80)]
    scenes = pd.DataFrame([{"fire_id": f, "role": r, "date": d, "clear_pct_polygon": c, "clear_pct_bbox": c, "days_from_anchor": int(d[-2:])} for f, r, d, c in rows])
    built, fetched = [], []
    monkeypatch.setattr(SCRIPT.imagery, "configure_access", lambda cfg: None)
    monkeypatch.setattr(SCRIPT.hotspots, "end_dates", lambda *_: pd.DataFrame({"fire_id": ["A", "B"], "end_date": ["2020-01-20"] * 2}))
    monkeypatch.setattr(SCRIPT.imagery, "fire_scenes", lambda fire, *_: scenes[scenes["fire_id"] == fire.fire_id])
    monkeypatch.setattr(SCRIPT.imagery, "download_image", lambda fire, role, day, *_: fetched.append((fire.fire_id, role, day)))

    def build(fire, role, days, *_):
        built.append((fire.fire_id, role, tuple(days)))
        works = len(days) > 1
        return {"day": f"composite_{days[0]}_{days[-1]}" if works else None, "failures": [] if works else ["only 60% clear"], "share_pct": dict.fromkeys(days, 50.0)}

    monkeypatch.setattr(SCRIPT.composite, "build", build)
    return fires, built, fetched


def test_a_composite_is_made_only_when_no_single_date_qualifies(choosing):
    fires, built, fetched = choosing
    _, scenes, chosen = SCRIPT.choose_images(fires, None, {}, set(), CFG)
    assert built == [("B", "post", ("2020-02-01", "2020-02-06"))]
    ready = SCRIPT.with_images(fires, chosen).set_index("fire_id")
    assert ready["tier"].to_dict() == {"A": 1, "B": 2} and ready.loc["B", "post_date"] == "composite_2020-02-01_2020-02-06"
    assert sorted(fetched) == [("A", "post", "2020-02-01"), ("A", "pre", "2020-01-01"), ("B", "pre", "2020-01-01")]
    assert (scenes["decision"] == SCRIPT.COMPOSITE).sum() == 2


def test_rejected_dates_stay_out_of_a_composite_and_a_fire_can_wait(choosing):
    fires, built, fetched = choosing
    _, _, chosen = SCRIPT.choose_images(fires, None, {("B", "post", "2020-02-06"): "smoke"}, set(), CFG)
    assert built == [("B", "post", ("2020-02-01",))]
    assert SCRIPT.with_images(fires, chosen)["fire_id"].tolist() == ["A"]  # tier 3
    assert chosen.set_index("fire_id").loc["B", "post_tier"] == 3
    # inspect first: no composite until every date that could enter it has a verdict, passed or not
    built.clear(), fetched.clear()
    _, _, chosen = SCRIPT.choose_images(fires, None, {}, {"B"}, CFG, seen={("B", "post", "2020-02-01")})
    row = chosen.set_index("fire_id").loc["B"]
    assert built == [] and "waiting" in row["post_note"] and pd.isna(row["post_tier"]) and row["post_unseen"] == ["2020-02-06"]
    assert ("B", "post", "2020-02-06") in fetched and SCRIPT.with_images(fires, chosen)["fire_id"].tolist() == ["A"]
    SCRIPT.choose_images(fires, None, {}, {"B"}, CFG, seen={("B", "post", "2020-02-01"), ("B", "post", "2020-02-06")})
    assert built == [("B", "post", ("2020-02-01", "2020-02-06"))]


# --- a wrong recorded start date (C13) --------------------------------------------------------

START = date(2020, 1, 6)


def days(*offsets):
    return [START + timedelta(days=n) for n in offsets]


def test_c13_parameters_match_prd():
    rule = CFG.corrected_dates
    assert (rule.share_before_start_pct, rule.max_gap_days, rule.end_share_pct) == (10, 14, 99)


def test_the_corrected_start_counts_back_to_the_first_gap_of_more_than_14_days():
    start = lambda *offsets: (hotspots.corrected_start(START, days(*offsets), CFG) - START).days  # noqa: E731
    assert start(-1, -15, -29) == -29  # two gaps of exactly 14 days
    assert start(-1, -15, -30) == -15  # then one of 15
    assert start(-14) == -14 and start(-15) == 0  # the first gap is counted from the recorded start, as in C2
    assert start() == 0 and start(0, 3, 40) == 0  # later detections play no part


def test_the_corrected_end_is_the_first_day_with_99_percent():
    found = hotspots.correct_dates(START, days(*[-3] * 50, *[2] * 48, 5, 9), CFG)  # 100 detections: the 99th is on day 5
    assert (found.start, found.end, found.c2_end) == (*days(-3, 5, 9),)
    assert (found.n_detections, found.n_before) == (100, 50)
    found = hotspots.correct_dates(START, days(*[-3] * 50, *[2] * 48, 5, 9, 12), CFG)  # 101: 99% is 99.99, so the 100th counts
    assert found.end == days(9)[0]
    # what lies after the C2 end or before the corrected start is not counted
    found = hotspots.correct_dates(START, days(-40, *[-3] * 50, *[2] * 50, 30), CFG)
    assert (found.n_detections, found.end, found.c2_end) == (100, *days(2, 2))
    nothing = hotspots.correct_dates(START, [], CFG)
    assert (nothing.start, nothing.end, nothing.n_detections, nothing.applies(CFG)) == (START, START, 0, False)


@pytest.mark.parametrize(("before", "after", "applies"), [(10, 90, False), (11, 89, True), (9, 91, False), (1, 8, True), (1, 9, False), (0, 5, False)])
def test_c13_applies_above_10_percent_and_not_at_it(before, after, applies):
    found = hotspots.correct_dates(START, days(*[-1] * before, *[1] * after), CFG)
    assert found.applies(CFG) is applies
    assert found.share_before_pct == pytest.approx(100 * before / (before + after))


def test_the_search_goes_back_until_the_gap_is_seen(monkeypatch):
    asked, seen = [], days(-10, -20, -30, -44, -80, 3)

    def fetch(_fire, first, last, *_):
        asked.append((first, last))
        return pd.DataFrame({"local_date": [d for d in seen if first <= d <= last]})

    monkeypatch.setattr(hotspots, "_fetch_period", fetch)
    monkeypatch.setattr(hotspots, "select_detections", lambda raw, *_: raw)
    fire = next(table(fire_id=["F"], start_date=[START], geometry=[square(0, 0, 100)]).itertuples(index=False))
    points, first = hotspots.fire_detections(fire, None, CFG)
    # 15 days back, then 60 more: -75 to -16. The first detection reached is on day -44 and the 30 days before it are empty.
    assert asked[0][0] == days(-15)[0] and asked[-1] == (*days(-75, -16),) and first == days(-75)[0]
    assert hotspots.corrected_start(START, points["local_date"], CFG) == days(-44)[0]
    assert all(b[1] + timedelta(days=1) == a[0] for a, b in zip([asked[0]], asked[-1:]))  # no day is left out


def test_a_supplementary_fire_has_its_own_id_dates_and_folders():
    whole = region()
    dates = pd.DataFrame({"fire_id": ["2020-BORDER", "2020-TEST"], "corrected_start": days(-30, -20), "corrected_end": days(10, 20), "c13_applies": [False, True]})
    more, ends = supplement.supplementary_region(whole, dates)
    fire = next(more.events.itertuples(index=False))
    assert more.events["fire_id"].tolist() == ["2020-TEST-C13"] and fire.start_date == days(-20)[0]
    assert ends.to_dict("records") == [{"fire_id": "2020-TEST-C13", "start_date": days(-20)[0], "end_date": days(20)[0]}]
    assert "2020-TEST" in set(whole.records["fire_id"])  # the official region is unchanged
    assert fire.geometry.equals(whole.events.set_index("fire_id").loc["2020-TEST", "geometry"])
    # its own records are not another fire, so both versions ignore the same land for the same image dates
    framed = [shapely.box(X, Y, X + 14_000, Y + 11_000).difference(shapely.box(X + 50, Y + 50, X + 13_950, Y + 10_950))] * 2
    official, extra = (fire_on(g)._replace(fire_id=f) for g, f in zip(framed, ("2020-TEST", "2020-TEST-C13")))
    assert (testset.label_masks(official, whole, CFG)["other_burnt"] == testset.label_masks(extra, more, CFG)["other_burnt"]).all()
    own, base = supplement.supplementary_config(CFG).paths, SCRIPT.test_config(CFG).paths
    for path in (own.interim, own.processed):
        assert path.is_relative_to(CFG.paths.interim / "phase_08" / "supplementary")
        assert not path.is_relative_to(base.processed) and not base.processed.is_relative_to(path)
    assert (own.raw, own.reports) == (base.raw, base.reports)


def test_a_supplementary_fire_is_added_or_put_in_place():
    official = table(fire_id=["A", "B"], geometry=[square(0, 0, 100), square(500, 0, 100)])
    more = table(fire_id=["A-C13", "C-C13"], geometry=[square(0, 0, 100), square(900, 0, 100)])
    assert supplement.scored_with(official, more, "A-C13")["fire_id"].tolist() == ["B", "A-C13"]
    assert supplement.scored_with(official, more, "C-C13")["fire_id"].tolist() == ["A", "B", "C-C13"]
    with pytest.raises(ValueError):
        supplement.scored_with(more, more, "A-C13")


# --- one owner per pixel ----------------------------------------------------------------------


def test_every_pixel_of_overlapping_boxes_has_exactly_one_owner():
    bent = shapely.union_all([square(0, 0, 1_000), shapely.box(X, Y, X + 6_000, Y + 400)])
    fires = table(fire_id=["B", "A", "C"], area_ha=[400.0, 300.0, 100.0], geometry=[square(2_000, 200, 3_000), bent, square(20_000, 0, 400)])
    owned = testset.own_pixels(fires, CFG)
    boxes = {f.fire_id: imagery.fire_geobox(f.geometry, CFG) for f in fires.itertuples()}
    joined = shapely.union_all([shapely.box(*b.boundingbox) for b in boxes.values()])
    assert sum(int(m.sum()) for m in owned.values()) == joined.area / 400
    assert owned["C"].all()
    inside = {f.fire_id: imagery.polygon_mask(f.geometry, boxes[f.fire_id]) for f in fires.itertuples()}
    assert owned["A"][inside["A"]].all()  # both polygons hold some pixels: the first ID keeps them
    assert not owned["B"][inside["B"]].all()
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
    layers = {"own": rng.random((40, 40)) < 0.8, "public": rng.random((40, 40)) < 0.5, "edge_class": rng.integers(1, 4, (40, 40)), "near_cloud": rng.random((40, 40)) < 0.3}
    testset.write_layers(fire, layers, cfg)
    layers["severity"] = rng.choice([0, 2, 6, testset.OUTSIDE_SEVERITY_MAP], (40, 40)).astype("uint8")
    testset._write(testset.folder("F", cfg) / "severity.tif", [layers["severity"]], ["severity"], geobox)
    coarse = imagery.GeoBox((27, 27), imagery.rasterio.Affine(30, 0, X, 0, -30, Y + 810), cfg.area_crs)
    cube = [rng.integers(0, 2, (27, 27)).astype("float32"), rng.integers(0, 2, (27, 27)).astype("float32"), rng.integers(0, 4, (27, 27)).astype("float32")]
    testset._write(testset.folder("F", cfg) / "burncube.tif", cube, testset.burncube_layers(cfg), coarse)
    probabilities = rng.random(int((label != IGNORE).sum())).astype("float32")
    return cfg, fire, label, features[names.index("dnbr")], layers, probabilities


def test_counts_equal_a_plain_recount(scene):
    cfg, fire, label, dnbr, layers, probabilities = scene
    counts = evaluation.score_fire(fire, probabilities, evaluation.frozen_rules(cfg), cfg)
    assert not counts.duplicated(["fire_id", "scope", "reference", "subset", "method"]).any()
    rows = counts.set_index(["scope", "reference", "subset", "method"])[COUNTS]
    by_model = np.zeros(label.shape, bool)
    by_model[label != IGNORE] = probabilities > np.float32(0.6)

    def recount(burnt, truth, mask):
        pairs = [(bool(b), int(t)) for b, t, m in zip(burnt.ravel(), truth.ravel(), mask.ravel()) if m and t != IGNORE]
        return [pairs.count((True, BURNT)), pairs.count((True, UNBURNT)), pairs.count((False, BURNT)), pairs.count((False, UNBURNT))]

    cube = testset.read_burncube(fire, cfg)[cfg.burncube.burnt_layer]
    has = cube != NO_DATA
    assert 0 < has.sum() < has.size
    public, everything = layers["public"], np.ones(label.shape, bool)
    # per-fire scores use the whole grid, pooled scores only the pixels this fire owns
    for scope, area in ((GRID, everything), (OWN, layers["own"])):
        for method, burnt in ((MODEL, by_model), (BASELINE, dnbr > np.float32(0.07)), (REFERENCE, dnbr > np.float32(0.10))):
            assert rows.loc[(scope, LABEL, ALL, method)].tolist() == recount(burnt, label, area)
            assert rows.loc[(scope, LABEL, DEA_DATA, method)].tolist() == recount(burnt, label, area & has)
            assert rows.loc[(scope, LABEL, "public", method)].tolist() == recount(burnt, label, area & public)
        assert rows.loc[(scope, LABEL, DEA_DATA, DEA)].tolist() == recount(cube == BURNT, label, area & has)
        assert rows.loc[(scope, DEA, DEA_DATA, MODEL)].tolist() == recount(by_model, np.where(label == IGNORE, IGNORE, cube), area & has)
        assert rows.loc[(scope, LABEL, "label edge: 100 to 500 m", MODEL)].tolist() == recount(by_model, label, area & (layers["edge_class"] == 2))
        assert rows.loc[(scope, LABEL, "cloud: within 500 m", MODEL)].tolist() == recount(by_model, label, area & layers["near_cloud"])
        assert rows.loc[(scope, LABEL, "severity: canopy burnt", MODEL)].tolist() == recount(by_model, label, area & (layers["severity"] == 6) & (label == BURNT))
        total = lambda *names: sum(int(rows.loc[(scope, LABEL, n, MODEL)].sum()) for n in names)  # noqa: B023, E731
        for group in ("label edge", "cloud", "NDVI before"):
            names = [n for n in counts["subset"].unique() if n.startswith(group)]
            assert total(*names) == total(ALL) == total("public", "private")
    assert [n for n in counts["subset"].unique() if n.startswith("NDVI")] == ["NDVI before: below 0.3", "NDVI before: 0.3 to 0.6", "NDVI before: 0.6 or more"]


def test_burncube_is_never_scored_where_it_has_no_data(scene):
    cfg, fire, _, _, _, probabilities = scene
    counts = evaluation.score_fire(fire, probabilities, evaluation.frozen_rules(cfg), cfg)
    used = counts[counts["method"].isin([DEA, DEA_SEVERE])]
    assert used["subset"].str.endswith(DEA_DATA).all()
    same = counts[counts["subset"] == DEA_DATA].assign(n=lambda t: t[COUNTS].sum(axis=1))
    assert (same.groupby("scope")["n"].nunique() == 1).all()  # the three-way comparison uses the same pixels for every method
    with pytest.raises(evaluation.EvaluationError, match="probabilities"):
        evaluation.score_fire(fire, probabilities[:-1], evaluation.frozen_rules(cfg), cfg)


def tidy(rows):
    return pd.DataFrame([{"fire_id": f, "scope": s, "reference": LABEL, "subset": ALL, "method": m, **dict(zip(COUNTS, c))} for f, s, m, c in rows])


def test_summary_and_verdict_by_hand():
    rows = []
    for method in METHODS[:4]:
        better = method in (MODEL, FILTERED)
        big, small = ((900, 100, 0, 1000), (10, 0, 0, 10)) if better else ((900, 0, 0, 1100), (5, 5, 5, 5))
        # "small" lies inside the grid of "big", so it owns half of its pixels only
        rows += [("big", GRID, method, big), ("big", OWN, method, big), ("small", GRID, method, small), ("small", OWN, method, tuple(v // 2 for v in small))]
        rows += [("bare", scope, method, (0, 3, 0, 7)) for scope in (GRID, OWN)]
    counts = tidy(rows)
    summary = evaluation.summarise(counts, {"small"}, CFG)
    row = summary.set_index(["fires", "method"]).loc[(ALL_FIRES, MODEL)]
    assert (row["n_fires"], row["n_fires_scored"]) == (3, 2)  # a fire without burnt pixels has no IoU of its own
    assert row["mean_iou"] == pytest.approx((0.9 + 1) / 2)  # whole grids
    assert row["pooled_iou"] == pytest.approx(905 / 1008)  # each pixel once
    assert row["difference_pct"] == pytest.approx(100 * 103 / 905)
    assert summary.set_index(["fires", "method"]).loc[(TIER_1, BASELINE), "mean_iou"] == pytest.approx(5 / 15)
    found = evaluation.verdict(counts, summary, CFG)
    assert found["test_target_met"] and not found["beats_baseline_pooled_iou"] and not found["mean_and_pooled_iou_agree_on_the_winner"]
    assert (found["fires_better_than_baseline"], found["fires_scored"]) == (1, 2)
    assert found["area_error_within_target"] and found["area_error_pct"] == pytest.approx(11.38)
    json.dumps(found, allow_nan=False)


def synthetic(cfg, fire_id, x, seed, owned):
    """A 40 x 40 pixel fire at ``x`` whose polygon is the middle of its box, with random data in every file scoring reads."""
    geometry = shapely.union_all([square(x, 0, 20), square(x + 200, 200, 400), square(x + 780, 780, 20)])
    rng, geobox = np.random.default_rng(seed), imagery.fire_geobox(geometry, cfg)
    label = rng.choice([BURNT, UNBURNT, IGNORE], (40, 40), p=(0.4, 0.4, 0.2)).astype("uint8")
    paths, names = dataset.dataset_paths(fire_id, cfg), feature_names(cfg)
    dataset._write(paths.features, rng.uniform(-0.2, 0.5, (len(names), 40, 40)).astype("float32"), names, geobox, np.nan, 3, {})
    dataset._write(paths.labels, np.stack([label, (label == IGNORE).astype("uint8")]), dataset.LABEL_BANDS, geobox, None, 1, {})
    fire = {"fire_id": fire_id, "name": fire_id, "area_ha": geometry.area / 1e4, "pre_date": "2019-12-20", "post_date": "2020-02-01", "tier": 1, "geometry": geometry}
    layers = {"own": owned, "public": rng.random((40, 40)) < 0.5, "edge_class": rng.integers(1, 4, (40, 40)), "near_cloud": rng.random((40, 40)) < 0.3}
    testset.write_layers(next(gpd.GeoDataFrame([fire], crs=CFG.area_crs).itertuples(index=False)), layers, cfg)
    coarse = imagery.GeoBox((29, 29), imagery.rasterio.Affine(30, 0, X + x - 30, 0, -30, Y + 840), cfg.area_crs)
    testset._write(testset.folder(fire_id, cfg) / "burncube.tif", [rng.integers(0, 2, (29, 29)).astype("float32") for _ in range(2)] + [np.ones((29, 29), "float32")], testset.burncube_layers(cfg), coarse)
    return fire


@pytest.mark.parametrize("replaced", [True, False])
def test_the_official_counts_are_the_same_with_and_without_a_supplementary_fire(tmp_path, monkeypatch, replaced):
    cfg = replace(CFG, paths=replace(CFG.paths, interim=tmp_path / "interim", processed=tmp_path / "processed"))
    more_cfg = supplement.supplementary_config(cfg)
    # B's box overlaps the box of A by half. A is an official fire in one case and has no official version in the other.
    shapes = gpd.GeoDataFrame([synthetic(cfg, "A", 0, 1, np.ones((40, 40), bool)), synthetic(cfg, "B", 400, 2, np.ones((40, 40), bool))], crs=CFG.area_crs)
    official = shapes if replaced else shapes[shapes["fire_id"] == "B"].reset_index(drop=True)
    for fire, own in testset.own_pixels(official, cfg).items():
        layers = testset.read_layers(fire, cfg)
        testset.write_layers(next(official[official["fire_id"] == fire].itertuples(index=False)), layers | {"own": own}, cfg)
    more = gpd.GeoDataFrame([synthetic(more_cfg, "A-C13", 0, 3, np.ones((40, 40), bool))], crs=CFG.area_crs)
    monkeypatch.setattr(evaluation, "plot_maps", lambda *_: None)
    monkeypatch.setattr(evaluation, "plot_fires", lambda *_: None)
    asked = []

    def predict(fire_id, own_cfg):
        asked.append(fire_id)
        valid = int((dataset.read_labels(fire_id, own_cfg)[0] != IGNORE).sum())
        return np.random.default_rng(len(fire_id)).random(valid).astype("float32")

    run = lambda extra, name: SCRIPT.score_all(official, extra, predict, evaluation.frozen_rules(cfg), tmp_path / name, tmp_path / name, cfg, more_cfg)  # noqa: E731
    without = run(more.iloc[:0], "without")
    asked.clear()
    found = run(more, "with")
    assert sorted(asked) == sorted([*official["fire_id"], "A-C13"])  # one prediction per fire serves both results
    pd.testing.assert_frame_equal(found["counts"], without["counts"])
    assert (found["verdict"], found["official"]) == (without["verdict"], without["official"])
    for name in ("counts.csv", "summary.csv"):
        assert (tmp_path / "with" / "official" / name).read_bytes() == (tmp_path / "without" / "official" / name).read_bytes()
    assert "A-C13" not in set(found["counts"]["fire_id"]) and not (tmp_path / "without" / "supplementary").exists()

    extra, counts = found["supplementary"]["A-C13"], found["supplementary_counts"]["A-C13"]
    assert extra["fires"] == ["B", "A-C13"] and extra["official_version_replaced"] is replaced and extra["decides_the_target"] is False
    main_rows = counts[(counts["reference"] == LABEL) & (counts["subset"] == ALL) & (counts["method"] == MODEL)].set_index(["fire_id", "scope"])[COUNTS]
    iou = lambda c: c["tp"] / (c["tp"] + c["fp"] + c["fn"])  # noqa: E731
    alone, everything = (extra[k][MODEL] for k in (evaluation.FIRE_ALONE, evaluation.WITH_THIS_VERSION))
    this, other = main_rows.loc[("A-C13", GRID)], main_rows.loc[("B", GRID)]
    assert alone["mean_iou"] == alone["pooled_iou"] == pytest.approx(iou(this), abs=1e-4)  # its whole grid
    assert alone["area_error_pct"] == pytest.approx(100 * (this["fp"] - this["fn"]) / (this["tp"] + this["fn"]), abs=0.01)
    assert (everything["mean_iou"], everything["fires_scored"]) == (pytest.approx((iou(this) + iou(other)) / 2, abs=1e-4), 2)
    once = main_rows.loc[("A-C13", OWN)] + main_rows.loc[("B", OWN)]
    assert everything["pooled_iou"] == pytest.approx(iou(once), abs=1e-4)
    owned = testset.own_pixels(supplement.scored_with(official, more, "A-C13"), cfg)
    assert sum(int(o.sum()) for o in owned.values()) == 40 * 60  # the joined boxes, each pixel once
    assert int(main_rows.loc[("B", OWN)].sum()) == int((owned["B"] & (dataset.read_labels("B", cfg)[0] != IGNORE)).sum())


def test_the_severity_map_is_read_onto_the_fire_grid(tmp_path):
    cfg = replace(CFG, paths=replace(CFG.paths, interim=tmp_path / "interim", raw=tmp_path / "raw"))
    assert testset.severity_file(cfg) is None and testset.read_severity("F", cfg) is None
    fire = next(table(fire_id=["F"], geometry=[square(0, 0, 200)]).itertuples(index=False))
    source = cfg.paths.raw / "severity" / "map.tif"
    grid = imagery.GeoBox((10, 5), imagery.rasterio.Affine(20, 0, X, 0, -20, Y + 200), cfg.area_crs)  # the western half only
    testset._write(source, [np.full((10, 5), 6, "uint8")], ["severity"], grid)
    testset.write_severity(fire, testset.severity_file(cfg), cfg)
    found = testset.read_severity("F", cfg)
    assert (found[:, :5] == 6).all() and (found[:, 5:] == testset.OUTSIDE_SEVERITY_MAP).all()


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


def test_test_datasets_stay_out_of_the_training_folder():
    own = SCRIPT.test_config(CFG).paths
    assert own.processed != CFG.paths.processed and not own.processed.is_relative_to(CFG.paths.processed)
    assert own.interim == CFG.paths.interim and own.reports == CFG.paths.reports
