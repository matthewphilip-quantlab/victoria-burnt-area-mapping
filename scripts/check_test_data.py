"""Phase 8 Part A: rebuild labels, features, owners and public land at random pixels by another route and compare.

  python scripts/check_test_data.py --region rehearsal --samples 20000   # the rehearsal fires, outside the Test AOI
  python scripts/check_test_data.py --region test --samples 20000        # the test set, after --step build
  python scripts/check_test_data.py --region supplementary --samples 20000  # the versions of C13, after --step build --supplementary

The builder draws polygons on the grid. This script asks exact geometry questions about pixel centres instead (point in
polygon, distance to the nearest edge segment, distance to the nearest cloud pixel) and reads the images itself. It does
not read or compute any model, baseline or BurnCube map. Every class and ignore reason gets an equal share of the sample.
Writes reports/phase_08/pixel_check_<region>.csv.
"""

from __future__ import annotations

import argparse
import json
import pickle
from dataclasses import replace

import geopandas as gpd
import numpy as np
import pandas as pd
import rasterio
import shapely
from scipy.spatial import cKDTree

from victoria_burnt import labels, supplement
from victoria_burnt.config import Config, assert_test_unlocked, load_config

# Written out here on purpose, so that a wrong code in the package would show.
REASON = {0: "used", 1: "grey_zone", 2: "no_data", 3: "cloud_or_shadow", 4: "snow", 5: "water", 6: "other_burnt_land", 7: "undefined_index", 8: "outside_victoria", 9: "outside_aoi"}
CLOUD, SHADOW, SNOW, WATER = 2, 3, 4, 5


def segments(geometry: shapely.Geometry) -> np.ndarray:
    """Every edge of a polygon as its own two-point line."""
    coords, ring = shapely.get_coordinates(shapely.get_parts(shapely.get_rings(shapely.get_parts(geometry))), return_index=True)
    same = ring[1:] == ring[:-1]
    return shapely.linestrings(np.stack([coords[:-1][same], coords[1:][same]], axis=1))


def in_any(points: np.ndarray, geometries: np.ndarray) -> np.ndarray:
    found = np.zeros(len(points), dtype=bool)
    if len(geometries):
        found[shapely.STRtree(points).query(geometries, predicate="contains")[1]] = True
    return found


def near(points_xy: np.ndarray, mask: np.ndarray, transform, distance: float) -> np.ndarray:
    rows, cols = np.nonzero(mask)
    if not len(rows):
        return np.zeros(len(points_xy), dtype=bool)
    tree = cKDTree(np.column_stack(transform * (cols + 0.5, rows + 0.5)))
    return np.isfinite(tree.query(points_xy, distance_upper_bound=distance + 0.01)[0])


def check_composite(fire, role: str, index: np.ndarray, xy: np.ndarray, transform, image: dict, fmask: np.ndarray, cfg: Config) -> dict:
    """C12, date by date from the anchor: the first usable date must be the one saved, with the values of that date's image."""
    folder = cfg.paths.interim / cfg.imagery.folder / fire.fire_id
    with rasterio.open(folder / f"{role}_{getattr(fire, f'{role}_date')}_dates.tif") as src:
        number, near_saved, days = src.read(1).ravel()[index], src.read(2).ravel()[index] == 1, src.tags()["dates"].split()
    wanted, values_differ, unusable = np.zeros(len(index), "uint8"), 0, np.zeros(len(index), "uint8")
    from victoria_burnt import imagery  # only to find the cached masks of each date

    geobox = imagery.fire_geobox(fire.geometry, cfg)
    for n, day in enumerate(days, start=1):
        items = [imagery.pystac.Item.from_dict(i) for i in imagery.saved_items(fire, role, day, cfg)]
        one, data = (imagery._load_band(b, "nearest", items, geobox, folder / "composite_masks", None, cfg) for b in (cfg.imagery.mask_band, cfg.imagery.contiguity_band))
        value, has = one.ravel()[index], data.ravel()[index] == 1
        free = has & (value > 0) & ~near(xy, np.isin(one, [CLOUD, SHADOW]), transform, cfg.valid_pixels.grow_m)
        excluded = [SNOW, WATER] if role == "pre" else [SNOW]
        wanted[(wanted == 0) & free & ~np.isin(value, excluded)] = n
        unusable[(unusable == 0) & free & np.isin(value, excluded)] = n
        if (number == n).any():
            with rasterio.open(folder / f"{role}_{day}_nbart.tif") as src:
                for i, name in enumerate(src.descriptions):
                    values_differ += int((src.read(i + 1).ravel()[index] != image[name])[number == n].sum())
    wanted = np.where(wanted == 0, unusable, wanted)
    return {"date_differs": int((wanted != number).sum()), "values_differ": values_differ, "empty": int((number == 0).sum()), "near": near_saved}


def check(fire, fires: gpd.GeoDataFrame, region, land: gpd.GeoDataFrame, samples: int, cfg: Config) -> dict:
    rng = np.random.default_rng(cfg.seed)
    with rasterio.open(cfg.paths.processed / fire.fire_id / "labels.tif") as src:
        (label, reason), transform, bounds = src.read(), src.transform, src.bounds
    groups = [np.flatnonzero((reason == code).ravel() & (label == value).ravel()) for code in REASON for value in np.unique(label)]
    groups = [g for g in groups if len(g)]
    index = np.concatenate([rng.choice(g, min(len(g), samples // len(groups)), replace=False) for g in groups])
    rows, cols = np.unravel_index(index, label.shape)
    xy = np.column_stack(transform * (cols + 0.5, rows + 0.5))
    points = shapely.points(xy)

    box = shapely.box(*bounds)
    inside = in_any(points, shapely.get_parts(fire.geometry))
    edges = shapely.STRtree(segments(fire.geometry))
    grey = np.zeros(len(points), dtype=bool)
    grey[edges.query(points, predicate="dwithin", distance=cfg.grey_zone_m)[0]] = True
    folder = cfg.paths.interim / cfg.imagery.folder / fire.fire_id
    image, mask = {}, {}
    for role in ("pre", "post"):
        day = getattr(fire, f"{role}_date")
        with rasterio.open(folder / f"{role}_{day}_nbart.tif") as src:
            image[role] = {name: src.read(i + 1).ravel()[index].astype("float64") for i, name in enumerate(src.descriptions)}
        with rasterio.open(folder / f"{role}_{day}_fmask.tif") as src:
            mask[role] = src.read(1)
    cloud = np.zeros(len(points), dtype=bool)
    composites = {role: check_composite(fire, role, index, xy, transform, image[role], mask[role].ravel()[index], cfg) for role in mask if getattr(fire, f"{role}_date").startswith("composite")}
    close = np.zeros(len(points), dtype=bool)
    for role in mask:
        if role in composites:
            close |= composites[role].pop("near")
            continue
        marked = np.isin(mask[role], [CLOUD, SHADOW])
        cloud |= near(xy, marked, transform, cfg.valid_pixels.grow_m)
        grown = marked.copy()
        rows_, cols_ = np.nonzero(marked)
        reach = int(cfg.valid_pixels.grow_m // cfg.resolution_m)
        for dy in range(-reach, reach + 1):
            for dx in range(-reach, reach + 1):
                if dy * dy + dx * dx <= reach * reach:
                    y, x = rows_ + dy, cols_ + dx
                    ok = (y >= 0) & (x >= 0) & (y < marked.shape[0]) & (x < marked.shape[1])
                    grown[y[ok], x[ok]] = True
        close |= near(xy, grown, transform, cfg.evaluation.near_cloud_m)
    at = {role: mask[role].ravel()[index] for role in mask}
    missing = np.any([v == cfg.imagery.reflectance_nodata for bands in image.values() for v in bands.values()] + [at["pre"] == 0, at["post"] == 0], axis=0)
    others = region.records[(region.records["fire_id"] != fire.fire_id) & region.records.intersects(box)]
    dates = {role: getattr(fire, f"{role}_date").removeprefix("composite_").split("_") for role in ("pre", "post")}
    first = pd.Timestamp(dates["pre"][0]) - pd.Timedelta(days=cfg.other_burnt_lookback_days)
    this_season = others["season"] == 2000 + int(fire.season[-2:])
    in_time = (others["start"] >= first) & (others["start"] <= pd.Timestamp(dates["post"][-1]))
    other = in_any(points, others.geometry[in_time | (this_season & (others["bushfire"] | others["start"].isna()))].to_numpy()) & ~inside
    outside = ~in_any(points, shapely.get_parts(region.victoria.intersection(box)))
    beyond = ~in_any(points, np.array([region.aoi]))
    ratio = lambda role, a, b: np.divide(image[role][a] - image[role][b], image[role][a] + image[role][b], out=np.full(len(points), np.nan), where=image[role][a] + image[role][b] > 0)  # noqa: E731
    pairs = cfg.features.indices
    index_values = {f"{role}_{name}": ratio(role, *pair) for role in image for name, pair in pairs.items()}
    undefined = ~missing & np.any([~np.isfinite(v) for v in index_values.values()], axis=0)
    snow, water = (at["pre"] == SNOW) | (at["post"] == SNOW), at["pre"] == WATER
    # highest priority first
    wanted = np.select([outside, beyond, grey, missing, cloud, snow, water, other, undefined], [8, 9, 1, 2, 3, 4, 5, 6, 7], default=0)
    wanted_label = np.where(wanted != 0, 255, inside.astype(int))

    with rasterio.open(cfg.paths.processed / fire.fire_id / "features.tif") as src:
        saved = {n: src.read(i + 1).ravel()[index] for i, n in enumerate(src.descriptions) if n in ("dnbr", "pre_ndvi", "post_nbr", "pre_nbart_swir_3")}
    truth = {
        "dnbr": index_values["pre_nbr"] - index_values["post_nbr"], "pre_ndvi": index_values["pre_ndvi"], "post_nbr": index_values["post_nbr"],
        "pre_nbart_swir_3": image["pre"]["nbart_swir_3"] / cfg.features.reflectance_scale,
    }  # fmt: skip
    use = wanted == 0
    worst = max(float(np.abs(saved[n][use] - truth[n][use]).max()) for n in truth)

    with rasterio.open(cfg.paths.interim / "phase_08" / fire.fire_id / "layers.tif") as src:
        layers = {n: src.read(i + 1).ravel()[index] for i, n in enumerate(src.descriptions)}
    public = in_any(points, land.geometry[land.intersects(box)].to_numpy())
    to_own_edge = edges.query_nearest(points, all_matches=False, return_distance=True)[1]
    on_limit = np.abs(to_own_edge - cfg.grey_zone_m) < 0.02  # the drawn buffer is a polygon and about 1 cm too small
    wanted_edge = np.digitize(to_own_edge, cfg.evaluation.edge_distance_classes_m, right=True)
    unclear = np.min(np.abs(to_own_edge[:, None] - np.array(cfg.evaluation.edge_distance_classes_m)), axis=1) < 0.05  # the buffer edge is within centimetres
    # owner: the nearest polygon among the fires whose box holds the pixel. Near-ties (under two pixels) are left out.
    res, distance = cfg.resolution_m, []
    for geometry in fires.geometry:
        x0, y0, x1, y1 = geometry.bounds
        held = (xy[:, 0] > np.floor(x0 / res) * res) & (xy[:, 0] < np.ceil(x1 / res) * res) & (xy[:, 1] > np.floor(y0 / res) * res) & (xy[:, 1] < np.ceil(y1 / res) * res)
        d = np.full(len(points), np.inf)
        if held.any():
            shapely.prepare(geometry)
            _, to_edge = shapely.STRtree(segments(geometry)).query_nearest(points[held], all_matches=False, return_distance=True)
            d[held] = np.where(shapely.contains(geometry, points[held]), 0, to_edge)
        distance.append(d)
    distance = np.array(distance)
    me = fires["fire_id"].tolist().index(fire.fire_id)
    rivals = np.delete(distance, me, axis=0).min(axis=0) if len(fires) > 1 else np.full(len(points), np.inf)
    clear_case = np.abs(np.where(np.isfinite(rivals), rivals, 1e9) - distance[me]) > 2 * res
    return {
        "fire_id": fire.fire_id, "pixels": len(points), **{f"n_{REASON[c]}": int((reason.ravel()[index] == c).sum()) for c in REASON},
        "label_differs": int((label.ravel()[index] != wanted_label)[~on_limit].sum()), "reason_differs": int((reason.ravel()[index] != wanted)[~on_limit].sum()),
        "left_out_within_2_cm_of_the_40_m_limit": int(on_limit.sum()),
        "largest_feature_difference": worst, "public_differs": int((public != (layers["public"] == 1)).sum()),
        "edge_class_differs": int((wanted_edge != layers["edge_class"])[~unclear].sum()), "near_cloud_differs": int((close != (layers["near_cloud"] == 1)).sum()),
        **{f"{role}_composite_{k}": v for role, found in composites.items() for k, v in found.items()},
        "owner_checked": int(clear_case.sum()), "owner_differs": int(((layers["own"] == 1) != (distance[me] < rivals))[clear_case].sum()),
    }  # fmt: skip


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--region", choices=["rehearsal", "test", "supplementary"], required=True)
    parser.add_argument("--samples", type=int, required=True, help="pixels per fire")
    args = parser.parse_args()
    cfg = load_config()
    if args.region != "rehearsal":
        assert_test_unlocked(8, cfg)
    region = pickle.loads((cfg.paths.interim / "phase_08" / f"region_{args.region.replace('supplementary', 'test')}.pkl").read_bytes())["region"]
    out = cfg.paths.reports / "phase_08"
    if args.region == "rehearsal":
        fires = json.loads((cfg.paths.metrics / "phase_08_data.json").read_text())["rehearsal"]["fires"]
        pairs, base = pd.DataFrame(fires), cfg.paths.interim / "phase_08" / "rehearsal"
        land_cfg, cfg = cfg, replace(cfg, paths=replace(cfg.paths, interim=base / "interim", processed=base / "processed"))
    else:
        pairs, land_cfg = pd.read_csv(out / "image_pairs.csv", dtype=str), cfg
        cfg = replace(cfg, paths=replace(cfg.paths, processed=cfg.paths.interim / "phase_08" / "test_datasets"))
    fires = region.events.merge(pairs[["fire_id", "pre_date", "post_date"]], on="fire_id")
    rivals = {fire: fires for fire in fires["fire_id"]}  # the fires that share the pixels of the boxes
    if args.region == "supplementary":
        region, _ = supplement.supplementary_region(region, pd.read_csv(out / "corrected_dates.csv"))
        cfg, pairs = supplement.supplementary_config(land_cfg), pd.read_csv(out / "supplementary_image_pairs.csv", dtype=str)
        official, fires = fires, region.events.merge(pairs[["fire_id", "pre_date", "post_date"]], on="fire_id")
        rivals = {fire: supplement.scored_with(official, fires, fire) for fire in fires["fire_id"]}
    land = labels._read_pages(land_cfg, cfg.sources.plm25.folder, cfg.labels.columns.geometry)
    land = land[land.intersects(region.aoi)]
    rows = []
    for fire in fires.itertuples(index=False):
        rows.append(check(fire, rivals[fire.fire_id], region, land, args.samples, cfg))
        print(rows[-1], flush=True)
    table = pd.DataFrame(rows)
    table.to_csv(out / f"pixel_check_{args.region}.csv", index=False)
    print(table.drop(columns="fire_id").sum().to_string())


if __name__ == "__main__":
    main()
