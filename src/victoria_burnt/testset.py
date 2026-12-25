"""The Phase 8 test data: which fire a pixel belongs to, its label, and the extra layers the scores need.

data/interim/phase_08/<fire_id>/
  layers.tif    uint8 on the fire's 20 m grid, see ``LAYERS``
  severity.tif  the DataVic severity class on the fire's grid, only for recall by class
  burncube.tif  the three BurnCube layers of C11 on their own 30 m grid, as served
Images, features.tif and labels.tif are where Phases 3 and 4 put them. Nothing here computes a score.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd
import rasterio
import rasterio.enums
import rasterio.features
import rasterio.warp
import shapely
from odc.geo.geobox import GeoBox
from scipy.ndimage import distance_transform_edt

from victoria_burnt import benchmark, composite, dataset, imagery
from victoria_burnt.areas import OpenTestArea
from victoria_burnt.config import Config
from victoria_burnt.imagery import POST, PRE
from victoria_burnt.labels import Region, season_end_year

# own: 1 where the pixel counts for this fire in pooled scores and in the area error. public: 1 on public land.
# edge_class: 0 in the grey zone, then 1, 2, ... for the classes of evaluation.edge_distance_classes_m.
# near_cloud: 1 within evaluation.near_cloud_m of pixels masked as cloud or shadow in either image.
LAYERS = ["own", "public", "edge_class", "near_cloud"]
OUTSIDE_SEVERITY_MAP = 255


def folder(fire_id: str, cfg: Config) -> Path:
    return cfg.paths.interim / "phase_08" / fire_id


def drawn(geometries, geobox: GeoBox) -> np.ndarray:
    """True for pixels whose centre lies in any of the geometries."""
    shapes = [g for g in geometries if not g.is_empty]
    if not shapes:
        return np.zeros(geobox.shape, dtype=bool)
    return rasterio.features.geometry_mask(shapes, geobox.shape, geobox.transform, invert=True)


def own_pixels(fires: gpd.GeoDataFrame, cfg: Config) -> dict[str, np.ndarray]:
    """Per fire, the pixels of its box that count for it in pooled scores and in the area error (C12).

    The owner is the fire whose polygon contains the pixel, otherwise the one with the nearest polygon, among the fires
    whose box holds the pixel. Ties take the first ID. Per-fire scores use the whole box instead.
    """
    res = cfg.resolution_m
    order = fires.sort_values("fire_id")
    boxes = {f.fire_id: imagery.fire_geobox(f.geometry, cfg) for f in order.itertuples(index=False)}
    left = min(b.boundingbox.left for b in boxes.values())
    top = max(b.boundingbox.top for b in boxes.values())
    width = round((max(b.boundingbox.right for b in boxes.values()) - left) / res)
    height = round((top - min(b.boundingbox.bottom for b in boxes.values())) / res)
    nearest, owner, windows = np.full((height, width), np.inf, "float32"), np.full((height, width), -1, "int16"), {}
    for number, fire in enumerate(order.itertuples(index=False)):
        box = boxes[fire.fire_id]
        row, column = round((top - box.boundingbox.top) / res), round((box.boundingbox.left - left) / res)
        window = windows[fire.fire_id] = (slice(row, row + box.shape[0]), slice(column, column + box.shape[1]))
        inside = imagery.polygon_mask(fire.geometry, box)
        if not inside.any():
            raise ValueError(f"{fire.fire_id}: the polygon covers no pixel")
        distance = distance_transform_edt(~inside).astype("float32")
        closer = distance < nearest[window]
        nearest[window][closer], owner[window][closer] = distance[closer], number
    return {fire.fire_id: owner[windows[fire.fire_id]] == number for number, fire in enumerate(order.itertuples(index=False))}


def label_masks(fire: tuple, region: Region, cfg: Config) -> dict[str, np.ndarray]:
    """What C7 and C12 ignore on the fire's grid because of other fires and of the borders.

    other_burnt      land outside the fire's polygon under any other bushfire record of the season, whatever its date, or
                     under any other record (planned burns included) in the C7 time window or without a date
    outside_victoria, outside_aoi
    """
    geobox = imagery.fire_geobox(fire.geometry, cfg)
    box = shapely.box(*geobox.boundingbox)
    others = region.records[region.records.intersects(box) & (region.records["fire_id"] != fire.fire_id)]
    first, last = imagery.image_days(fire.pre_date)[0], imagery.image_days(fire.post_date)[1]
    in_time = others["start"].between(pd.Timestamp(first) - pd.Timedelta(days=cfg.other_burnt_lookback_days), pd.Timestamp(last))
    same_season = others["season"] == season_end_year(fire.season)
    ignored = in_time | (same_season & (others["bushfire"] | others["start"].isna()))
    return {
        "other_burnt": drawn(others.geometry[ignored], geobox) & ~imagery.polygon_mask(fire.geometry, geobox),
        "outside_victoria": ~drawn([region.victoria.intersection(box)], geobox),
        "outside_aoi": ~drawn([region.aoi], geobox),
    }


def edge_class(polygon: shapely.Geometry, geobox: GeoBox, cfg: Config) -> np.ndarray:
    """Distance class to the polygon's own edge, measured as the grey zone is: exact distance of the pixel centre."""
    edge, out = polygon.boundary, np.full(geobox.shape, len(cfg.evaluation.edge_distance_classes_m), "uint8")
    for number, distance in reversed(list(enumerate(cfg.evaluation.edge_distance_classes_m))):
        out[drawn([edge.buffer(distance)], geobox)] = number
    return out


def public_mask(land: gpd.GeoDataFrame, geobox: GeoBox) -> np.ndarray:
    """True where the pixel centre is on public land (PLM25). All other land counts as private."""
    box = shapely.box(*geobox.boundingbox)
    return drawn(land.geometry[land.intersects(box)], geobox)


def _write(path: Path, layers: list[np.ndarray], names: list[str], geobox: GeoBox) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_suffix(".part")
    with rasterio.open(
        part, "w", driver="GTiff", height=geobox.shape[0], width=geobox.shape[1], count=len(layers), dtype=layers[0].dtype,
        crs=str(geobox.crs), transform=geobox.transform, compress="deflate", tiled=True,
    ) as out:  # fmt: skip
        for index, (layer, name) in enumerate(zip(layers, names, strict=True), start=1):
            out.write(layer, index)
            out.set_band_description(index, name)
    part.rename(path)


def write_layers(fire: tuple, layers: dict[str, np.ndarray], cfg: Config) -> None:
    _write(folder(fire.fire_id, cfg) / "layers.tif", [layers[n].astype("uint8") for n in LAYERS], LAYERS, imagery.fire_geobox(fire.geometry, cfg))


def read_layers(fire_id: str, cfg: Config) -> dict[str, np.ndarray]:
    with rasterio.open(folder(fire_id, cfg) / "layers.tif") as src:
        return dict(zip(src.descriptions, src.read(), strict=True))


def burncube_layers(cfg: Config) -> list[str]:
    return [cfg.burncube.burnt_layer, cfg.burncube.second_layer, cfg.burncube.count_layer]


def download_burncube(fire: tuple, aoi: shapely.Geometry | OpenTestArea, cfg: Config) -> None:
    """Save the BurnCube layers for the fire's box without looking at them. Call configure_access() first."""
    path, names = folder(fire.fire_id, cfg) / "burncube.tif", burncube_layers(cfg)
    if path.exists():
        return
    bounds = tuple(imagery.fire_geobox(fire.geometry, cfg).boundingbox)
    with ThreadPoolExecutor(len(names)) as pool:
        read = list(pool.map(lambda name: benchmark.read_burncube(bounds, name, aoi, cfg), names))
    _write(path, [values.astype("float32") for values, _ in read], names, read[0][1])


def read_burncube(fire: tuple, cfg: Config) -> dict[str, np.ndarray]:
    """BURNT, UNBURNT or NO_DATA per layer on the fire's 20 m grid (C11)."""
    with rasterio.open(folder(fire.fire_id, cfg) / "burncube.tif") as src:
        values = dict(zip(src.descriptions, src.read(), strict=True))
        source = GeoBox(src.shape, src.transform, src.crs.to_string())
    target, count = imagery.fire_geobox(fire.geometry, cfg), values[cfg.burncube.count_layer]
    return {
        name: benchmark.to_grid(benchmark.burncube_classes(values[name], count, cfg), source, target)
        for name in (cfg.burncube.burnt_layer, cfg.burncube.second_layer)
    }


def severity_file(cfg: Config) -> Path | None:
    """The severity map, once it has been put in its folder by hand. It is offered through an order form only."""
    files = sorted((cfg.paths.raw / cfg.evaluation.severity["folder"]).glob("*.tif*"))
    if len(files) > 1:
        raise ValueError(f"Expected one severity map, found {[f.name for f in files]}")
    return files[0] if files else None


def write_severity(fire: tuple, source: Path, cfg: Config) -> None:
    """The severity classes on the fire's grid, nearest pixel. Pixels outside the map get OUTSIDE_SEVERITY_MAP."""
    geobox = imagery.fire_geobox(fire.geometry, cfg)
    with rasterio.open(source) as src:
        out = np.full(geobox.shape, OUTSIDE_SEVERITY_MAP, "uint8")
        rasterio.warp.reproject(
            rasterio.band(src, 1), out, dst_transform=geobox.transform, dst_crs=cfg.area_crs, resampling=rasterio.enums.Resampling.nearest,
            src_nodata=OUTSIDE_SEVERITY_MAP, dst_nodata=OUTSIDE_SEVERITY_MAP,
        )  # fmt: skip
    _write(folder(fire.fire_id, cfg) / "severity.tif", [out], ["severity"], geobox)


def read_severity(fire_id: str, cfg: Config) -> np.ndarray | None:
    path = folder(fire_id, cfg) / "severity.tif"
    if not path.exists():
        return None
    with rasterio.open(path) as src:
        return src.read(1)


def build(fire: tuple, region: Region, own: np.ndarray, land: gpd.GeoDataFrame, aoi: shapely.Geometry | OpenTestArea, tag: str, cfg: Config) -> None:
    """Features, labels and layers of one fire from its saved images."""
    masks, geobox = label_masks(fire, region, cfg), imagery.fire_geobox(fire.geometry, cfg)
    outside = {name: masks[name] for name in ("outside_victoria", "outside_aoi")}
    dataset.build(fire, masks["other_burnt"], aoi, tag, cfg, outside=outside)
    near_cloud = composite.near_masked_cloud(fire, PRE, cfg) | composite.near_masked_cloud(fire, POST, cfg)
    write_layers(fire, {"own": own, "public": public_mask(land, geobox), "edge_class": edge_class(fire.geometry, geobox, cfg), "near_cloud": near_cloud}, cfg)
