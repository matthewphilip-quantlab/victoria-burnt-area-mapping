"""Fire History labels: test-fire identification, leakage exclusion and the candidate filter.

Rules this module enforces (PRD C1, NFR-4, CLAUDE.md):
  - Only ``schema_check``, ``identify_test_fires``, ``exclude_test``, ``other_burnt_masks`` and
    ``load_test_region`` see the raw records. The last one works only when the test set is unlocked (Phase 8).
  - ``identify_test_fires`` returns record IDs, reasons and the Test AOI box. Never test
    polygons or their attributes.
  - ``other_burnt_masks`` (PRD C7) may use leakage-excluded records outside the Test AOI. It returns
    boolean masks only, and removes the test records before anything is drawn.
  - Every other step, here and in later phases, starts from ``load_labels()``, which has
    already removed test and leakage records.
  - All geometry is held in ``cfg.area_crs`` (EPSG:3577), so every hectare is equal-area.
"""

from __future__ import annotations

import hashlib
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass, replace
from datetime import date, timedelta
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd
import rasterio.features
import shapely
from odc.geo.geobox import GeoBox
from pyproj import Transformer

from victoria_burnt.areas import assert_outside_test_aoi
from victoria_burnt.config import Config, assert_test_unlocked, load_config

M2_PER_HA = 10_000
CENTROID_CRS = "EPSG:4326"

REASON_TEST = "test fire (C1)"
REASON_AOI = "intersects the Test AOI"
REASON_TEST_EVENT = "same fire event as a test record"
REASON_AOI_EVENT = "same fire event as a record that intersects the Test AOI"

# Pipeline step names, used in the waterfall, the drop log and the report.
STEP_TEST = "remove test fires"
STEP_LEAKAGE = "remove leakage exclusions"
STEP_TYPE = "bushfire type only"
STEP_SEASON = "seasons in scope"
STEP_VICTORIA = "Victoria-only rule (C5)"
STEP_AREA = "minimum fire area"

DROP_COLUMNS = ["step", "unit", "id", "n_records", "reason"]
CANDIDATE_COLUMNS = [
    "fire_id", "name", "season", "start_date", "end_date",
    "area_ha", "lga", "centroid_lon", "centroid_lat",
]  # fmt: skip


class LabelError(RuntimeError):
    """The label data does not have the structure the PRD rules need."""


# --- seasons and fire events ------------------------------------------------------------------


def season_end_year(season: str) -> int:
    """'2019-20' -> 2020, the integer used in the source data."""
    return int(season[:4]) + 1


def season_label(end_year: int) -> str:
    """2020 -> '2019-20'."""
    return f"{end_year - 1}-{end_year % 100:02d}"


def _clean_text(values: pd.Series) -> pd.Series:
    # Also collapses inner white space: one source fire key contains a line break.
    return values.fillna("").astype(str).str.split().str.join(" ")


def assign_event_ids(records: pd.DataFrame, cfg: Config) -> pd.Series:
    """Deterministic fire event ID per record.

    The source stores one fire as many records (one per severity class or polygon part).
      1. Fire key present: ``<season>-<FIREKEY>``. The season is part of the ID because a few
         planned-burn keys are reused in later seasons.
      2. No fire key, but a name or a fire number: ``<season>-NK-<hash>``, hashing season, type,
         fire number, name and start date.
      3. Nothing to group on: the record is its own event, ``<season>-REC-<record id>``.
    """
    col = cfg.labels.columns
    season = records[col.season].astype(int).astype(str)
    key = _clean_text(records[col.fire_key]).str.upper().str.replace(" ", "")
    number = _clean_text(records[col.fire_no]).replace("0", "")
    name = _clean_text(records[col.name]).str.upper()
    parts = pd.concat(
        [season, _clean_text(records[col.fire_type]), number, name, _clean_text(records[col.start_date])], axis=1
    ).agg("|".join, axis=1)
    hashes = parts.map(lambda text: hashlib.sha256(text.encode()).hexdigest()[:12])
    record_id = _clean_text(records[col.record_id]).str.strip("{}")
    event = season + "-" + key
    event = event.mask(key == "", season + "-NK-" + hashes)
    return event.mask((key == "") & (number == "") & (name == ""), season + "-REC-" + record_id)


# --- raw data access (private) ----------------------------------------------------------------


def _read_page(path: Path, geometry_column: str, source_crs: str, target_crs: str) -> pd.DataFrame:
    page = pd.read_csv(path, dtype=str, keep_default_na=False, na_values=[""])
    geometry = shapely.from_wkt(page.pop(geometry_column).to_numpy(dtype=object))
    transformer = Transformer.from_crs(source_crs, target_crs, always_xy=True)
    lon, lat = shapely.get_coordinates(geometry).T
    geometry = shapely.set_coordinates(geometry, np.column_stack(transformer.transform(lon, lat)))
    invalid = ~shapely.is_valid(geometry) & ~shapely.is_missing(geometry)
    geometry[invalid] = shapely.make_valid(geometry[invalid], method="structure", keep_collapsed=False)
    page["geometry"] = geometry
    page["geometry_repaired"] = invalid
    return page


def _read_pages(cfg: Config, folder: str, geometry_column: str) -> gpd.GeoDataFrame:
    paths = sorted((cfg.paths.raw / folder).glob("page_*.csv"))
    if not paths:
        raise FileNotFoundError(f"No pages in {cfg.paths.raw / folder}; run scripts/download_labels.py")
    n = len(paths)
    with ProcessPoolExecutor(min(cfg.labels.workers, n)) as pool:
        pages = list(
            pool.map(_read_page, paths, [geometry_column] * n, [cfg.sources.srs] * n, [cfg.area_crs] * n)
        )
    return gpd.GeoDataFrame(pd.concat(pages, ignore_index=True), geometry="geometry", crs=cfg.area_crs)


def _read_raw_records(cfg: Config) -> gpd.GeoDataFrame:
    """Every Fire History record, test fires included. Private on purpose."""
    col = cfg.labels.columns
    records = _read_pages(cfg, cfg.sources.fire_history.folder, col.geometry)
    records[col.season] = records[col.season].astype(int)
    if not records[col.record_id].is_unique or records[col.record_id].isna().any():
        raise LabelError(f"{col.record_id} is not a unique, complete record ID")
    if records.geometry.isna().any() or records.geometry.is_empty.any():
        raise LabelError("Some records have no geometry, so the Test AOI rule cannot be checked for them")
    records["event_id"] = assign_event_ids(records, cfg)
    return records


def load_lga(cfg: Config | None = None) -> gpd.GeoDataFrame:
    """LGA polygons in EPSG:3577."""
    cfg = cfg or load_config()
    return _read_pages(cfg, cfg.sources.lga.folder, cfg.labels.columns.geometry)


def schema_check(records: pd.DataFrame, cfg: Config) -> dict:
    """Minimal check of the full file (Phase 2, Task 2). No null rates, areas, dates or examples."""
    col = cfg.labels.columns
    key = _clean_text(records[col.fire_key]).str.upper()
    keyed = records[key != ""].groupby([col.season, key[key != ""]])
    event_sizes = records.groupby("event_id").size()
    return {
        "n_records": len(records),
        "source_crs": cfg.sources.srs,
        "fire_type_values": sorted(records[col.fire_type].dropna().unique()),
        "season_values": sorted(int(s) for s in records[col.season].unique()),
        "record_id_unique": bool(records[col.record_id].is_unique),
        "n_records_without_fire_key": int((key == "").sum()),
        "n_season_fire_key_groups": int(keyed.ngroups),
        "n_events": len(event_sizes),
        "n_events_with_several_records": int((event_sizes > 1).sum()),
        "max_records_per_event": int(event_sizes.max()),
    }


# --- test set identification (C1) -------------------------------------------------------------


def _same_fire(records: pd.DataFrame, seed: np.ndarray, cfg: Config) -> np.ndarray:
    """Mask of every record that belongs to the same fire as a ``seed`` record.

    Records are linked by event ID and, because some fires have a stray piece filed under another
    key, also by a shared DEECA or CFA database ID within the same season.
    """
    col = cfg.labels.columns
    linked = seed.copy()
    for column in (col.deeca_id, col.cfa_id):
        agency_id = _clean_text(records[column]).replace("0", "")
        key = records[col.season].astype(str) + "|" + agency_id
        linked |= ((agency_id != "") & key.isin(key[seed & (agency_id != "")])).to_numpy()
    return records["event_id"].isin(records.loc[linked, "event_id"]).to_numpy()


@dataclass(frozen=True)
class TestFires:
    """The only facts about test fires that may leave ``identify_test_fires``."""

    test_ids: tuple[str, ...]  # record IDs
    aoi: shapely.Polygon  # axis-aligned box in cfg.area_crs
    leakage: pd.DataFrame  # columns: record_id, event_id (blank for pieces of test fires), reason

    __test__ = False  # not a pytest test class


def identify_test_fires(records: gpd.GeoDataFrame, lga: gpd.GeoDataFrame, cfg: Config) -> TestFires:
    """Apply PRD C1. Returns test record IDs, the Test AOI box and leakage IDs with reasons only."""
    for frame, label in ((records, "records"), (lga, "LGA polygons")):
        if frame.crs != cfg.area_crs:
            raise LabelError(f"{label} must be in {cfg.area_crs}, got {frame.crs}")
    if cfg.test.polygon_rule != "intersects":
        raise LabelError(f"Unknown test polygon rule: {cfg.test.polygon_rule}")
    col = cfg.labels.columns
    shire = lga.geometry[lga[cfg.labels.lga_name_column].str.casefold() == cfg.test.lga.casefold()]
    if len(shire) != 1:
        raise LabelError(f"Expected one LGA named {cfg.test.lga!r}, found {len(shire)}")
    shire = shire.iloc[0]

    geometry = records.geometry.to_numpy()
    in_season = (records[col.season] == season_end_year(cfg.test.season)).to_numpy()
    is_bushfire = (records[col.fire_type] == cfg.labels.bushfire_type).to_numpy()
    shapely.prepare(shire)
    is_test = in_season & is_bushfire
    is_test[is_test] = shapely.intersects(shire, geometry[is_test])
    if not is_test.any():
        raise LabelError("No test fires found: C1 cannot be applied")

    xmin, ymin, xmax, ymax = shapely.total_bounds(geometry[is_test])
    margin = cfg.test.aoi_buffer_m
    aoi = shapely.box(xmin - margin, ymin - margin, xmax + margin, ymax + margin)

    shapely.prepare(aoi)
    in_aoi = shapely.intersects(aoi, geometry)
    test_event = _same_fire(records, is_test, cfg)
    aoi_event = _same_fire(records, in_aoi, cfg)
    reason = np.select(
        [is_test, in_aoi & test_event, in_aoi, test_event, aoi_event],
        ["", f"{REASON_AOI}; {REASON_TEST_EVENT}", REASON_AOI, REASON_TEST_EVENT, REASON_AOI_EVENT],
        default="",
    )
    ids = records[col.record_id].to_numpy()
    leaks = reason != ""
    # The event ID holds the source fire key, so it is blanked for pieces of test fires.
    leakage = pd.DataFrame(
        {"record_id": ids[leaks], "event_id": records["event_id"].mask(test_event, "")[leaks], "reason": reason[leaks]}
    )
    return TestFires(
        test_ids=tuple(sorted(ids[is_test])),
        aoi=aoi,
        leakage=leakage.sort_values("record_id", ignore_index=True),
    )


def exclude_test(records: gpd.GeoDataFrame, test: TestFires, cfg: Config) -> gpd.GeoDataFrame:
    """Remove test and leakage-excluded records."""
    ids = records[cfg.labels.columns.record_id]
    drop = ids.isin(test.test_ids) | ids.isin(test.leakage["record_id"])
    return records[~drop].reset_index(drop=True)


@dataclass(frozen=True)
class Labels:
    """Labels that are safe to use before Phase 8, plus the facts needed to audit the exclusion."""

    records: gpd.GeoDataFrame
    test: TestFires
    schema: dict
    lga: gpd.GeoDataFrame


def load_labels(cfg: Config | None = None) -> Labels:
    """The one entry point to the labels: raw records with test and leakage records removed."""
    cfg = cfg or load_config()
    raw = _read_raw_records(cfg)
    lga = load_lga(cfg)
    schema = schema_check(raw, cfg)
    test = identify_test_fires(raw, lga, cfg)
    return Labels(records=exclude_test(raw, test, cfg), test=test, schema=schema, lga=lga)


def write_test_lock(test: TestFires, cfg: Config, phase_dir: Path) -> None:
    """Save the test IDs (numbered, so the last ``n`` is the count) and the AOI outline."""
    pd.DataFrame({"n": range(1, len(test.test_ids) + 1), "test_id": test.test_ids}).to_csv(
        phase_dir / "test_fire_ids.csv", index=False
    )
    gpd.GeoDataFrame({"name": ["test_aoi"]}, geometry=[test.aoi], crs=cfg.area_crs).to_file(
        cfg.paths.interim / "test_aoi.gpkg", driver="GPKG"
    )


# --- other burnt land (C7) --------------------------------------------------------------------


@dataclass(frozen=True)
class IgnoreRequest:
    """What ``other_burnt_masks`` needs to know about one training fire."""

    fire_id: str
    season: str
    pre_date: date
    post_date: date
    polygon: shapely.Geometry
    geobox: GeoBox


def other_burnt_masks(requests: list[IgnoreRequest], cfg: Config) -> dict[str, np.ndarray]:
    """Per fire, a boolean mask of land outside its polygon that another fire or planned burn covered (PRD C7).

    A record counts when it starts from ``other_burnt_lookback_days`` before the pre-fire image to the
    post-fire image, or when it has no start date and belongs to the same season. This is the only code
    that may use leakage-excluded records. Test records are removed first, every grid must lie outside
    the Test AOI, and nothing but the masks is returned. All fires are handled in one call because
    reading the raw records takes minutes.
    """
    col = cfg.labels.columns
    records = _read_raw_records(cfg)
    test = identify_test_fires(records, load_lga(cfg), cfg)
    for request in requests:
        assert_outside_test_aoi(shapely.box(*request.geobox.boundingbox), test.aoi, f"ignore mask of {request.fire_id}")
    records = records[~records[col.record_id].isin(test.test_ids)]
    start = pd.to_datetime(records[col.start_date].str[:10], format="%Y-%m-%d")

    masks = {}
    for request in requests:
        first = pd.Timestamp(request.pre_date - timedelta(days=cfg.other_burnt_lookback_days))
        in_time = start.between(first, pd.Timestamp(request.post_date))
        undated = start.isna() & (records[col.season] == season_end_year(request.season))
        others = records.geometry[(in_time | undated) & (records["event_id"] != request.fire_id)]
        others = others[others.intersects(shapely.box(*request.geobox.boundingbox))]
        # Only pixels of this grid are drawn, so no part of a record inside the Test AOI is used.
        grid = {"out_shape": request.geobox.shape, "transform": request.geobox.transform, "invert": True}
        inside = rasterio.features.geometry_mask([request.polygon], **grid)
        burnt = rasterio.features.geometry_mask(others, **grid) if len(others) else np.zeros_like(inside)
        masks[request.fire_id] = burnt & ~inside
    return masks


# --- test labels (C1, C12, Phase 8) -----------------------------------------------------------


@dataclass(frozen=True)
class Region:
    """The labels of a test region."""

    events: gpd.GeoDataFrame  # test fires: fire_id, name, season, start_date, area_ha, n_records; clipped to the AOI and Victoria
    records: gpd.GeoDataFrame  # every record in the AOI: fire_id, bushfire, season, start, geometry. Source of the ignore masks
    victoria: shapely.Geometry
    aoi: shapely.Polygon


def _polygons(geometry: shapely.Geometry) -> shapely.Geometry:
    """Without the points and lines that clipping can leave behind."""
    parts = [g for g in shapely.get_parts(geometry) if g.geom_type in ("Polygon", "MultiPolygon")]
    return shapely.union_all(parts)


def region_labels(records: gpd.GeoDataFrame, victoria: shapely.Geometry, aoi: shapely.Polygon, fire_ids: set[str], cfg: Config) -> Region:
    """The fires of C12: per event the union of its bushfire records of the season, clipped to the AOI and to Victoria."""
    col = cfg.labels.columns
    shapely.prepare(aoi)
    records = records[shapely.intersects(aoi, records.geometry.to_numpy())]
    bushfire = records[col.fire_type] == cfg.labels.bushfire_type
    wanted = records[bushfire & records["event_id"].isin(fire_ids)]
    if set(wanted["event_id"]) != set(fire_ids):
        raise LabelError("Some of these fires have no bushfire record in the area")
    events = dissolve_events(wanted, cfg)
    events["geometry"] = [_polygons(g.intersection(aoi).intersection(victoria)) for g in events.geometry]
    events["area_ha"] = area_ha(events.geometry, cfg)
    events["start_date"] = pd.to_datetime(events["start_date"]).dt.date
    start = pd.to_datetime(records[col.start_date].str[:10], format="%Y-%m-%d")
    slim = {"fire_id": records["event_id"], "bushfire": bushfire, "season": records[col.season], "start": start}
    slim = gpd.GeoDataFrame(slim, geometry=records.geometry, crs=records.crs).reset_index(drop=True)
    keep = ["fire_id", "name", "season", "start_date", "area_ha", "n_records", "n_names", "n_start_dates", "geometry"]
    return Region(events[keep].sort_values("fire_id", ignore_index=True), slim, victoria, aoi)


def load_test_region(phase: int, cfg: Config) -> Region:
    """The East Gippsland 2019-20 fires. Raises while the test set is locked, or when it is not the set locked in Phase 2."""
    assert_test_unlocked(phase, cfg)
    records, lga = _read_raw_records(cfg), load_lga(cfg)
    test = identify_test_fires(records, lga, cfg)
    saved = pd.read_csv(cfg.paths.reports / "phase_02" / "test_fire_ids.csv")["test_id"]
    aoi = gpd.read_file(cfg.paths.interim / "test_aoi.gpkg").to_crs(cfg.area_crs).geometry.iloc[0]
    if tuple(saved) != test.test_ids or not aoi.equals_exact(test.aoi, 1e-3):
        raise LabelError("The test set is not the one locked in Phase 2")
    fire_ids = set(records.loc[records[cfg.labels.columns.record_id].isin(test.test_ids), "event_id"])
    return region_labels(records, shapely.union_all(lga.geometry.to_numpy()), test.aoi, fire_ids, cfg)


def load_rehearsal_region(cfg: Config) -> Region:
    """The same steps for ``evaluation.rehearsal_fires``, with training records only and a box around these fires as the area."""
    labels, fire_ids = load_labels(cfg), set(cfg.evaluation.rehearsal_fires)
    found = labels.records[labels.records["event_id"].isin(fire_ids)]
    aoi = shapely.box(*found.total_bounds).buffer(cfg.test.aoi_buffer_m, join_style="mitre")
    return region_labels(labels.records, shapely.union_all(labels.lga.geometry.to_numpy()), aoi, fire_ids, cfg)


# --- filter pipeline (FR-1) -------------------------------------------------------------------


@dataclass(frozen=True)
class FilterResult:
    waterfall: pd.DataFrame  # step, records_dropped, records_left (record level)
    grouping: dict  # records -> events, shown separately from the waterfall
    dropped: pd.DataFrame  # DROP_COLUMNS
    all_events: gpd.GeoDataFrame  # every bushfire event of the seasons in scope, dissolved, fires outside Victoria included
    events: gpd.GeoDataFrame  # the events that pass the Victoria-only rule, before the area filter
    candidates: gpd.GeoDataFrame  # CANDIDATE_COLUMNS + n_records + geometry


def area_ha(geometry: gpd.GeoSeries, cfg: Config) -> pd.Series:
    """Hectares in the equal-area CRS (C4), whatever CRS the input is in."""
    return geometry.to_crs(cfg.area_crs).area / M2_PER_HA


def _drop_rows(step: str, unit: str, ids: pd.Series, reason: str | pd.Series) -> pd.DataFrame:
    """One row per ID, with the number of records it stands for."""
    rows = pd.DataFrame({"id": ids.to_numpy(), "reason": np.asarray(reason) if not isinstance(reason, str) else reason})
    rows = rows.groupby(["id", "reason"], as_index=False).size().rename(columns={"size": "n_records"})
    return rows.assign(step=step, unit=unit)[DROP_COLUMNS]


def dissolve_events(records: gpd.GeoDataFrame, cfg: Config) -> gpd.GeoDataFrame:
    """One row per fire event: the union of its records (overlaps count once)."""
    col = cfg.labels.columns
    records = records.sort_values(["event_id", col.start_date, col.record_id])
    grouped = records.groupby("event_id", sort=True)
    events = pd.DataFrame(
        {
            "name": grouped[col.name].first(),
            "season_end": grouped[col.season].first(),
            "start_date": grouped[col.start_date].min(),
            "n_start_dates": grouped[col.start_date].nunique(),
            "n_names": grouped[col.name].nunique(),
            "n_records": grouped.size(),
            "records_area_ha": grouped.geometry.apply(lambda g: g.area.sum()) / M2_PER_HA,
        }
    )
    geometry = grouped.geometry.apply(lambda g: shapely.union_all(g.to_numpy()))
    events = gpd.GeoDataFrame(events, geometry=gpd.GeoSeries(geometry, crs=records.crs), crs=records.crs)
    events["season"] = events["season_end"].map(season_label)
    events["start_date"] = events["start_date"].str[:10]
    events["area_ha"] = area_ha(events.geometry, cfg)
    return events.rename_axis("fire_id").reset_index()


def main_lga(events: gpd.GeoDataFrame, lga: gpd.GeoDataFrame, cfg: Config) -> pd.Series:
    """The LGA that holds the largest share of each event's area."""
    column = cfg.labels.lga_name_column
    pairs = gpd.sjoin(events[["fire_id", "geometry"]], lga[[column, "geometry"]], predicate="intersects")
    overlap = shapely.area(
        shapely.intersection(pairs.geometry.to_numpy(), lga.geometry.loc[pairs["index_right"]].to_numpy())
    )
    pairs = pairs.assign(overlap=overlap).sort_values(["fire_id", "overlap", column], ascending=[True, False, True])
    best = pairs.drop_duplicates("fire_id").set_index("fire_id")[column].str.title()
    return events["fire_id"].map(best)


def share_in_victoria(events: gpd.GeoDataFrame, lga: gpd.GeoDataFrame, cfg: Config) -> pd.Series:
    """Percentage of each event's area inside Victoria, the union of the LGA polygons (C5)."""
    for frame, label in ((events, "events"), (lga, "LGA polygons")):
        if frame.crs != cfg.area_crs:
            raise LabelError(f"{label} must be in {cfg.area_crs}, got {frame.crs}")
    state = shapely.union_all(lga.geometry.to_numpy())
    return 100 * events.geometry.intersection(state).area / events.geometry.area


def filter_candidates(labels: Labels, cfg: Config) -> FilterResult:
    """Apply FR-1 in order and log every dropped record or event."""
    col = cfg.labels.columns
    records, test = labels.records, labels.test
    n_all = labels.schema["n_records"]
    steps = [("all records", 0, n_all)]
    drops = [
        _drop_rows(STEP_TEST, "record", pd.Series(test.test_ids, dtype=object), REASON_TEST),
    ]
    # Leakage is logged per fire event, except for pieces of test fires (record ID only).
    for unit, rows in test.leakage.groupby(np.where(test.leakage["event_id"] == "", "record", "event")):
        drops.append(_drop_rows(STEP_LEAKAGE, unit, rows[f"{unit}_id"], rows["reason"]))
    for step, n in ((STEP_TEST, len(test.test_ids)), (STEP_LEAKAGE, len(test.leakage))):
        steps.append((step, n, steps[-1][2] - n))
    if steps[-1][2] != len(records):
        raise LabelError(f"Exclusions do not reconcile: {steps[-1][2]} records expected, {len(records)} loaded")

    def keep_only(step: str, keep: pd.Series, reason: pd.Series) -> None:
        nonlocal records
        drops.append(_drop_rows(step, "event", records.loc[~keep, "event_id"], reason[~keep]))
        records = records[keep]
        steps.append((step, int((~keep).sum()), len(records)))

    fire_type = records[col.fire_type]
    keep_only(STEP_TYPE, fire_type == cfg.labels.bushfire_type, "fire type is " + fire_type.astype(str))

    first, last = season_end_year(cfg.fire_seasons.first), season_end_year(cfg.fire_seasons.last)
    season = records[col.season]
    keep_only(
        STEP_SEASON,
        season.between(first, last),
        "season " + season.map(season_label) + f" is outside {cfg.fire_seasons.first}..{cfg.fire_seasons.last}",
    )

    def keep_events(step: str, events: gpd.GeoDataFrame, keep: pd.Series, reason: pd.Series) -> gpd.GeoDataFrame:
        gone = events[~keep]
        drops.append(
            pd.DataFrame(
                {"step": step, "unit": "event", "id": gone["fire_id"], "n_records": gone["n_records"], "reason": reason[~keep]}
            )
        )
        n = int(gone["n_records"].sum())
        steps.append((step, n, steps[-1][2] - n))
        return events[keep].reset_index(drop=True)

    all_events = dissolve_events(records, cfg)
    all_events["pct_in_victoria"] = share_in_victoria(all_events, labels.lga, cfg)
    events = keep_events(
        STEP_VICTORIA,
        all_events,
        all_events["pct_in_victoria"] >= cfg.min_share_in_victoria_pct,
        all_events["pct_in_victoria"].map(
            lambda pct: f"{pct:.2f}% of its area is inside Victoria, below {cfg.min_share_in_victoria_pct}% ({cfg.area_crs})"
        ),
    )
    candidates = keep_events(
        STEP_AREA,
        events,
        events["area_ha"] >= cfg.min_fire_area_ha,
        events["area_ha"].map(lambda ha: f"area {ha:.2f} ha is below {cfg.min_fire_area_ha} ha ({cfg.area_crs})"),
    )
    if steps[-1][2] != candidates["n_records"].sum():
        raise LabelError("The event steps do not reconcile at record level")
    dropped_records = {step: n for step, n, _ in steps}

    centroids = candidates.geometry.centroid.to_crs(CENTROID_CRS)
    candidates = candidates.assign(
        end_date=pd.NA,
        lga=main_lga(candidates, labels.lga, cfg),
        centroid_lon=centroids.x,
        centroid_lat=centroids.y,
    ).sort_values(["season_end", "fire_id"], ignore_index=True)
    return FilterResult(
        waterfall=pd.DataFrame(steps, columns=["step", "records_dropped", "records_left"]),
        grouping={
            "records_grouped": int(all_events["n_records"].sum()),
            "events": len(all_events),
            "events_with_several_records": int((all_events["n_records"] > 1).sum()),
            "events_dropped_outside_victoria": len(all_events) - len(events),
            "records_in_events_dropped_outside_victoria": dropped_records[STEP_VICTORIA],
            "events_dropped_by_area": len(events) - len(candidates),
            "records_in_events_dropped_by_area": dropped_records[STEP_AREA],
            "candidate_events": len(candidates),
            "records_in_candidates": int(candidates["n_records"].sum()),
        },
        dropped=pd.concat(drops, ignore_index=True)[DROP_COLUMNS],
        all_events=all_events,
        events=events,
        candidates=candidates,
    )
