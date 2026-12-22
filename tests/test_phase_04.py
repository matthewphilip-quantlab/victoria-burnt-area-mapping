"""Phase 4 checks: label classes, ignore rules (C7), features (FR-3), folds (C8) and the saved datasets.

The first part uses synthetic data. The last part checks the committed tables and, when data/processed
exists locally, every saved dataset.
"""

from __future__ import annotations

import importlib.util
from dataclasses import replace
from datetime import date

import geopandas as gpd
import numpy as np
import pandas as pd
import pytest
import rasterio
import shapely

from victoria_burnt import dataset, imagery, labels
from victoria_burnt.areas import load_test_aoi
from victoria_burnt.config import ConfigError, TestSetLockedError, load_config
from victoria_burnt.features import compute_features, feature_names, normalised_difference
from victoria_burnt.folds import assign_folds, fire_groups
from victoria_burnt.rasterise import BURNT, IGNORE, REASONS, UNBURNT, grey_zone, grow, image_reasons, label_classes

CFG = load_config()
COL = CFG.labels.columns
CLASSES = CFG.imagery.mask_classes
BANDS = list(CFG.imagery.bands)
KM = 1000


# --- parameters -------------------------------------------------------------------------------


def test_phase_4_parameters_match_prd():
    rule = CFG.valid_pixels
    assert (rule.excluded_classes, rule.grown_classes, rule.grow_m) == (["cloud", "shadow", "snow"], ["cloud", "shadow"], 100)
    assert rule.pre_fire_excluded_classes == ["water"]
    assert CFG.other_burnt_lookback_days == 30
    assert (CFG.folds.n_folds, CFG.folds.group_distance_m) == (5, 5000)
    assert CFG.features.reflectance_scale == 10_000
    assert CFG.features.indices == {
        "nbr": ["nbart_nir_2", "nbart_swir_3"], "ndvi": ["nbart_nir_1", "nbart_red"], "ndmi": ["nbart_nir_2", "nbart_swir_2"],
    }  # fmt: skip
    assert CFG.alignment.low_dnbr_difference == 0.1
    assert CFG.alignment.slit_width_m == 10


def test_index_with_an_unknown_band_is_rejected():
    with pytest.raises(ConfigError, match="features.indices"):
        replace(CFG, features=replace(CFG.features, indices={"nbr": ["nbart_nir_2", "nbart_swir_9"]}))


# --- label classes ----------------------------------------------------------------------------

# 1 km square with a 400 m hole, on the pixel grid: pixel centres are 10, 30, 50 ... m from its edges.
HOLED = shapely.box(1_000_000, -4_000_000, 1_001_000, -3_999_000).difference(shapely.box(1_000_300, -3_999_700, 1_000_700, -3_999_300))
WIDE = shapely.box(999_800, -4_000_200, 1_001_200, -3_998_800)


def no_reasons(shape, **given):
    return {**{name: np.zeros(shape, dtype=bool) for name in REASONS}, **given}


def test_label_classes_and_grey_zone_on_both_sides_and_around_holes():
    geobox = imagery.fire_geobox(WIDE, CFG)
    inside = imagery.polygon_mask(HOLED, geobox)
    grey = grey_zone(HOLED, geobox, CFG)
    label, reason = label_classes(inside, no_reasons(inside.shape, grey_zone=grey))
    row = label[35]  # crosses the west edge at x = 10, the hole from 25 to 45, and the east edge at 60
    expected = [(UNBURNT, 8), (IGNORE, 4), (BURNT, 11), (IGNORE, 4), (UNBURNT, 16), (IGNORE, 4), (BURNT, 11), (IGNORE, 4), (UNBURNT, 8)]
    assert row.tolist() == [value for value, n in expected for _ in range(n)]
    assert (label[:, 35] == row).all()  # the same from north to south
    assert ((reason == REASONS["grey_zone"]) == (label == IGNORE)).all() and (grey == (label == IGNORE)).all()
    centres = shapely.points(*np.meshgrid(999_810 + 20 * np.arange(70), -3_998_810 - 20 * np.arange(70)))
    assert (grey == (shapely.distance(centres, HOLED.boundary) <= CFG.grey_zone_m)).all()


def test_first_reason_wins_and_every_ignored_pixel_has_one():
    masks = {name: np.zeros((1, len(REASONS) + 1), dtype=bool) for name in REASONS}
    for i, name in enumerate(REASONS):
        masks[name][0, : i + 1] = True  # pixel k has every reason from number k on
    label, reason = label_classes(np.ones((1, len(REASONS) + 1), dtype=bool), masks)
    assert reason.tolist() == [[*REASONS.values(), 0]]
    assert label.tolist() == [[IGNORE] * len(REASONS) + [BURNT]]
    with pytest.raises(ValueError, match="Expected a mask for each"):
        label_classes(np.ones((1, 1), dtype=bool), {})


# --- valid pixels (C7) ------------------------------------------------------------------------


def test_cloud_grows_by_100_m():
    mask = np.zeros((21, 21), dtype=bool)
    mask[10, 10] = True
    y, x = np.mgrid[:21, :21]
    assert (grow(mask, 100, 20) == (np.hypot(y - 10, x - 10) * 20 <= 100)).all()
    corner = np.zeros((21, 21), dtype=bool)
    corner[0, 0] = True
    grown = grow(corner, 100, 20)
    assert grown[0, 5] and grown[5, 0] and not grown[0, 6] and not grown[-1].any() and not grown[:, -1].any()  # no wrap-around
    assert not grow(np.zeros((3, 3), dtype=bool), 100, 20).any()


def masks_with(role, name, shape=(15, 15)):
    pair = {r: np.full(shape, CLASSES["clear"], dtype="uint8") for r in ("pre", "post")}
    pair[role][7, 7] = CLASSES[name] if name in CLASSES else 99
    return image_reasons(pair["pre"], pair["post"], np.ones(shape, dtype=bool), CFG)


@pytest.mark.parametrize("role", ["pre", "post"])
@pytest.mark.parametrize(
    ("name", "reason", "n_pixels"),
    [("cloud", "cloud_or_shadow", 81), ("shadow", "cloud_or_shadow", 81), ("snow", "snow", 1), ("nodata", "no_data", 1), ("unknown", "no_data", 1)],
)
def test_both_images_must_be_clear_and_only_cloud_and_shadow_grow(role, name, reason, n_pixels):
    counts = {key: int(mask.sum()) for key, mask in masks_with(role, name).items()}
    assert counts == {**dict.fromkeys(counts, 0), reason: n_pixels}  # 81 pixels lie within 5 pixels of the centre


def test_water_is_excluded_only_in_the_pre_fire_image():
    assert masks_with("pre", "water")["water"].sum() == 1
    assert not any(mask.any() for mask in masks_with("post", "water").values())


def test_missing_reflectance_is_no_data():
    clear, has_data = np.full((3, 3), CLASSES["clear"]), np.ones((3, 3), dtype=bool)
    has_data[1, 1] = False
    assert (image_reasons(clear, clear, has_data, CFG)["no_data"] == ~has_data).all()


# --- other burnt land (C7) --------------------------------------------------------------------

SHIRE = shapely.box(0, 0, 100 * KM, 100 * KM)
FIRE = shapely.box(500 * KM, 500 * KM, 503 * KM, 503 * KM)
# The grid is wider than the fire, so there is land outside the polygon.
GRID = imagery.fire_geobox(shapely.box(500 * KM, 500 * KM, 510 * KM, 503 * KM), CFG)
PRE_DATE, POST_DATE = date(2019, 1, 10), date(2019, 2, 20)  # season 2018-19; the window opens on 2018-12-11


def record(record_id, geometry, start="2019-01-20T00:00:00", key=None, season=2019, fire_type="Bushfire"):
    return {
        COL.record_id: record_id, COL.fire_key: key or record_id, COL.fire_no: "1", COL.name: "NAME", COL.fire_type: fire_type,
        COL.season: season, COL.start_date: start, COL.severity: "", COL.deeca_id: "0", COL.cfa_id: "0", "geometry": geometry,
    }  # fmt: skip


def patch(column):
    """A 100 m wide strip inside the grid and outside the fire, one column of its own per record."""
    return shapely.box((504 + column / 4) * KM, 501 * KM, (504 + column / 4) * KM + 100, 501 * KM + 100)


TEST_RECORDS = [record("TEST", shapely.box(50 * KM, 50 * KM, 53 * KM, 53 * KM), "2019-12-30T00:00:00", season=2020)]


def ignore_mask(monkeypatch, rows, geobox=GRID, polygon=FIRE):
    frame = gpd.GeoDataFrame([*TEST_RECORDS, *rows], geometry="geometry", crs=CFG.area_crs)
    frame["event_id"] = labels.assign_event_ids(frame, CFG)
    lga = gpd.GeoDataFrame({CFG.labels.lga_name_column: [CFG.test.lga.upper()]}, geometry=[SHIRE], crs=CFG.area_crs)
    monkeypatch.setattr(labels, "_read_raw_records", lambda cfg: frame)
    monkeypatch.setattr(labels, "load_lga", lambda cfg: lga)
    request = labels.IgnoreRequest("2019-SELF", "2018-19", PRE_DATE, POST_DATE, polygon, geobox)
    return labels.other_burnt_masks([request], CFG)


def drawn(geometry, geobox=GRID):
    return imagery.polygon_mask(geometry, geobox)


def test_other_burn_date_window(monkeypatch):
    rows = [
        record("FIRST_DAY", patch(0), "2018-12-11T00:00:00"),
        record("LAST_DAY", patch(1), "2019-02-20T00:00:00"),
        record("BURN", patch(2), fire_type="Burn"),
        record("UNDATED", patch(3), None),
        record("TOO_EARLY", patch(4), "2018-12-10T00:00:00"),
        record("TOO_LATE", patch(5), "2019-02-21T00:00:00"),
        record("UNDATED_OTHER_SEASON", patch(6), None, season=2018),
    ]
    mask = ignore_mask(monkeypatch, rows)["2019-SELF"]
    assert (mask == drawn(shapely.union_all([patch(i) for i in range(4)]))).all()
    assert mask.sum() == 4 * 25


def test_other_burns_inside_the_polygon_and_the_fire_itself_are_not_masked(monkeypatch):
    crossing = shapely.box(502 * KM, 501 * KM, 504 * KM, 502 * KM)
    mask = ignore_mask(monkeypatch, [record("OTHER", crossing), record("SELF1", patch(0), key="SELF")])["2019-SELF"]
    assert (mask == (drawn(crossing) & ~drawn(FIRE))).all() and mask.any()


def test_leakage_records_are_masked_but_test_records_are_not(monkeypatch):
    far_piece = record("OLD_FAR", patch(0), key="LEAK")  # same fire as a record inside the Test AOI
    rows = [far_piece, record("OLD_AOI", shapely.box(51 * KM, 51 * KM, 52 * KM, 52 * KM), key="LEAK")]
    assert ignore_mask(monkeypatch, rows)["2019-SELF"].sum() == 25
    # A record that identification calls a test record is removed even if it lies on the grid and in the window.
    real = labels.identify_test_fires
    monkeypatch.setattr(labels, "identify_test_fires", lambda *args: replace(real(*args), test_ids=("TEST", "OLD_FAR")))
    assert not ignore_mask(monkeypatch, rows)["2019-SELF"].any()


def test_ignore_function_returns_only_boolean_masks(monkeypatch):
    result = ignore_mask(monkeypatch, [record("OTHER", patch(0))])
    assert list(result) == ["2019-SELF"]
    mask = result["2019-SELF"]
    assert type(mask) is np.ndarray and mask.dtype == bool and mask.shape == tuple(GRID.shape)


@pytest.mark.parametrize("x_km", [52, 57.5, 58])  # inside the Test AOI, across its edge, touching its edge
def test_ignore_function_refuses_boxes_that_intersect_the_test_aoi(monkeypatch, x_km):
    box = shapely.box(x_km * KM, 50 * KM, (x_km + 2) * KM, 52 * KM)  # the AOI is x 45..58 km, y 45..58 km
    with pytest.raises(TestSetLockedError):
        ignore_mask(monkeypatch, [], imagery.fire_geobox(box, CFG), box)


# --- features (FR-3) --------------------------------------------------------------------------


def test_index_formulas_use_the_correct_bands():
    rng = np.random.default_rng(0)
    pre, post = (rng.integers(100, 5000, (len(BANDS), 4, 5)).astype("int16") for _ in range(2))
    out = dict(zip(feature_names(CFG), compute_features(pre, post, CFG), strict=True))
    band = lambda image, name: image[BANDS.index(name)] / 10_000  # noqa: E731
    pairs = {"nbr": ("nbart_nir_2", "nbart_swir_3"), "ndvi": ("nbart_nir_1", "nbart_red"), "ndmi": ("nbart_nir_2", "nbart_swir_2")}
    for name, (a, b) in pairs.items():
        expected = [(band(i, a) - band(i, b)) / (band(i, a) + band(i, b)) for i in (pre, post)]
        np.testing.assert_allclose(out[f"pre_{name}"], expected[0], atol=1e-6)
        np.testing.assert_allclose(out[f"post_{name}"], expected[1], atol=1e-6)
        np.testing.assert_allclose(out[f"d{name}"], expected[0] - expected[1], atol=1e-6)
    for name in BANDS:
        np.testing.assert_allclose(out[f"pre_{name}"], band(pre, name), atol=1e-7)
        np.testing.assert_allclose(out[f"post_{name}"], band(post, name), atol=1e-7)
        np.testing.assert_allclose(out[f"d_{name}"], band(pre, name) - band(post, name), atol=1e-6)
    assert len(out) == 39 == len(set(feature_names(CFG)))


def test_zero_or_negative_denominator_is_nodata():
    first, second = np.array([0.0, 0.1, -0.3, 0.2], dtype="float32"), np.array([0.0, -0.1, 0.1, 0.2], dtype="float32")
    assert np.isnan(normalised_difference(first, second)).tolist() == [True, True, True, False]


def test_missing_reflectance_is_never_filled():
    pre = np.full((len(BANDS), 1, 2), 1000, dtype="int16")
    post = pre.copy()
    post[BANDS.index("nbart_red"), 0, 0] = CFG.imagery.reflectance_nodata
    out = dict(zip(feature_names(CFG), compute_features(pre, post, CFG), strict=True))
    missing = {name for name, layer in out.items() if np.isnan(layer[0, 0])}
    assert missing == {"post_nbart_red", "post_ndvi", "dndvi", "d_nbart_red"}
    assert not any(np.isnan(layer[0, 1]) for layer in out.values())


# --- one dataset, from image files to saved labels ----------------------------------------------

SMALL = shapely.box(1_000_000, -4_000_000, 1_000_800, -3_999_200).difference(shapely.box(1_000_500, -3_999_500, 1_000_800, -3_999_200))
FAR_AOI = shapely.box(1_300_000, -4_200_000, 1_400_000, -4_100_000)


@pytest.fixture()
def synthetic(tmp_path):
    """A 40 x 40 pixel L-shaped fire with clear images on disk."""
    cfg = replace(CFG, paths=replace(CFG.paths, interim=tmp_path / "interim", processed=tmp_path / "processed"))
    fire = gpd.GeoDataFrame(
        {"fire_id": ["2019-F"], "name": ["F"], "season": ["2018-19"], "pre_date": ["2019-01-10"], "post_date": ["2019-02-20"], "area_ha": [55.0]},
        geometry=[SMALL], crs=CFG.area_crs,
    )  # fmt: skip
    fire = next(fire.itertuples(index=False))
    geobox = imagery.fire_geobox(SMALL, cfg)

    def write(role, **changes):
        paths = imagery.image_paths(fire.fire_id, role, getattr(fire, f"{role}_date"), cfg)
        paths.mask.parent.mkdir(parents=True, exist_ok=True)
        bands = np.full((len(BANDS), *geobox.shape), 1000, dtype="int16")
        for name, (window, value) in changes.items():
            bands[(BANDS.index(name), *window)] = value
        imagery._write(paths.reflectance, list(bands), BANDS, cfg.imagery.reflectance_nodata, geobox, {})
        imagery._write(paths.mask, [np.full(geobox.shape, CLASSES["clear"], dtype="uint8")], ["oa_fmask"], 0, geobox, {})

    write("pre")
    write("post")
    return cfg, fire, geobox, write


def test_zero_denominator_pixel_becomes_ignore_and_counts_add_up(synthetic):
    cfg, fire, geobox, write = synthetic
    write("post", nbart_nir_2=((30, 10), 0), nbart_swir_3=((30, 10), 0))
    other = np.zeros(geobox.shape, dtype=bool)
    other[2:4, 35:37] = True
    dataset.build(fire, other, FAR_AOI, "tag", cfg)
    label, reason = dataset.read_labels(fire.fire_id, cfg)
    assert (label[30, 10], reason[30, 10]) == (IGNORE, REASONS["undefined_index"])
    row = dataset.summarise(fire, cfg)
    assert row["burnt"] + row["unburnt"] + row["ignored"] == row["total_pixels"] == 1600
    assert (row["ignored_undefined_index"], row["ignored_other_burnt_land"]) == (1, 4)
    assert row["polygon_ha"] == row["label_ha_before_masking"] == 55.0  # 1375 pixels of 0.04 ha
    assert dataset.is_finished(fire, "tag", cfg) and not dataset.is_finished(fire, "other tag", cfg)


def test_dataset_refuses_the_test_aoi_and_needs_both_classes(synthetic):
    cfg, fire, geobox, _ = synthetic
    nothing = np.zeros(geobox.shape, dtype=bool)
    with pytest.raises(TestSetLockedError):
        dataset.build(fire, nothing, SMALL.buffer(1), "tag", cfg)
    assert not dataset.dataset_paths(fire.fire_id, cfg).labels.exists()
    dataset.build(fire, ~nothing, FAR_AOI, "tag", cfg)
    with pytest.raises(dataset.DatasetError, match="no valid pixels"):
        dataset.summarise(fire, cfg)


def test_signature_follows_images_and_parameters(synthetic):
    cfg, fire, _, write = synthetic
    first = dataset.signature(fire, "sha", cfg)
    assert first == dataset.signature(fire, "sha", cfg) != dataset.signature(fire, "new download", cfg)
    assert first != dataset.signature(fire, "sha", replace(cfg, other_burnt_lookback_days=31))
    write("post", nbart_red=((0, 0), 5))
    assert first != dataset.signature(fire, "sha", cfg)


def test_slits_are_measured_but_never_filled_in_the_labels():
    slit = shapely.box(1_000_200, -3_999_800, 1_000_600, -3_999_799)  # 1 m wide
    hole = shapely.box(1_000_200, -3_999_500, 1_000_260, -3_999_440)  # 60 m wide
    solid = shapely.box(1_000_000, -4_000_000, 1_000_800, -3_999_200)
    polygon = solid.difference(shapely.union_all([slit, hole]))
    filled, n = dataset.fill_slits(polygon, CFG.alignment.slit_width_m)
    assert n == 1 and filled.symmetric_difference(solid.difference(hole)).area < 1e-6
    geobox = imagery.fire_geobox(polygon, CFG)
    assert grey_zone(polygon, geobox, CFG)[30, 20]  # C7 as written: a slit is a polygon edge


# --- folds (C8) -------------------------------------------------------------------------------


def fire_table(boxes, seasons=None):
    ids = [f"F{i:02d}" for i in range(len(boxes))]
    frame = gpd.GeoDataFrame({"fire_id": ids, "season": seasons or "2018-19"}, geometry=boxes, crs=CFG.area_crs)
    return frame.assign(area_ha=frame.area / 10_000)


def test_nearby_fires_share_a_group_and_links_chain():
    at = lambda x: shapely.box(x * KM, 0, (x + 1) * KM, 1 * KM)  # noqa: E731
    fires = fire_table([at(0), at(6), at(12), at(18.001), at(100)], ["2016-17", "2023-24", "2018-19", "2018-19", "2018-19"])
    assert fire_groups(fires, CFG).tolist() == ["G01", "G01", "G01", "G02", "G03"]  # gaps: 5 km, 5 km, 5.001 km
    folds = assign_folds(fires, CFG).set_index("fire_id")["fold"]
    assert folds["F00"] == folds["F01"] == folds["F02"]


def test_bounding_boxes_count_not_polygons():
    corner = shapely.union_all([shapely.box(0, 0, 100, 20 * KM), shapely.box(0, 0, 20 * KM, 100)])  # an L: its box covers the second fire
    assert fire_groups(fire_table([corner, shapely.box(15 * KM, 15 * KM, 16 * KM, 16 * KM)]), CFG).nunique() == 1


def test_folds_are_balanced_deterministic_and_never_split_a_fire():
    rng = np.random.default_rng(1)
    boxes = [shapely.box(x * KM, 0, x * KM + side, side) for x, side in zip(range(0, 2300, 50), rng.integers(2000, 9000, 46))]
    fires = fire_table(boxes)
    folds = assign_folds(fires, CFG)
    assert folds["fire_id"].is_unique and set(folds["fire_id"]) == set(fires["fire_id"])
    assert sorted(folds["fold"].value_counts()) == [9, 9, 9, 9, 10]
    shuffled = assign_folds(fires.sample(frac=1, random_state=3), CFG).sort_values("fire_id", ignore_index=True)
    pd.testing.assert_frame_equal(folds, shuffled)
    assert (folds.groupby("group")["fold"].nunique() == 1).all()


# --- real outputs -----------------------------------------------------------------------------

TABLES = CFG.paths.reports / "phase_04"


@pytest.fixture(scope="module")
def tables():
    if not (TABLES / "folds.csv").exists():
        pytest.skip("Phase 4 tables are not built yet")
    return {name: pd.read_csv(TABLES / f"{name}.csv") for name in ("folds", "dataset_summary", "dnbr_medians", "alignment_check")}


@pytest.fixture(scope="module")
def fires():
    if not (CFG.paths.interim / "candidate_fires.gpkg").exists():
        pytest.skip("data/interim is not built; run scripts/run_phase_02.py")
    return dataset.load_training_fires(CFG)


@pytest.fixture(scope="module")
def saved(fires):
    if not all(dataset.dataset_paths(f, CFG).labels.exists() for f in fires["fire_id"]):
        pytest.skip("data/processed is not built; run scripts/run_phase_04.py --step build")
    return fires


def test_every_final_fire_has_a_fold_a_summary_and_a_verdict(tables):
    final = sorted(pd.read_csv(CFG.paths.reports / "phase_03" / "image_pairs.csv")["fire_id"])
    assert len(final) == 45
    for name, table in tables.items():
        assert sorted(table["fire_id"]) == final, name
    check = tables["alignment_check"]
    assert set(check["verdict"]) <= {"pass", "review"} and check["reason"].notna().all()
    assert all((CFG.paths.figures / "phase_04" / f"{fire_id}.jpg").exists() for fire_id in final)


def test_no_training_fire_is_a_test_or_leakage_fire(tables):
    training = set(tables["folds"]["fire_id"])
    phase_2 = CFG.paths.reports / "phase_02"
    dropped = pd.read_csv(phase_2 / "dropped_fires.csv", dtype=str)
    excluded = set(dropped.loc[dropped["step"].isin([labels.STEP_TEST, labels.STEP_LEAKAGE]), "id"])
    assert excluded and training.isdisjoint(excluded)
    assert training.isdisjoint(pd.read_csv(phase_2 / "test_fire_ids.csv", dtype=str)["test_id"])


def test_no_dataset_exists_for_other_fires_or_the_test_aoi(tables, saved):
    aoi, training = load_test_aoi(CFG), set(tables["folds"]["fire_id"])
    assert {p.name for p in CFG.paths.processed.iterdir() if p.is_dir()} == training
    for fire in saved.itertuples():
        with rasterio.open(dataset.dataset_paths(fire.fire_id, CFG).labels) as src:
            assert not shapely.box(*src.bounds).intersects(aoi), fire.fire_id


def test_saved_folds_follow_c8(tables, fires):
    folds = tables["folds"].set_index("fire_id")
    assert folds.index.is_unique and set(folds["fold"]) == set(range(1, CFG.folds.n_folds + 1))
    assert (folds.groupby("group")["fold"].nunique() == 1).all()
    boxes = dict(zip(fires["fire_id"], shapely.box(*fires.bounds.to_numpy().T)))
    for a in boxes:
        for b in boxes:
            if boxes[a].distance(boxes[b]) <= CFG.folds.group_distance_m:
                assert folds.loc[a, "fold"] == folds.loc[b, "fold"], (a, b)
    again = assign_folds(fires, CFG).set_index("fire_id")
    assert (again["fold"] == folds["fold"]).all() and (again["group"] == folds["group"]).all()


def test_summary_reconciles(tables):
    table = tables["dataset_summary"]
    assert (table["burnt"] + table["unburnt"] + table["ignored"] == table["total_pixels"]).all()
    assert (table[[f"ignored_{name}" for name in REASONS]].sum(axis=1) == table["ignored"]).all()
    assert (table["burnt"] > 0).all() and (table["unburnt"] > 0).all()
    assert ((table["label_ha_before_masking"] - table["polygon_ha"]).abs() / table["polygon_ha"] < 0.005).all()
    assert (table["label_ha_after_masking"] - table["burnt"] * 0.04).abs().max() < 0.051


def test_saved_grids_match_the_images_and_values_are_complete(saved, tables):
    summary = tables["dataset_summary"].set_index("fire_id")
    for fire in saved.itertuples(index=False):
        paths = dataset.dataset_paths(fire.fire_id, CFG)
        with rasterio.open(paths.features) as features, rasterio.open(paths.labels) as saved_labels:
            assert list(features.descriptions) == feature_names(CFG)
            assert list(saved_labels.descriptions) == dataset.LABEL_BANDS
            for role in ("pre", "post"):
                image = imagery.image_paths(fire.fire_id, role, getattr(fire, f"{role}_date"), CFG)
                with rasterio.open(image.reflectance) as src:
                    for out in (features, saved_labels):
                        assert (out.crs, out.transform, out.shape) == (src.crs, src.transform, src.shape), fire.fire_id
            label, reason = saved_labels.read()
            dnbr = features.read(feature_names(CFG).index("dnbr") + 1)
        counts = [int((label == value).sum()) for value in (BURNT, UNBURNT, IGNORE)]
        assert counts == summary.loc[fire.fire_id, ["burnt", "unburnt", "ignored"]].tolist()
        assert ((label == IGNORE) == (reason != 0)).all()
        assert np.isfinite(dnbr[label != IGNORE]).all()


def test_run_script_imports():
    spec = importlib.util.spec_from_file_location("run_phase_04", CFG.repo_root / "scripts" / "run_phase_04.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    assert callable(module.finalise)
