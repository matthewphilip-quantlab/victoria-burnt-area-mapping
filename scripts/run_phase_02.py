"""Phase 2 (label EDA): build every committed table, figure and metric from data/raw.

Usage:
  python scripts/run_phase_02.py                      # tables, figures, reports/metrics/phase_02.json
  python scripts/run_phase_02.py --junit-xml FILE     # only add the pytest counts to the JSON
"""

from __future__ import annotations

import argparse
import json
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path

from victoria_burnt import label_eda as eda
from victoria_burnt.config import Config, load_config
from victoria_burnt.download import read_provenance, read_schema
from victoria_burnt.labels import (
    CANDIDATE_COLUMNS,
    REASON_TEST,
    STEP_VICTORIA,
    filter_candidates,
    load_labels,
    write_test_lock,
)


def records_json(frame) -> list[dict]:
    return json.loads(frame.to_json(orient="records"))


def build(cfg: Config) -> dict:
    phase_dir, figures = cfg.paths.reports / "phase_02", cfg.paths.figures / "phase_02"
    phase_dir.mkdir(exist_ok=True)

    labels = load_labels(cfg)
    write_test_lock(labels.test, cfg, phase_dir)
    result = filter_candidates(labels, cfg)
    records, candidates, events = labels.records, result.candidates, result.events
    bushfires = eda.in_scope(records, cfg.labels.bushfire_type, cfg)
    burns = eda.burn_events_in_scope(records, cfg)

    # Committed tables. Areas are EPSG:3577, centroids EPSG:4326.
    table = candidates[CANDIDATE_COLUMNS].round({"area_ha": 1, "centroid_lon": 5, "centroid_lat": 5})
    table.to_csv(phase_dir / "candidate_fires.csv", index=False)
    result.dropped.to_csv(phase_dir / "dropped_fires.csv", index=False)
    candidates[["fire_id", "season", "start_date", "area_ha", "geometry"]].to_file(
        cfg.paths.interim / "candidate_fires.gpkg", driver="GPKG"
    )

    area_stats, outliers = eda.source_area_check(bushfires, cfg)
    share = eda.planned_burn_share(records, events, burns)
    overlap = eda.planned_burn_overlap(candidates, burns, cfg)
    overlap = overlap[overlap["burns_in_bbox"] > 0]
    risks = eda.negative_area_risks(candidates, result.all_events, labels.test.aoi, cfg)
    splits = eda.same_season_overlaps(candidates, result.all_events)
    outside = result.all_events[~result.all_events["fire_id"].isin(events["fire_id"])]
    outside_big = outside[outside["area_ha"] >= cfg.min_fire_area_ha].sort_values("area_ha", ascending=False)

    for figure, name in (
        (eda.plot_size_distribution(events, cfg, figures / "fire_size_distribution.png"), "size"),
        (eda.plot_counts(share, figures / "counts_by_season_and_type.png"), "counts"),
        (eda.plot_planned_burn_share(share, figures / "planned_burn_share.png"), "share"),
        (eda.plot_area_agreement(bushfires, outliers, cfg, figures / "area_vs_source.png"), "area"),
        (eda.plot_candidate_map(candidates, labels.lga, labels.test.aoi, cfg, figures / "candidate_map.png"), "map"),
    ):
        eda.plt.close(figure)

    leakage = labels.test.leakage
    return {
        "phase": 2,
        "generated_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "area_crs": cfg.area_crs,
        "downloads": {
            "fire_history": read_provenance(cfg, cfg.sources.fire_history),
            "lga": read_provenance(cfg, cfg.sources.lga),
        },
        "schema_check_full_file": {**labels.schema, "columns": read_schema(cfg, cfg.sources.fire_history)},
        "test_set": {
            "n_test_ids": len(labels.test.test_ids),
            "id_unit": f"record ({cfg.labels.columns.record_id})",
            "aoi_bounds_epsg3577": [round(v, 1) for v in labels.test.aoi.bounds],
            "n_leakage_records": len(leakage),
            "leakage_records_by_reason": leakage["reason"].value_counts().to_dict(),
        },
        "after_exclusion": {
            "n_records": len(records),
            "n_geometries_repaired": int(records["geometry_repaired"].sum()),
            "by_fire_type": records_json(eda.season_type_counts(records, cfg)),
            "columns": records_json(eda.schema_audit(records, read_schema(cfg, cfg.sources.fire_history), cfg)),
        },
        "c2_dates": {
            "end_date_column_tested": cfg.labels.columns.under_control_date,
            "all_records": eda.date_check(records, cfg),
            "in_scope_bushfire_records": eda.date_check(bushfires, cfg),
            "candidate_records": eda.date_check(bushfires[bushfires["event_id"].isin(candidates["fire_id"])], cfg),
            "n_candidates_with_several_start_dates": int((candidates["n_start_dates"] > 1).sum()),
        },
        "filter_waterfall": {
            "all_records": labels.schema["n_records"],
            "steps": records_json(result.waterfall),
            "grouping": result.grouping,
            "reconciliation": {
                "test_records": int(result.dropped.loc[result.dropped["reason"] == REASON_TEST, "n_records"].sum()),
                "dropped_records": int(result.dropped.loc[result.dropped["reason"] != REASON_TEST, "n_records"].sum()),
                "records_in_candidates": int(candidates["n_records"].sum()),
            },
        },
        "candidates": {
            "n": len(candidates),
            "total_area_ha": round(float(candidates["area_ha"].sum()), 1),
            "median_area_ha": round(float(candidates["area_ha"].median()), 1),
            "largest_area_ha": round(float(candidates["area_ha"].max()), 1),
            "by_season": candidates["season"].value_counts().sort_index().to_dict(),
            "n_with_several_names": int((candidates["n_names"] > 1).sum()),
            "ids_with_several_names": candidates.loc[candidates["n_names"] > 1, "fire_id"].tolist(),
            "n_same_season_overlapping_pairs": len(splits),
            "min_pct_in_victoria": round(float(candidates["pct_in_victoria"].min()), 2),
        },
        "victoria_only_rule": {
            "step": STEP_VICTORIA,
            "min_share_in_victoria_pct": cfg.min_share_in_victoria_pct,
            "n_events_dropped": len(outside),
            "n_records_dropped": int(outside["n_records"].sum()),
            "area_ha_dropped": round(float(outside["area_ha"].sum()), 1),
            "n_events_dropped_partly_in_victoria": int((outside["pct_in_victoria"] > 0).sum()),
            "n_events_kept_partly_outside_victoria": int((events["pct_in_victoria"] < 99.9).sum()),
            "dropped_at_or_above_min_fire_area": {
                "n": len(outside_big),
                "area_ha": round(float(outside_big["area_ha"].sum()), 1),
                "fires": records_json(outside_big[["fire_id", "name", "season", "area_ha", "pct_in_victoria"]].round(1)),
            },
        },
        "candidate_bounding_boxes": {
            "n_reaching_test_aoi": int((risks["bbox_overlap_with_aoi_pct"] > 0).sum()),
            "reaching_test_aoi": records_json(risks.loc[risks["bbox_overlap_with_aoi_pct"] > 0].iloc[:, :3]),
            "min_polygon_distance_to_aoi_km": float(risks["distance_to_aoi_km"].min()),
            "n_with_other_bushfires": int((risks["other_bushfires_in_bbox"] > 0).sum()),
            "with_other_bushfires": records_json(risks.loc[risks["other_bushfires_in_bbox"] > 0].drop(columns=risks.columns[1:3])),
        },
        "in_scope_bushfire_events": {
            "n": len(events),
            "median_area_ha": round(float(events["area_ha"].median()), 1),
            "share_of_area_in_candidates_pct": round(100 * float(candidates["area_ha"].sum() / events["area_ha"].sum()), 1),
        },
        "source_area_check": {**area_stats, "largest_outliers": records_json(outliers.head(10).round(6))},
        "source_agency_proxy": records_json(eda.source_agency(bushfires, cfg)),
        "planned_burns": {
            "share_by_season": records_json(share),
            "window_days": cfg.imagery_window_days,
            "n_candidates_with_burns_in_bbox": len(overlap),
            "n_candidates_with_burns_touching_polygon": int((overlap["burns_touching_polygon"] > 0).sum()),
            "n_burn_candidate_pairs_in_bbox": int(overlap["burns_in_bbox"].sum()),
            "max_burn_pct_of_bbox": float(overlap["burn_pct_of_bbox"].max()) if len(overlap) else 0.0,
            "candidates_with_burns": records_json(overlap),
        },
    }


def pytest_counts(junit_xml: Path) -> dict:
    root = ET.parse(junit_xml).getroot()
    suite = root if root.tag == "testsuite" else root.find("testsuite")
    total, skipped = int(suite.get("tests")), int(suite.get("skipped"))
    failed = int(suite.get("failures")) + int(suite.get("errors"))
    return {"total": total, "passed": total - failed - skipped, "failed": failed, "skipped": skipped}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--junit-xml", type=Path)
    args = parser.parse_args()
    cfg = load_config()
    out = cfg.paths.metrics / "phase_02.json"
    if args.junit_xml:
        metrics = {**json.loads(out.read_text()), "pytest": pytest_counts(args.junit_xml)}
    else:
        metrics = build(cfg)
    out.write_text(json.dumps(metrics, indent=2) + "\n")
    print(f"Wrote {out.relative_to(cfg.repo_root)}")


if __name__ == "__main__":
    main()
