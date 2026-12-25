"""Phase 8 Part A2, point 8: the detections of the fires C13 applies to. Reads saved hotspots and tables, changes no rule.

  python scripts/report_corrected_dates.py      # after --step dates; again after both --step select, for the image columns

Writes reports/phase_08/corrected_dates_<fire_id>_weeks.csv and corrected_dates_images.csv: how many of the detections from
the corrected start to the C2 end lie up to the day of each pre-fire image, and after the first day of each post-fire image.
"""

from __future__ import annotations

import pandas as pd

from victoria_burnt import hotspots, imagery, supplement
from victoria_burnt.areas import OpenTestArea, load_test_aoi
from victoria_burnt.config import load_config


def main() -> None:
    cfg = load_config()
    aoi, out = OpenTestArea(load_test_aoi(cfg), 8, cfg), cfg.paths.reports / "phase_08"
    events = pd.read_pickle(cfg.paths.interim / "phase_08" / "region_test.pkl")["region"].events
    dates = pd.read_csv(out / "corrected_dates.csv", parse_dates=["corrected_start", "c2_end_date"])
    rows = []
    for row in dates[dates["c13_applies"]].itertuples():
        fire = next(events[events["fire_id"] == row.fire_id].itertuples(index=False))
        points, _ = hotspots.fire_detections(fire, aoi, cfg)
        day = pd.to_datetime(points["local_date"])
        used = points.assign(day=day)[day.between(row.corrected_start, row.c2_end_date)]
        weeks = used.resample("W-MON", on="day", label="left", closed="left").agg(detections=("id", "size"), days_with_detections=("local_date", "nunique"))
        weeks["share_so_far_pct"] = (100 * weeks["detections"].cumsum() / len(used)).round(2)
        weeks.rename_axis("week_from_monday").to_csv(out / f"corrected_dates_{row.fire_id}_weeks.csv")
        print(weeks.to_string())
        for version, prefix, fire_id in (("official", "", row.fire_id), ("supplementary", "supplementary_", supplement.supplementary_id(row.fire_id))):
            path = out / f"{prefix}scene_log.csv"
            if not path.exists():
                continue
            log = pd.read_csv(path)
            log = log[(log["fire_id"] == fire_id) & log["decision"].isin([imagery.ACCEPTED, "composite"])]
            for image in log.itertuples():
                here = pd.Timestamp(image.date)
                rows.append({"fire_id": row.fire_id, "version": version, "role": image.role, "date": image.date, "decision": image.decision,
                             "detections_up_to_that_day": int((used["day"] <= here).sum()), "share_pct": round(100 * float((used["day"] <= here).mean()), 2), "detections": len(used)})  # fmt: skip
    if rows:
        table = pd.DataFrame(rows)
        table.to_csv(out / "corrected_dates_images.csv", index=False)
        print(table.to_string(index=False))


if __name__ == "__main__":
    main()
