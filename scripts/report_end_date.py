"""Phase 8 Part A, point 11: how the C2 end date of one test fire comes about. Reads saved hotspots, changes no rule.

  python scripts/report_end_date.py --fire 2020-W202045016 --after 2020-03-31

Writes reports/phase_08/end_date_<fire_id>_{weeks,gaps,late}.csv and a map of the late detections. Run --step select first.
"""

from __future__ import annotations

import argparse
from datetime import date

import geopandas as gpd
import numpy as np
import pandas as pd
import shapely
from scipy.sparse.csgraph import connected_components
from scipy.spatial import cKDTree

from victoria_burnt import hotspots, labels
from victoria_burnt.areas import OpenTestArea, load_test_aoi
from victoria_burnt.config import load_config
from victoria_burnt.imagery import plt


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--fire", required=True)
    parser.add_argument("--after", type=date.fromisoformat, required=True, help="describe the detections after this date")
    args = parser.parse_args()
    cfg = load_config()
    aoi = OpenTestArea(load_test_aoi(cfg), 8, cfg)
    region = pd.read_pickle(cfg.paths.interim / "phase_08" / "region_test.pkl")["region"]
    fire = region.events.set_index("fire_id").loc[args.fire]
    files = sorted((cfg.paths.raw / cfg.hotspots.folder / "test").glob(f"{args.fire}_*.csv"))
    raw = pd.concat([pd.read_csv(f) for f in files], ignore_index=True)
    points = hotspots.select_detections(raw, fire.geometry, aoi, cfg)
    result = hotspots.estimate_end_date(fire.start_date, points["local_date"], cfg)
    used = points[(points["local_date"] >= fire.start_date) & (points["local_date"] <= result.end_date)].copy()
    used["day"] = pd.to_datetime(used["local_date"])
    out = cfg.paths.reports / "phase_08"

    # Every evaluated fire: was its area already burning before the recorded start?
    rows = []
    for other in region.events[region.events["area_ha"] >= cfg.min_fire_area_ha].itertuples():
        saved = [pd.read_csv(f) for f in sorted((cfg.paths.raw / cfg.hotspots.folder / "test").glob(f"{other.fire_id}_*.csv"))]
        found = hotspots.select_detections(pd.concat(saved, ignore_index=True), other.geometry, aoi, cfg)
        end = hotspots.estimate_end_date(other.start_date, found["local_date"], cfg).end_date
        early = found[found["local_date"] < other.start_date]
        rows.append({"fire_id": other.fire_id, "area_ha": round(other.area_ha, 1), "start_date": other.start_date, "end_date": end,
                     "detections_start_to_end": int(found["local_date"].between(other.start_date, end).sum()), "searched_from": (pd.Timestamp(other.start_date) - pd.Timedelta(days=cfg.hotspot_end_date.early_detection_days)).date(),
                     "detections_before_start": len(early), "days_with_detections_before_start": early["local_date"].nunique(), "first_detection_before_start": early["local_date"].min() if len(early) else None})  # fmt: skip
    table = pd.DataFrame(rows)
    table.to_csv(out / "detections_before_start.csv", index=False)
    print(table.to_string(index=False))

    weeks = used.resample("W-MON", on="day", label="left", closed="left").agg(detections=("id", "size"), days_with_detections=("local_date", "nunique"))
    weeks.rename_axis("week_from_monday").to_csv(out / f"end_date_{args.fire}_weeks.csv")
    days = np.sort(used["day"].unique())
    gaps = pd.DataFrame({"last_detection": days[:-1], "next_detection": days[1:]})
    gaps["gap_days"] = (gaps["next_detection"] - gaps["last_detection"]).dt.days
    gaps["detections_after_the_gap"] = [int((used["day"] >= d).sum()) for d in gaps["next_detection"]]
    gaps = gaps.sort_values("gap_days", ascending=False, kind="stable").head(8)
    gaps.to_csv(out / f"end_date_{args.fire}_gaps.csv", index=False)

    late = used[used["local_date"] > args.after].reset_index(drop=True)
    buffer, col = cfg.hotspot_end_date.buffer_m, region.records
    burns = col[~col["bushfire"] & (col["start"] > pd.Timestamp(args.after)) & (col["start"] <= pd.Timestamp(result.end_date) + pd.Timedelta(days=cfg.hotspot_end_date.max_gap_days))]
    inside = shapely.intersects(fire.geometry, late.geometry.to_numpy())
    pairs = burns.sindex.query(late.geometry.buffer(buffer).to_numpy(), predicate="intersects")
    near = np.zeros(len(late), bool)
    for point, burn in zip(*pairs):
        near[point] |= abs((late["day"].iloc[point] - burns["start"].iloc[burn]).days) <= cfg.hotspot_end_date.max_gap_days
    xy = shapely.get_coordinates(late.geometry.to_numpy())
    tree = cKDTree(xy)
    _, group = connected_components(tree.sparse_distance_matrix(tree, 2 * buffer))
    late["group"], late["inside"], late["near_planned_burn"] = group, inside, near
    lonlat = late.to_crs(cfg.hotspots.source_crs)
    late["lon"], late["lat"] = lonlat.geometry.x, lonlat.geometry.y
    table = late.groupby("group").agg(
        detections=("id", "size"), first=("local_date", "min"), last=("local_date", "max"), lon=("lon", "mean"), lat=("lat", "mean"),
        inside_the_polygon=("inside", "sum"), near_a_recorded_planned_burn=("near_planned_burn", "sum"),
    )  # fmt: skip
    table.round(3).sort_values("detections", ascending=False).to_csv(out / f"end_date_{args.fire}_late.csv", index=False)

    figure, axis = plt.subplots(figsize=(10, 7), layout="constrained")
    gpd.GeoSeries([fire.geometry], crs=cfg.area_crs).plot(ax=axis, color="#e6e0d6", edgecolor="#8c8c8c", linewidth=0.4)
    x0, y0, x1, y1 = shapely.buffer(fire.geometry, buffer).bounds
    if len(burns):
        burns.plot(ax=axis, color="#7fb7e6", edgecolor="#1f4e9c", linewidth=0.5)
    shown = axis.scatter(xy[:, 0], xy[:, 1], c=(late["day"] - pd.Timestamp(args.after)).dt.days, s=9, cmap="inferno_r")
    figure.colorbar(shown, ax=axis, shrink=0.6, label=f"days after {args.after}")
    axis.set(xticks=[], yticks=[], xlabel="", ylabel="", xlim=(x0, x1), ylim=(y0, y1))
    axis.set_title(f"{args.fire}: detections after {args.after} (dots) and planned burns recorded then (blue)", fontsize=10)
    path = cfg.paths.figures / "phase_08" / f"end_date_{args.fire}.png"
    path.parent.mkdir(parents=True, exist_ok=True)
    figure.savefig(path, dpi=110)

    print(f"start {fire.start_date}  C2 end {result.end_date}  detections {result.n_detections} on {result.n_detection_dates} days  flags {result.flags}")
    print(weeks.to_string(), gaps.to_string(index=False), sep="\n")
    print(f"after {args.after}: {len(late)} detections, {int(inside.sum())} inside the polygon, {int(near.sum())} within {buffer} m and {cfg.hotspot_end_date.max_gap_days} days of a planned burn; {len(burns)} such burn records")
    print(table.round(3).sort_values("detections", ascending=False).head(12).to_string(index=False))


if __name__ == "__main__":
    main()
