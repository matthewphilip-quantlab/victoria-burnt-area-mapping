"""Phase 2 checks: the test set stays out of the labels, and the filter follows PRD C1, C4, C5 and FR-1.

The first part uses small synthetic geometries. The last part checks the committed CSVs and,
when data/interim exists locally, the real geometries.
"""

from __future__ import annotations

import json
from dataclasses import fields

import geopandas as gpd
import pandas as pd
import pytest
import shapely

from victoria_burnt.config import load_config
from victoria_burnt.download import feature_url
from victoria_burnt.labels import (
    CANDIDATE_COLUMNS,
    REASON_AOI,
    REASON_AOI_EVENT,
    REASON_TEST_EVENT,
    STEP_AREA,
    STEP_VICTORIA,
    LabelError,
    Labels,
    TestFires,
    area_ha,
    assign_event_ids,
    exclude_test,
    filter_candidates,
    identify_test_fires,
    schema_check,
    season_end_year,
    season_label,
    share_in_victoria,
)

CFG = load_config()
COL = CFG.labels.columns
KM = 1000
# Synthetic map in EPSG:3577 metres. The shire is a 100 km square at the origin.
SHIRE = shapely.box(0, 0, 100 * KM, 100 * KM)


def square(x_km: float, y_km: float, side_km: float = 3) -> shapely.Polygon:
    return shapely.box(x_km * KM, y_km * KM, (x_km + side_km) * KM, (y_km + side_km) * KM)


def record(record_id, geometry, key, season=2019, fire_type="Bushfire", name="NAME", start="2019-01-10T00:00:00", no="1", deeca="0", cfa="0"):
    return {
        COL.record_id: record_id,
        COL.fire_key: key,
        COL.fire_no: no,
        COL.name: name,
        COL.fire_type: fire_type,
        COL.season: season,
        COL.start_date: start,
        COL.severity: "BURNT_1",
        COL.deeca_id: deeca,
        COL.cfa_id: cfa,
        "geometry": geometry,
    }


def make_records(rows) -> gpd.GeoDataFrame:
    frame = gpd.GeoDataFrame(rows, geometry="geometry", crs=CFG.area_crs)
    frame["event_id"] = assign_event_ids(frame, CFG)
    return frame


@pytest.fixture()
def lga():
    names = [CFG.test.lga.upper(), "ELSEWHERE"]
    return gpd.GeoDataFrame(
        {CFG.labels.lga_name_column: names},
        geometry=[SHIRE, shapely.box(100 * KM, 0, 900 * KM, 900 * KM)],
        crs=CFG.area_crs,
    )


@pytest.fixture()
def records():
    # Test fires T1 (inside) and T2 (crosses the border, x 98..101 km): bounding box x 50..101,
    # y 50..63 km, so the Test AOI is x 45..106, y 45..68 km.
    return make_records(
        [
            record("T1", square(50, 50), "SECRET1", 2020, name="SECRET NAME", start="2019-12-30T00:00:00", deeca="77"),
            record("T2", square(98, 60), "SECRET2", 2020, name="SECRET NAME", start="2019-12-30T00:00:00"),
            record("SIB", square(400, 400), "SECRET2", 2020),  # far piece of test fire T2
            record("SIB_ID", square(420, 400), "STRAY", 2020, deeca="77"),  # stray piece of T1, other key
            record("ID_REUSED", square(440, 400), "FINE", 2018, deeca="77"),  # same number, other season
            record("AOI_OLD", square(60, 55), "OLD", 1950),  # older fire inside the AOI
            record("AOI_EDGE", square(104, 50), "EDGE", 2018),  # outside the shire, inside the buffer
            record("AOI_EDGE2", square(300, 50), "EDGE", 2018),  # far piece of a fire that touches the AOI
            record("AOI_BURN", square(55, 60), "AB", 2019, "Burn"),
            record("SHIRE_OUT", square(10, 5), "SO", 2018),  # in the shire, outside the AOI: allowed
            record("SEASON_OUT", square(500, 100), "S20", 2020),  # 2019-20 elsewhere in Victoria: allowed
            record("SPLIT_A", square(500, 200, 2), "SPLIT", 2018),  # 400 ha + 400 ha, 200 ha shared = 600 ha
            record("SPLIT_B", shapely.box(501 * KM, 200 * KM, 503 * KM, 202 * KM), "split ", 2018),
            record("SMALL", square(600, 200, 1), "SMALL", 2018),
            record("BURN", square(600, 300), "BURN", 2018, "Burn"),
            record("OTHER", square(600, 350), "OTHER", 2018, "Other"),
            record("OLD", square(600, 400), "OLDER", 2016),
            record("NEW", square(600, 450), "NEWER", 2025),
        ]
    )


@pytest.fixture()
def test_fires(records, lga):
    return identify_test_fires(records, lga, CFG)


@pytest.fixture()
def labels(records, lga, test_fires):
    return Labels(
        records=exclude_test(records, test_fires, CFG),
        test=test_fires,
        schema=schema_check(records, CFG),
        lga=lga,
    )


def test_label_config_matches_phase_2_schema_check():
    # Written out on purpose: the test fails if config.yaml drifts from the published columns and values.
    assert CFG.labels.bushfire_type == "Bushfire"
    assert CFG.labels.planned_burn_type == "Burn"
    assert CFG.labels.season_first_month == 7
    assert CFG.labels.lga_name_column == "lga_name"
    assert (COL.record_id, COL.fire_key, COL.fire_no, COL.name) == ("globalid", "firekey", "fire_no", "name")
    assert (COL.fire_type, COL.season, COL.start_date) == ("firetype", "season", "start_date")
    assert (COL.under_control_date, COL.area_ha, COL.geometry) == ("uc_2_date", "area_ha", "geom")
    assert (COL.deeca_id, COL.cfa_id, COL.severity) == ("dse_id", "cfa_id", "fire_severity")


def test_sources_are_the_full_history_and_the_property_aligned_lga():
    sources = CFG.sources
    assert sources.fire_history.layer == "open-data-platform:fire_history"  # not the "last burnt" overlay
    assert sources.lga.layer == "open-data-platform:lga_polygon"
    assert sources.srs == "EPSG:7844"
    assert {sources.fire_history.licence, sources.lga.licence} == {"CC BY 4.0"}
    url = feature_url(CFG, sources.fire_history, count=1)
    assert url.startswith("https://opendata.maps.vic.gov.au/geoserver/wfs?")
    assert "typeNames=open-data-platform:fire_history" in url


def test_season_labels_round_trip():
    for label, end in (("2019-20", 2020), ("2016-17", 2017), ("1999-00", 2000)):
        assert season_end_year(label) == end
        assert season_label(end) == label


def test_event_ids_group_records_and_fall_back_without_a_key():
    rows = make_records(
        [
            record("A", square(0, 0), "K1", 2018),
            record("B", square(1, 0), " k\n1", 2018),
            record("C", square(1, 0), "K1", 2019),  # key reused in another season
            record("D", square(0, 0), " ", 2018, name="Fire X"),
            record("E", square(5, 0), None, 2018, name="FIRE X"),
            record("F", square(5, 0), None, 2018, name="FIRE Y"),
            record("{G}", square(5, 0), "", 2018, name=" ", no="0"),
            record("{H}", square(5, 0), "", 2018, name=None, no=None),
        ]
    )
    ids = rows["event_id"].tolist()
    assert ids[0] == ids[1] == "2018-K1"
    assert ids[2] == "2019-K1"
    assert ids[3] == ids[4] != ids[5]
    assert ids[6:] == ["2018-REC-G", "2018-REC-H"]


def test_identification_applies_c1(test_fires):
    assert test_fires.test_ids == ("T1", "T2")
    assert test_fires.aoi.bounds == (45 * KM, 45 * KM, 106 * KM, 68 * KM)
    leakage = {row.record_id: (row.event_id, row.reason) for row in test_fires.leakage.itertuples()}
    assert leakage == {
        "SIB": ("", REASON_TEST_EVENT),  # no event ID: it would carry the test fire's key
        "SIB_ID": ("", REASON_TEST_EVENT),  # linked by the DEECA database ID
        "AOI_OLD": ("1950-OLD", REASON_AOI),
        "AOI_EDGE": ("2018-EDGE", REASON_AOI),
        "AOI_EDGE2": ("2018-EDGE", REASON_AOI_EVENT),
        "AOI_BURN": ("2019-AB", REASON_AOI),
    }


def test_identification_returns_no_test_polygons_or_attributes(records, test_fires):
    assert [f.name for f in fields(TestFires)] == ["test_ids", "aoi", "leakage"]
    assert all(isinstance(i, str) for i in test_fires.test_ids)
    assert list(test_fires.leakage.columns) == ["record_id", "event_id", "reason"]
    # The AOI is a plain box: it carries no outline of any test polygon.
    assert test_fires.aoi.equals(shapely.box(*test_fires.aoi.bounds))
    assert "SECRET" not in repr(test_fires) + test_fires.leakage.to_csv()


def test_exclude_test_removes_test_aoi_and_sibling_records(records, test_fires):
    clean = exclude_test(records, test_fires, CFG)
    left = set(clean[COL.record_id])
    assert left.isdisjoint(test_fires.test_ids)
    assert not clean.intersects(test_fires.aoi).any()
    assert left.isdisjoint({"SIB", "SIB_ID", "AOI_EDGE2"})
    test_events = set(records.loc[records[COL.record_id].isin(test_fires.test_ids), "event_id"])
    assert test_events.isdisjoint(clean["event_id"])
    assert {"SHIRE_OUT", "SEASON_OUT", "ID_REUSED"} <= left  # nothing more than C1 asks for
    assert len(records) == len(clean) + len(test_fires.test_ids) + len(test_fires.leakage)


def test_identification_rejects_the_wrong_crs(records, lga):
    with pytest.raises(Exception, match="must be in"):
        identify_test_fires(records.to_crs("EPSG:7844"), lga, CFG)


def test_area_uses_epsg_3577():
    assert CFG.area_crs == "EPSG:3577"
    fire = gpd.GeoSeries([square(500, -4000, 3)], crs="EPSG:3577")
    assert area_ha(fire, CFG).iloc[0] == pytest.approx(900)
    # The same fire in degrees or in Web Mercator (which inflates area) gives the same hectares.
    for crs in ("EPSG:7844", "EPSG:3857"):
        assert area_ha(fire.to_crs(crs), CFG).iloc[0] == pytest.approx(900, rel=1e-4)
    assert fire.to_crs("EPSG:3857").area.iloc[0] / 10_000 > 1100


def test_filter_keeps_only_large_in_scope_bushfires(labels):
    result = filter_candidates(labels, CFG)
    areas = result.candidates.set_index("fire_id")["area_ha"].round(6).to_dict()
    assert areas == {"2018-FINE": 900, "2018-SO": 900, "2018-SPLIT": 600, "2020-S20": 900}  # overlap counted once
    dropped = result.dropped.set_index("id")["reason"]
    assert "Burn" in dropped["2018-BURN"] and "Other" in dropped["2018-OTHER"]
    assert "2015-16" in dropped["2016-OLDER"] and "2024-25" in dropped["2025-NEWER"]
    assert "below 500 ha (EPSG:3577)" in dropped["2018-SMALL"]


@pytest.fixture()
def border_labels(lga):
    # The synthetic state ends at x = 900 km. Every fire is 900 ha unless noted.
    frame = make_records(
        [
            record("T", square(50, 50), "TEST", 2020),
            record("OUT", square(1000, 500), "OUT", 2018),  # fully outside
            record("OUT_SMALL", square(1000, 600, 1), "OUT_SMALL", 2018),  # outside and below 500 ha
            record("MOSTLY_OUT", square(899, 500), "MOSTLY_OUT", 2018),  # 1/3 inside
            record("MOSTLY_IN", square(898, 600), "MOSTLY_IN", 2018),  # 2/3 inside
            record("HALF", square(898.5, 700), "HALF", 2018),  # exactly 50% inside
            record("PIECE_IN", square(896, 800), "PIECES", 2018),  # one fire, two pieces: the share is per fire
            record("PIECE_OUT", square(901, 800, 2), "PIECES", 2018),
        ]
    )
    test = identify_test_fires(frame, lga, CFG)
    return Labels(exclude_test(frame, test, CFG), test, schema_check(frame, CFG), lga)


def test_victoria_only_rule_drops_and_logs_fires_mostly_outside(border_labels):
    result = filter_candidates(border_labels, CFG)
    assert set(result.candidates["fire_id"]) == {"2018-MOSTLY_IN", "2018-HALF", "2018-PIECES"}
    logged = result.dropped[result.dropped["step"] == STEP_VICTORIA].set_index("id")
    assert set(logged.index) == {"2018-OUT", "2018-OUT_SMALL", "2018-MOSTLY_OUT"}
    assert (logged["unit"] == "event").all() and (logged["n_records"] == 1).all()
    assert logged.loc["2018-OUT", "reason"] == "0.00% of its area is inside Victoria, below 50% (EPSG:3577)"
    assert logged.loc["2018-MOSTLY_OUT", "reason"].startswith("33.33% of its area")


def test_victoria_only_rule_runs_before_the_area_filter(border_labels):
    result = filter_candidates(border_labels, CFG)
    assert result.waterfall["step"].tolist()[-2:] == [STEP_VICTORIA, STEP_AREA]
    # A small fire outside Victoria is dropped once, by the first of the two steps.
    assert result.dropped.loc[result.dropped["id"] == "2018-OUT_SMALL", "step"].tolist() == [STEP_VICTORIA]
    assert set(result.all_events["fire_id"]) - set(result.events["fire_id"]) == {"2018-OUT", "2018-OUT_SMALL", "2018-MOSTLY_OUT"}
    assert result.waterfall["records_left"].iloc[-1] == result.candidates["n_records"].sum() == 4


def test_share_in_victoria_needs_the_equal_area_crs(border_labels):
    events = filter_candidates(border_labels, CFG).all_events
    with pytest.raises(LabelError, match="must be in EPSG:3577"):
        share_in_victoria(events.to_crs("EPSG:3857"), border_labels.lga, CFG)


def test_no_planned_burn_becomes_a_candidate(labels):
    result = filter_candidates(labels, CFG)
    burns = labels.records[labels.records[COL.fire_type] == CFG.labels.planned_burn_type]
    assert len(burns) == 1
    assert set(result.events["fire_id"]).isdisjoint(burns["event_id"])


def test_waterfall_reconciles_at_record_level(records, labels):
    result = filter_candidates(labels, CFG)
    assert len(records) == result.dropped["n_records"].sum() + result.candidates["n_records"].sum()
    by_step = result.dropped.groupby("step")["n_records"].sum()
    for row in result.waterfall.iloc[1:].itertuples():
        assert row.records_dropped == by_step.get(row.step, 0)  # a step may drop nothing
    assert result.waterfall["records_left"].iloc[-1] == result.candidates["n_records"].sum()


def test_drop_log_has_only_id_and_reason_for_test_fires(labels):
    dropped = filter_candidates(labels, CFG).dropped
    assert list(dropped.columns) == ["step", "unit", "id", "n_records", "reason"]
    assert "SECRET" not in dropped.to_csv()


def test_pipeline_is_deterministic(records, lga):
    def run(frame):
        test = identify_test_fires(frame, lga, CFG)
        labels = Labels(exclude_test(frame, test, CFG), test, schema_check(frame, CFG), lga)
        result = filter_candidates(labels, CFG)
        return result.candidates[CANDIDATE_COLUMNS].to_csv(), result.dropped.sort_values(["step", "id"]).to_csv(index=False)

    assert run(records) == run(records) == run(records.sample(frac=1, random_state=CFG.seed).reset_index(drop=True))


# --- real outputs -----------------------------------------------------------------------------

PHASE_DIR = CFG.paths.reports / "phase_02"


@pytest.fixture(scope="module")
def outputs():
    read = lambda name: pd.read_csv(PHASE_DIR / name, dtype={"id": str, "fire_id": str})  # noqa: E731
    return {n: read(f"{n}.csv") for n in ("candidate_fires", "dropped_fires", "test_fire_ids")}


def test_real_candidates_are_not_test_or_leakage(outputs):
    fires, dropped = outputs["candidate_fires"], outputs["dropped_fires"]
    assert len(fires) >= 10  # PRD success metric
    assert fires["fire_id"].is_unique
    assert (fires["area_ha"] >= CFG.min_fire_area_ha).all()
    assert fires["season"].between(CFG.fire_seasons.first, CFG.fire_seasons.last).all()
    assert set(fires["fire_id"]).isdisjoint(outputs["test_fire_ids"]["test_id"])
    assert set(fires["fire_id"]).isdisjoint(dropped["id"])
    assert outputs["test_fire_ids"]["test_id"].is_unique
    logged = dropped.loc[dropped["reason"] == "test fire (C1)", "id"]
    assert set(logged) == set(outputs["test_fire_ids"]["test_id"])


def test_real_nsw_fires_are_dropped_by_the_victoria_only_rule(outputs):
    # The four fires named in the Phase 2 audit. All of them are larger than 500 ha.
    nsw = {"2020-NK-c12d2827625f", "2020-NK-7ca394a59c61", "2019-W201936034", "2019-NK-6ed36a1a302b"}
    dropped = outputs["dropped_fires"]
    assert nsw <= set(dropped.loc[dropped["step"] == STEP_VICTORIA, "id"])
    assert nsw.isdisjoint(outputs["candidate_fires"]["fire_id"])
    assert outputs["candidate_fires"]["lga"].notna().all()


def test_real_waterfall_reconciles(outputs):
    metrics = json.loads((CFG.paths.metrics / "phase_02.json").read_text())
    steps = metrics["filter_waterfall"]["steps"]
    by_step = outputs["dropped_fires"].groupby("step")["n_records"].sum()
    for step in steps[1:]:
        assert by_step.get(step["step"], 0) == step["records_dropped"]
    total = metrics["filter_waterfall"]["all_records"]
    assert total == by_step.sum() + metrics["filter_waterfall"]["grouping"]["records_in_candidates"]
    assert metrics["filter_waterfall"]["grouping"]["candidate_events"] == len(outputs["candidate_fires"])
    assert metrics["test_set"]["n_test_ids"] == len(outputs["test_fire_ids"])


def test_real_candidate_polygons_do_not_touch_the_test_aoi(outputs):
    aoi_path, fires_path = CFG.paths.interim / "test_aoi.gpkg", CFG.paths.interim / "candidate_fires.gpkg"
    if not (aoi_path.exists() and fires_path.exists()):
        pytest.skip("data/interim is not built; run scripts/run_phase_02.py")
    aoi, fires = gpd.read_file(aoi_path), gpd.read_file(fires_path)
    assert aoi.crs == fires.crs == CFG.area_crs
    assert set(fires["fire_id"]) == set(outputs["candidate_fires"]["fire_id"])
    assert not fires.intersects(aoi.geometry.iloc[0]).any()
