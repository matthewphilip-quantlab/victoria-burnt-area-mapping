"""The Phase 8 test data: which fire a pixel belongs to, its label, and the extra layers the scores need.

data/interim/phase_08/<fire_id>/
  layers.tif    uint16 on the fire's 20 m grid, see ``LAYERS``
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
import rasterio.features
import shapely
from odc.geo.geobox import GeoBox
from scipy.ndimage import distance_transform_edt

from victoria_burnt import benchmark, dataset, imagery
from victoria_burnt.areas import OpenTestArea
from victoria_burnt.config import Config
from victoria_burnt.labels import Region

# own: 1 where the pixel is scored with this fire. public: 1 on public land. outside_pair: 1 where the burnt label comes
# only from fires that did not start between the two images. edge_m: metres to the nearest label edge.
LAYERS = ["own", "public", "outside_pair", "edge_m"]


def folder(fire_id: str, cfg: Config) -> Path:
    return cfg.paths.interim / "phase_08" / fire_id


def drawn(geometries, geobox: GeoBox) -> np.ndarray:
    """True for pixels whose centre lies in any of the geometries."""
    shapes = [g for g in geometries if not g.is_empty]
    if not shapes:
        return np.zeros(geobox.shape, dtype=bool)
    return rasterio.features.geometry_mask(shapes, geobox.shape, geobox.transform, invert=True)


def own_pixels(fires: gpd.GeoDataFrame, cfg: Config) -> dict[str, np.ndarray]:
    """Per fire, the pixels of its box that are scored with its images. Every pixel of the joined boxes has one owner.

    The owner is the fire whose polygon is nearest (distance 0 inside it) among the fires whose box holds the pixel.
    Ties take the larger fire, then the first ID. Boxes overlap, so without this rule a pixel would count twice.
    """
    res = cfg.resolution_m
    order = fires.sort_values(["area_ha", "fire_id"], ascending=[False, True])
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


def label_masks(fire: tuple, region: Region, cfg: Config) -> dict:
    """The burnt land near the fire's box (C1) and the masks of C7, for one image pair."""
    geobox = imagery.fire_geobox(fire.geometry, cfg)
    box = shapely.box(*geobox.boundingbox)
    near = region.bushfires[region.bushfires.intersects(box.buffer(2 * cfg.grey_zone_m))]
    burnt = shapely.union_all(near.geometry.to_numpy())
    inside = imagery.polygon_mask(burnt, geobox)
    pre, post = pd.Timestamp(fire.pre_date), pd.Timestamp(fire.post_date)
    others = region.others[region.others.intersects(box)]
    in_time = others["start"].between(pre - pd.Timedelta(days=cfg.other_burnt_lookback_days), post)
    undated = others["start"].isna() & (others["season"] == region.bushfires["season"].iloc[0])
    between = near["start"].gt(pre) & near["start"].le(post)
    return {
        "burnt": burnt,
        "other_burnt": drawn(others.geometry[in_time | undated], geobox) & ~inside,
        "outside_victoria": ~drawn([region.victoria.intersection(box)], geobox),
        "outside_pair": inside & ~drawn(near.geometry[between], geobox),
        "edge_m": np.where(inside, distance_transform_edt(inside), distance_transform_edt(~inside)) * cfg.resolution_m if inside.any() and not inside.all() else np.full(inside.shape, np.inf),
    }  # fmt: skip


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


def write_layers(fire: tuple, own: np.ndarray, public: np.ndarray, masks: dict, cfg: Config) -> None:
    edge = np.clip(masks["edge_m"], 0, np.iinfo("uint16").max)
    layers = [layer.astype("uint16") for layer in (own, public, masks["outside_pair"], edge)]
    _write(folder(fire.fire_id, cfg) / "layers.tif", layers, LAYERS, imagery.fire_geobox(fire.geometry, cfg))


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


def build(fire: tuple, region: Region, own: np.ndarray, land: gpd.GeoDataFrame, aoi: shapely.Geometry | OpenTestArea, tag: str, cfg: Config) -> None:
    """Features, labels and layers of one fire from its saved images."""
    masks = label_masks(fire, region, cfg)
    dataset.build(fire, masks["other_burnt"], aoi, tag, cfg, burnt=masks["burnt"], outside_victoria=masks["outside_victoria"])
    write_layers(fire, own, public_mask(land, imagery.fire_geobox(fire.geometry, cfg)), masks, cfg)
