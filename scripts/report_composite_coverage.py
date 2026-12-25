"""Would a tier 3 fire have passed C6 without the visual check, or with the other definition of missing data?

  python scripts/report_composite_coverage.py

For every fire in tier 3 and each failing image, the C6 percentages of the composite: with the dates that passed the visual
check and with all dates, and with both definitions of "has data" in the frozen code. ``flag`` is the contiguity flag of the
product, used to select images. ``saved_bands`` asks for a value in all ten saved bands, used to check saved images.
Reads cloud masks only and changes no selection. Writes reports/phase_08/composite_coverage.csv.
"""

from __future__ import annotations

import pandas as pd
import pystac

from victoria_burnt import composite, imagery
from victoria_burnt.areas import OpenTestArea, load_test_aoi
from victoria_burnt.config import assert_test_unlocked, load_config
from victoria_burnt.labels import load_test_region

PHASE = 8


def main() -> None:
    cfg = load_config()
    assert_test_unlocked(PHASE, cfg)
    imagery.configure_access(cfg)
    aoi, reports = OpenTestArea(load_test_aoi(cfg), PHASE, cfg), cfg.paths.reports / "phase_08"
    scenes, fires = pd.read_csv(reports / "scene_log.csv", dtype={"date": str}), pd.read_csv(reports / "test_fires.csv")
    log = pd.read_csv(reports / "visual_check.csv", dtype=str)
    log = log[log["verdict"] == imagery.VERDICT_REJECT]
    by_eye, spec, rows = {k: "" for k in zip(log["fire_id"], log["role"], log["date"])}, cfg.imagery, []
    tier_3 = fires[fires["status"].str.startswith("tier 3")].set_index("fire_id")["status"]
    for fire in load_test_region(PHASE, cfg).events.itertuples(index=False):
        if fire.fire_id not in tier_3.index:
            continue
        geobox, folder = imagery.fire_geobox(fire.geometry, cfg), cfg.paths.interim / "phase_08" / "composite_coverage"
        folder.mkdir(exist_ok=True)
        inside = imagery.polygon_mask(fire.geometry, geobox)

        def masks(role: str, days: list[str], source: str):
            for day in days:
                items = [pystac.Item.from_dict(i) for i in imagery.saved_items(fire, role, day, cfg)]  # noqa: B023
                if source == "flag":
                    fmask, flag = (imagery._load_band(b, "nearest", items, geobox, folder, aoi, cfg) for b in (spec.mask_band, spec.contiguity_band))  # noqa: B023
                    yield fmask, flag == 1
                else:
                    values, fmask, _ = imagery.read_image(imagery.image_paths(fire.fire_id, role, day, cfg))  # noqa: B023
                    yield fmask, (values != spec.reflectance_nodata).all(axis=0)

        for role in (r for r in (imagery.PRE, imagery.POST) if f"{r}-fire image" in tier_3[fire.fire_id]):
            for dates, rejected in (("passed the visual check", by_eye), ("all", {})):
                days = composite.candidates(scenes, fire.fire_id, role, rejected)
                for source in ("flag", "saved_bands"):
                    if source == "saved_bands" and not all(imagery.image_paths(fire.fire_id, role, d, cfg).reflectance.exists() for d in days):
                        continue
                    choice = composite.choose_dates(masks(role, days, source), role, cfg)
                    stats = imagery.pixel_stats(choice.fmask, choice.number > 0, inside, cfg)
                    clear = stats["clear_pct_polygon"], stats["clear_pct_bbox"]
                    rows.append({"fire_id": fire.fire_id, "role": role, "dates": dates, "n_dates": len(days), "has_data": source, "clear_pct_polygon": round(clear[0], 2),
                                 "clear_pct_bbox": round(clear[1], 2), "meets_c6": "no" if imagery.threshold_failures(*clear, cfg) else "yes"})  # fmt: skip
    table = pd.DataFrame(rows)
    table.to_csv(reports / "composite_coverage.csv", index=False)
    print(table.to_string(index=False))


if __name__ == "__main__":
    main()
