"""Phase 3 checks: end dates (C2), image rule (C6), grids and the Test AOI guard.

Synthetic data only, and any network call fails the test. The last part checks the committed tables.
"""

from __future__ import annotations

import importlib.util
import socket
from collections import namedtuple
from dataclasses import replace
from datetime import date, datetime, timezone
from types import SimpleNamespace

import geopandas as gpd
import numpy as np
import pandas as pd
import pystac
import pytest
import shapely

from victoria_burnt import hotspots, imagery
from victoria_burnt.areas import assert_outside_test_aoi, load_test_aoi, lonlat_box, request_boxes
from victoria_burnt.config import TestSetLockedError, load_config

CFG = load_config()
AOI = shapely.box(1_300_000, -4_200_000, 1_400_000, -4_100_000)  # synthetic
FAR = shapely.box(1_000_005, -4_150_013, 1_002_011, -4_147_990)  # a fire well away from it
START = date(2020, 1, 10)
Fire = namedtuple("Fire", "fire_id name season start_date area_ha geometry")
FIRE = Fire("F1", "TEST", "2019-20", START, 400.0, FAR)


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    def refuse(*args, **kwargs):
        raise AssertionError("network access in a test")

    monkeypatch.setattr(socket.socket, "connect", refuse)
    monkeypatch.setattr(socket, "getaddrinfo", refuse)


# --- parameters -------------------------------------------------------------------------------


def test_phase_3_parameters_match_prd():
    assert CFG.hotspot_end_date.sensors == ["MODIS", "VIIRS"]
    assert CFG.hotspot_end_date.early_detection_days == 14
    assert CFG.local_timezone == "Australia/Melbourne"
    assert CFG.qualifying_image.min_clear_polygon_pct == 90
    assert CFG.qualifying_image.min_clear_bbox_pct == 80
    assert CFG.qualifying_image.sensitivity_polygon_pct == [80, 90, 95]
    assert CFG.imagery.not_clear_classes == ["nodata", "cloud", "shadow"]
    assert len(CFG.imagery.bands) == 10
    assert "nbart_swir_3" in CFG.imagery.bands  # Sentinel-2 B12 (2.2 um), needed by NBR
    assert not {"ga_s2cm_ard_3"} & set(CFG.imagery.collections)


# --- end dates (C2) ---------------------------------------------------------------------------


def days(*offsets):
    return [START + pd.Timedelta(days=o).to_pytimedelta() for o in offsets]


def test_end_date_is_the_last_detection():
    result = hotspots.estimate_end_date(START, days(0, 0, 3, 9), CFG)
    assert (result.end_date, result.anchor) == (days(9)[0], hotspots.ANCHOR_HOTSPOT)
    assert (result.n_detections, result.n_detection_dates, result.flags) == (4, 3, ())


def test_gap_of_exactly_14_days_continues_and_15_stops():
    assert hotspots.estimate_end_date(START, days(1, 15), CFG).end_date == days(15)[0]
    stopped = hotspots.estimate_end_date(START, days(1, 16, 17), CFG)
    assert (stopped.end_date, stopped.n_later) == (days(1)[0], 2)


def test_gap_is_counted_from_the_start_date():
    result = hotspots.estimate_end_date(START, days(15), CFG)
    assert (result.end_date, result.anchor) == (START, hotspots.ANCHOR_START)
    assert result.flags == (hotspots.FLAG_NONE, hotspots.FLAG_LATE)


def test_no_detections_falls_back_to_start_date_with_flag():
    result = hotspots.estimate_end_date(START, [], CFG)
    assert (result.end_date, result.anchor, result.flags) == (START, hotspots.ANCHOR_START, (hotspots.FLAG_NONE,))


def test_early_detections_are_flagged_but_never_used():
    result = hotspots.estimate_end_date(START, days(-15, -14, -1, 2), CFG)
    assert (result.n_early, result.first_early) == (2, days(-14)[0])
    assert (result.end_date, result.n_detections, result.flags) == (days(2)[0], 1, (hotspots.FLAG_EARLY,))
    only_early = hotspots.estimate_end_date(START, days(-1), CFG)
    assert (only_early.end_date, only_early.flags) == (START, (hotspots.FLAG_NONE, hotspots.FLAG_EARLY))


def test_utc_times_become_melbourne_dates():
    times = pd.Series(["2020-01-09T12:59:59", "2020-01-09T13:00:00", "2020-06-09T13:59:59", "2020-06-09T14:00:00"])
    # Summer is UTC+11, winter UTC+10.
    assert list(hotspots.local_dates(times, CFG)) == [date(2020, 1, 9), date(2020, 1, 10), date(2020, 6, 9), date(2020, 6, 10)]


def raw_detections(points, sensors):
    lonlat = gpd.GeoSeries(points, crs=CFG.area_crs).to_crs(CFG.hotspots.source_crs)
    return pd.DataFrame(
        {"id": range(len(points)), "sensor": sensors, "datetime": "2020-01-10T02:00:00",
         "longitude": lonlat.x, "latitude": lonlat.y}
    )  # fmt: skip


def test_only_modis_and_viirs_within_1_km_are_used():
    x1, y0 = FAR.bounds[2], FAR.bounds[1]
    points = [
        shapely.Point(x1 - 100, y0 + 100), shapely.Point(x1 + 990, y0 + 100), shapely.Point(x1 + 1010, y0 + 100),
        shapely.Point(x1 - 100, y0 + 100), shapely.Point(x1 - 100, y0 + 100),
    ]  # fmt: skip
    raw = raw_detections(points, ["MODIS", "VIIRS", "VIIRS", "AHI", "AVHRR"])
    assert list(hotspots.select_detections(raw, FAR, AOI, CFG)["id"]) == [0, 1]


def test_repeated_records_count_once():
    raw = raw_detections([FAR.centroid], ["VIIRS"])
    assert len(hotspots.select_detections(pd.concat([raw, raw]), FAR, AOI, CFG)) == 1


def test_detections_in_the_test_aoi_are_removed_first():
    straddling = AOI.buffer(2000)
    raw = raw_detections([AOI.centroid, shapely.Point(AOI.bounds[0] - 500, -4_150_000)], ["VIIRS", "VIIRS"])
    assert list(hotspots.select_detections(raw, straddling, AOI, CFG)["id"]) == [1]


# --- windows and thresholds (C2, C6) ----------------------------------------------------------


def test_windows_are_strict():
    end = date(2020, 1, 20)
    assert imagery.date_window("pre", START, end, CFG) == (date(2019, 12, 11), date(2020, 1, 9))
    assert imagery.date_window("post", START, end, CFG) == (date(2020, 1, 21), date(2020, 2, 19))
    with pytest.raises(ValueError):
        imagery.date_window("during", START, end, CFG)


@pytest.mark.parametrize("source", ["api", "bucket"])
def test_search_keeps_only_local_dates_inside_the_window(monkeypatch, source):
    cfg = replace(CFG, imagery=replace(CFG.imagery, scene_list=source))
    lonlat = gpd.GeoSeries([FAR], crs=CFG.area_crs).to_crs("EPSG:4326").iloc[0]

    def item(name, when, geometry=lonlat):
        return pystac.Item(name, shapely.geometry.mapping(geometry), list(geometry.bounds), when, {})

    found = [
        item("day-before-window", datetime(2020, 1, 8, 12, 59, tzinfo=timezone.utc)),
        item("first-day", datetime(2020, 1, 8, 13, 0, tzinfo=timezone.utc)),  # 9 January in Melbourne
        item("last-day", datetime(2020, 1, 10, 0, 10, tzinfo=timezone.utc)),
        item("day-after-window", datetime(2020, 1, 10, 13, 30, tzinfo=timezone.utc)),
        item("elsewhere", datetime(2020, 1, 10, 0, 10, tzinfo=timezone.utc), shapely.box(0, 0, 1, 1)),
    ]

    class FakeClient:
        @staticmethod
        def open(url):
            return FakeClient()

        def search(self, **kwargs):
            return self

        def items(self):
            return iter(found)

    monkeypatch.setattr(imagery.pystac_client, "Client", FakeClient)
    monkeypatch.setattr(imagery, "bucket_items", lambda *args: found)
    kept = imagery.search_items(imagery.fire_geobox(FAR, cfg), date(2020, 1, 9), date(2020, 1, 10), AOI, cfg)
    assert [i.id for i in kept] == ["first-day", "last-day"]


@pytest.mark.parametrize(
    ("polygon", "box", "n_failures"),
    [(90, 80, 0), (89.999, 80, 1), (90, 79.999, 1), (89, 79, 2), (100, 100, 0)],
)
def test_c6_thresholds(polygon, box, n_failures):
    assert len(imagery.threshold_failures(polygon, box, CFG)) == n_failures


def test_missing_cloud_and_shadow_are_not_clear():
    classes = CFG.imagery.mask_classes
    fmask = np.array([[classes[c] for c in ("nodata", "clear", "cloud", "shadow", "snow", "water")] + [99, classes["clear"]]])
    has_data = np.array([[True] * 7 + [False]])  # the last pixel is clear in the mask but has no reflectance
    assert imagery.clear_mask(fmask, has_data, CFG).tolist() == [[False, True, False, False, True, True, False, False]]
    stats = imagery.pixel_stats(fmask, has_data, np.array([[True] * 4 + [False] * 4]), CFG)
    assert stats["clear_pct_polygon"] == 25
    assert stats["clear_pct_bbox"] == 37.5  # 3 of 8: missing pixels stay in the denominator
    assert stats["missing_pct_polygon"] == 25


def scene(role, day, distance, polygon=100.0, box=100.0, fire_id="F1"):
    return {"fire_id": fire_id, "role": role, "date": day, "days_from_anchor": distance,
            "clear_pct_polygon": polygon, "clear_pct_bbox": box}  # fmt: skip


SCENES = pd.DataFrame(
    [
        scene("pre", "2020-01-01", 9), scene("pre", "2020-01-04", 6), scene("pre", "2020-01-07", 3, polygon=50),
        scene("post", "2020-01-22", 2, box=70), scene("post", "2020-01-25", 5), scene("post", "2020-01-28", 8),
    ]
)  # fmt: skip


def test_closest_qualifying_dates_are_selected():
    decided = imagery.decide(SCENES, {}, CFG)
    assert imagery.selected_pairs(decided).loc["F1"].to_dict() == {"pre": "2020-01-04", "post": "2020-01-25"}
    assert (decided["reason"] != "").all() and len(decided) == len(SCENES)


def test_visual_rejection_moves_to_the_next_date_then_drops_the_fire():
    first = {("F1", "post", "2020-01-25"): "smoke"}
    assert imagery.selected_pairs(imagery.decide(SCENES, first, CFG)).loc["F1", "post"] == "2020-01-28"
    both = {**first, ("F1", "post", "2020-01-28"): "still burning"}
    decided = imagery.decide(SCENES, both, CFG)
    assert imagery.selected_pairs(decided).empty
    reason = imagery.missing_reason(decided, "F1", CFG)
    assert "2 rejected by eye" in reason and "2020-01-25 smoke" in reason and "2020-01-28 still burning" in reason


def test_area_lost_by_season_and_size():
    fires = pd.DataFrame({"fire_id": ["a", "b", "c"], "season": ["2016-17", "2016-17", "2017-18"], "area_ha": [500.0, 1500.0, 1000.0]})
    table = imagery.area_lost(fires, {"b"}, CFG).set_index("value")
    assert table.loc["2016-17", ["candidates", "dropped", "area_lost_pct"]].tolist() == [2, 1, 75.0]
    assert table.loc["500 to 1,000 ha", "dropped"] == 0 and table.loc["1,000 to 5,000 ha", "candidates"] == 2  # lower edge included
    assert table.loc["all candidates", ["candidate_area_ha", "dropped_area_ha", "area_lost_pct"]].tolist() == [3000.0, 1500.0, 50.0]


def test_visual_rejection_of_an_unknown_date_is_an_error():
    with pytest.raises(imagery.ImageryError):
        imagery.decide(SCENES, {("F1", "pre", "1999-01-01"): "typo"}, CFG)


def test_sensitivity_changes_only_the_polygon_threshold():
    scenes = pd.DataFrame([scene("pre", "a", 1, polygon=85), scene("post", "b", 1, polygon=93), scene("post", "c", 2, box=79)])
    assert [r["n_fires_by_mask"] for r in imagery.sensitivity(scenes, {}, CFG)] == [1, 0, 0]
    assert imagery.sensitivity(scenes, {("F1", "post", "b"): "smoke"}, CFG)[0]["n_fires_after_visual_rejections"] == 0


# --- brightness outlines ----------------------------------------------------------------------


def test_outline_finds_cloud_and_shadow_the_mask_missed():
    bands, classes = list(CFG.imagery.bands), CFG.imagery.mask_classes
    image = np.full((len(bands), 20, 20), 2000, dtype="int16")
    blue, nir = image[bands.index("nbart_blue")], image[bands.index("nbart_nir_1")]
    blue[:] = 500
    mask = np.full((20, 20), classes["clear"], dtype="uint8")
    blue[2:6, 2:6] = 3000  # cloud: the opening keeps a 4 x 4 block without its corners, 12 pixels
    blue[10, 10] = 3000  # a single bright pixel is not cloud
    nir[2:6, 10:14] = 300  # shadow, 12 pixels
    nir[12:16, 2:6] = 300  # dark water is not shadow
    mask[12:16, 2:6] = classes["water"]
    mask[12:14, 12:16] = classes["cloud"]  # only in the mask, 8 pixels
    inside = np.zeros((20, 20), dtype=bool)
    inside[:10, :10] = True  # 100 pixels, holds the cloud only
    stats = imagery.outline_stats(image, mask, inside, 1000, 1000, CFG)
    assert {k: round(v, 6) for k, v in stats.items() if k.endswith("polygon")} == {
        "mask_pct_polygon": 0, "combined_pct_polygon": 12, "cloud_pct_polygon": 12, "shadow_pct_polygon": 0,
        "cloud_and_shadow_pct_polygon": 12, "mask_only_pct_polygon": 0,
    }  # fmt: skip
    assert stats["mask_pct_bbox"] == stats["mask_only_pct_bbox"] == 2
    assert stats["cloud_pct_bbox"] == stats["shadow_pct_bbox"] == 3
    assert stats["combined_pct_bbox"] == 8


def test_outline_table_uses_the_thresholds_in_the_config():
    path = CFG.paths.reports / "phase_03" / "visible_cloud_outlines.csv"
    columns = ["fire_id", "role", "date", "blue_above", "nir_below", "used_for"]
    assert pd.read_csv(path)[columns].to_dict("records") == [{c: i[c] for c in columns} for i in CFG.cloud_outlines.images]


# --- grid and saved files ---------------------------------------------------------------------


def test_geobox_is_20_m_albers_snapped_outwards():
    geobox = imagery.fire_geobox(FAR, CFG)
    assert str(geobox.crs) == "EPSG:3577"
    assert (geobox.resolution.x, geobox.resolution.y) == (20, -20)
    left, bottom, right, top = geobox.boundingbox
    assert all(v % 20 == 0 for v in (left, bottom, right, top))
    assert shapely.box(left, bottom, right, top).contains(FAR)
    assert left > FAR.bounds[0] - 20 and top < FAR.bounds[3] + 20


@pytest.fixture()
def saved_pair(tmp_path, monkeypatch):
    """Clear synthetic pre and post images on the fire grid."""
    monkeypatch.setattr(imagery, "image_paths", lambda fire_id, role, day, cfg: imagery.ImagePaths(
        tmp_path / f"{role}_{day}_nbart.tif", tmp_path / f"{role}_{day}_fmask.tif"))  # fmt: skip
    dates = {"pre": "2020-01-04", "post": "2020-01-25"}

    def write(role, geobox=None, missing=0.0):
        geobox = geobox or imagery.fire_geobox(FAR, CFG)
        paths, names = imagery.image_paths("F1", role, dates[role], CFG), list(CFG.imagery.bands)
        bands = [np.full(geobox.shape, 1000, dtype="int16") for _ in names]
        bands[-1][: int(missing * geobox.shape[0])] = CFG.imagery.reflectance_nodata
        imagery._write(paths.reflectance, bands, names, CFG.imagery.reflectance_nodata, geobox, {})
        imagery._write(paths.mask, [np.ones(geobox.shape, dtype="uint8")], ["oa_fmask"], 0, geobox, {})

    write("pre")
    write("post")
    return dates, write


def test_pre_and_post_grids_match(saved_pair):
    dates, _ = saved_pair
    stats = imagery.check_pair(FIRE, date(2020, 1, 20), dates, CFG)
    assert stats["pre"]["clear_pct_polygon"] == stats["post"]["clear_pct_bbox"] == 100


def test_shifted_grid_is_rejected(saved_pair):
    dates, write = saved_pair
    write("post", geobox=imagery.fire_geobox(shapely.affinity.translate(FAR, 20, 0), CFG))
    with pytest.raises(imagery.ImageryError, match="grid"):
        imagery.check_pair(FIRE, date(2020, 1, 20), dates, CFG)


def test_missing_reflectance_in_one_band_fails_c6(saved_pair):
    dates, write = saved_pair
    write("post", missing=0.3)
    with pytest.raises(imagery.ImageryError, match="fails C6"):
        imagery.check_pair(FIRE, date(2020, 1, 20), dates, CFG)


def test_saved_image_outside_the_window_is_rejected(saved_pair):
    dates, _ = saved_pair
    with pytest.raises(imagery.ImageryError, match="outside"):
        imagery.check_pair(FIRE, date(2020, 1, 25), dates, CFG)  # post date equals the end date


# --- Test AOI guard ---------------------------------------------------------------------------

TOUCHING = shapely.box(AOI.bounds[0] - 5000, -4_150_000, AOI.bounds[0], -4_149_000)  # shares an edge
INSIDE = shapely.box(1_340_000, -4_150_000, 1_342_000, -4_149_000)


@pytest.mark.parametrize("area", [TOUCHING, INSIDE, AOI.buffer(1000)])
def test_test_area_requests_are_refused(area):
    geobox = imagery.fire_geobox(area, CFG)
    with pytest.raises(TestSetLockedError):
        assert_outside_test_aoi(area, AOI, "test")
    with pytest.raises(TestSetLockedError):
        imagery.search_items(geobox, START, START, AOI, CFG)
    with pytest.raises(TestSetLockedError):
        imagery._load([], CFG.imagery.bands, geobox, AOI, CFG)
    with pytest.raises(TestSetLockedError):
        request_boxes(area, AOI, CFG, CFG.hotspots.source_crs)


def test_hotspot_fetch_refuses_a_box_in_the_test_area(tmp_path):
    bounds = gpd.GeoSeries([INSIDE], crs=CFG.area_crs).to_crs(CFG.hotspots.source_crs).iloc[0].bounds
    with pytest.raises(TestSetLockedError):
        hotspots._fetch(CFG, [bounds], START, START, tmp_path / "x.csv", AOI)


def test_request_boxes_split_around_the_test_area():
    # An L-shaped fire next to the AOI corner: its bounding box reaches the AOI, the fire does not.
    x, y = AOI.bounds[0], AOI.bounds[3]
    fire = shapely.union_all([shapely.box(x - 20_000, y - 20_000, x - 15_000, y + 20_000), shapely.box(x - 20_000, y + 15_000, x + 20_000, y + 20_000)])
    boxes = request_boxes(fire, AOI, CFG, CFG.hotspots.source_crs)
    shapes = [lonlat_box(b, CFG, CFG.hotspots.source_crs) for b in boxes]
    assert len(boxes) > 1
    assert not any(s.intersects(AOI) for s in shapes)
    assert fire.difference(shapely.union_all(shapes).buffer(5)).is_empty


def test_missing_aoi_file_stops_everything(tmp_path):
    from dataclasses import replace

    with pytest.raises(Exception, match="test_aoi"):
        load_test_aoi(replace(CFG, paths=replace(CFG.paths, interim=tmp_path)))


# --- committed tables -------------------------------------------------------------------------

TABLES = CFG.paths.reports / "phase_03"


@pytest.fixture(scope="module")
def tables():
    if not (TABLES / "image_pairs.csv").exists():
        pytest.skip("Phase 3 tables are not built yet")
    names = ("image_pairs", "dropped_fires", "scene_log", "fire_end_dates", "visual_check", "visual_log", "area_lost")
    return {n: pd.read_csv(TABLES / f"{n}.csv") for n in names}


def test_every_candidate_is_a_pair_or_dropped(tables):
    candidates = set(pd.read_csv(CFG.paths.reports / "phase_02" / "candidate_fires.csv")["fire_id"])
    pairs, dropped = set(tables["image_pairs"]["fire_id"]), set(tables["dropped_fires"]["fire_id"])
    assert pairs | dropped == candidates and not pairs & dropped
    assert len(tables["image_pairs"]) + len(tables["dropped_fires"]) == len(candidates)
    assert tables["dropped_fires"]["reason"].notna().all()
    assert set(tables["fire_end_dates"]["fire_id"]) == set(tables["visual_check"]["fire_id"]) == candidates
    assert tables["visual_check"][["verdict", "reason"]].notna().all().all()


def test_final_pairs_follow_c2_and_c6(tables):
    pairs = tables["image_pairs"].copy()  # the fixture is shared: do not change it in place
    for column in ("start_date", "end_date", "pre_date", "post_date"):
        pairs[column] = pd.to_datetime(pairs[column])
    before, after = (pairs["start_date"] - pairs["pre_date"]).dt.days, (pairs["post_date"] - pairs["end_date"]).dt.days
    assert before.between(1, 30).all() and after.between(1, 30).all()
    assert (pairs[["pre_clear_pct_polygon", "post_clear_pct_polygon"]] >= 90).all().all()
    assert (pairs[["pre_clear_pct_bbox", "post_clear_pct_bbox"]] >= 80).all().all()


def test_scene_log_agrees_with_the_pairs(tables):
    log, pairs = tables["scene_log"], tables["image_pairs"]
    accepted = log[log["decision"] == "accepted"].set_index(["fire_id", "role"])["date"]
    assert accepted.index.is_unique and log["reason"].notna().all()
    for pair in pairs.itertuples():
        assert (accepted[pair.fire_id, "pre"], accepted[pair.fire_id, "post"]) == (pair.pre_date, pair.post_date)
    # Rejected by eye in the visual log <=> rejected with that reason in the scene log.
    by_eye = log[log["reason"].str.startswith("visual check")]
    seen = tables["visual_log"].query("verdict == 'reject'")
    assert set(map(tuple, by_eye[["fire_id", "role", "date"]].values)) == set(map(tuple, seen[["fire_id", "role", "date"]].values))


def test_every_final_image_was_inspected_and_every_rejection_has_a_figure(tables):
    log = tables["visual_log"].set_index(["fire_id", "role", "date"])["verdict"]
    figures = CFG.paths.figures / "phase_03"
    for pair in tables["image_pairs"].itertuples():
        verdicts = {log[pair.fire_id, "pre", pair.pre_date], log[pair.fire_id, "post", pair.post_date]}
        assert verdicts <= {"pass", "review"}
        assert pair.visual_verdict == ("review" if "review" in verdicts else "pass")
        assert (figures / f"{pair.fire_id}.jpg").exists()
    for fire_id, role, day in log[log == "reject"].index:
        assert (figures / "rejected" / f"{fire_id}_{role}_{day}.jpg").exists()


def test_area_lost_reconciles_with_the_candidates(tables):
    lost, dropped = tables["area_lost"], tables["dropped_fires"]
    candidates = pd.read_csv(CFG.paths.reports / "phase_02" / "candidate_fires.csv")
    for _, rows in lost.groupby("group"):
        assert rows["candidates"].sum() == len(candidates) and rows["dropped"].sum() == len(dropped)
        assert rows["candidate_area_ha"].sum() == pytest.approx(candidates["area_ha"].sum(), abs=5)
        assert rows["dropped_area_ha"].sum() == pytest.approx(dropped["area_ha"].sum(), abs=5)


def test_run_script_imports():
    spec = importlib.util.spec_from_file_location("run_phase_03", CFG.repo_root / "scripts" / "run_phase_03.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    assert callable(module.finalise)


def test_an_interrupted_download_goes_on_with_the_missing_bands(tmp_path, monkeypatch):
    geobox, asked = imagery.GeoBox((2, 3), imagery.rasterio.Affine(20, 0, 0, 0, -20, 0), CFG.area_crs), []

    def load(items, bands, *_):
        (name,) = bands
        asked.append(name)
        if asked == ["a", "b"]:
            raise OSError("connection lost")
        return {name: SimpleNamespace(values=np.full((2, 3), len(name), "int16"))}

    monkeypatch.setattr(imagery, "_load", load)
    band = lambda name, items=(): imagery._load_band(name, "average", list(items), geobox, tmp_path / "partial", AOI, CFG)  # noqa: E731
    first = band("a")
    with pytest.raises(OSError):
        band("b")
    assert (band("a") == first).all() and band("b").dtype == "int16"
    assert asked == ["a", "b", "b"]
    band("a", [SimpleNamespace(id="another scene")])  # other tiles, so the saved band is not reused
    assert asked == ["a", "b", "b", "a"]


def test_no_data_in_one_scene_does_not_hide_the_data_of_another(monkeypatch):
    """2020-01-28: two scenes per tile. The first one's contiguity 0 used to win over the second one's 1."""
    xr = pytest.importorskip("xarray")
    flag, fmask = CFG.imagery.contiguity_band, CFG.imagery.mask_band
    scenes = {"a": np.array([[0, 1, 255, 0]], "uint8"), "b": np.array([[1, 1, 1, 0]], "uint8")}

    def load(items, bands, geobox, groupby, **_):
        stack = np.stack([scenes[i.id] for i in items])
        if len({groupby(i, None, n) for n, i in enumerate(items)}) == 1:  # one mosaic: the first value that is not the nodata value 255
            stack = np.where(stack[0] != 255, stack[0], stack[1])[None]
        return xr.Dataset({b: (("time", "y", "x"), stack.copy() if b == flag else np.ones_like(stack)) for b in bands})

    monkeypatch.setattr(imagery.odc.stac, "load", load)
    items = [SimpleNamespace(id="a"), SimpleNamespace(id="b")]
    geobox = imagery.GeoBox((1, 4), imagery.rasterio.Affine(20, 0, 0, 0, -20, 0), CFG.area_crs)
    data = imagery._load(items, {fmask: "nearest", flag: "nearest"}, geobox, shapely.box(9e6, 9e6, 9.1e6, 9.1e6), CFG)
    assert data[flag].values.tolist() == [[1, 1, 1, 0]] and data[flag].dtype == "uint8"
    assert data[fmask].values.tolist() == [[1, 1, 1, 1]]
