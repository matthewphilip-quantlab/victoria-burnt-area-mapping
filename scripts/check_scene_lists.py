"""Does the public DEA bucket give the same scenes as the DEA search service? Training fires only.

  python scripts/check_scene_lists.py --part 1 --parts 4    # one quarter of the fires; the parts can run at the same time

Phase 3 saved the answers of the search service for every candidate fire. This lists the same fires and dates from the
bucket and compares the scenes, their files, footprints, times, satellites, grids and data types.
"""

from __future__ import annotations

import argparse
import json
from concurrent.futures import ThreadPoolExecutor
from datetime import date

import pandas as pd
import shapely

from victoria_burnt import imagery
from victoria_burnt.areas import load_candidates, load_test_aoi
from victoria_burnt.config import load_config


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--part", type=int, default=1)
    parser.add_argument("--parts", type=int, default=1)
    args = parser.parse_args()
    cfg = load_config()
    aoi, wanted = load_test_aoi(cfg), [*cfg.imagery.bands, cfg.imagery.mask_band, cfg.imagery.contiguity_band]

    def describe(item: dict) -> dict:
        return {
            "files": {b: item["assets"][b]["href"] for b in wanted}, "time": item["properties"]["datetime"], "platform": item["properties"]["platform"],
            "tile": item["properties"]["odc:region_code"], "maturity": item["properties"]["dea:dataset_maturity"],
            "grids": {b: (item["assets"][b].get("proj:shape"), item["assets"][b].get("proj:transform")) for b in wanted},
            "types": {b: [(r["data_type"], r["nodata"]) for r in item["assets"][b]["raster:bands"]] for b in wanted},
            "crs": item["properties"].get("proj:code") or item["properties"].get("proj:epsg"),
        }  # fmt: skip

    def one(fire) -> dict:
        folder = cfg.paths.interim / cfg.imagery.folder / fire.fire_id
        saved, found, n = json.loads((folder / "items.json").read_text()), {}, 0
        geobox = imagery.fire_geobox(fire.geometry, cfg)
        for role in (imagery.PRE, imagery.POST):
            # The windows of Phase 3, from its table of end dates
            first, last = imagery.date_window(role, fire.start_date, ends[fire.fire_id], cfg)
            for item in imagery.search_items(geobox, first, last, aoi, cfg):
                found.setdefault(f"{role}_{imagery.item_date(item, cfg)}", {})[item.id] = item.to_dict(transform_hrefs=False)
        problems = []
        if set(found) != set(saved):
            problems.append(f"dates differ: {sorted(set(found) ^ set(saved))}")
        for key in set(found) & set(saved):
            old = {i["id"]: i for i in saved[key]}
            n += len(old)
            if set(old) != set(found[key]):
                problems.append(f"{key}: scenes differ, {len(set(old) - set(found[key]))} missing and {len(set(found[key]) - set(old))} extra")
            for i in set(old) & set(found[key]):
                a, b = describe(old[i]), describe(found[key][i])
                problems += [f"{key} {a['tile']}: {name} differs" for name in a if a[name] != b[name]]
                shapes = [shapely.geometry.shape(x["geometry"]) for x in (old[i], found[key][i])]
                if not shapes[0].equals_exact(shapes[1], 1e-5) and shapes[0].symmetric_difference(shapes[1]).area > 1e-6:
                    problems.append(f"{key} {a['tile']}: footprint differs")
        return {"fire_id": fire.fire_id, "n_scenes": n, "problems": problems}

    table = pd.read_csv(cfg.paths.reports / "phase_03" / "fire_end_dates.csv")
    ends = {r.fire_id: date.fromisoformat(r.end_date) for r in table.itertuples()}
    fires = list(load_candidates(cfg).itertuples(index=False))[args.part - 1 :: args.parts]
    with ThreadPoolExecutor(4) as pool:
        rows = list(pool.map(one, fires))
    bad = [r for r in rows if r["problems"]]
    print(json.dumps({"fires": len(rows), "scenes": sum(r["n_scenes"] for r in rows), "fires_with_problems": len(bad)}))
    for row in bad[:5]:
        print(row["fire_id"], row["problems"][:4])


if __name__ == "__main__":
    main()
