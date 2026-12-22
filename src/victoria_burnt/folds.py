"""Validation folds grouped by fire (PRD C8)."""

from __future__ import annotations

import geopandas as gpd
import numpy as np
import pandas as pd
import shapely

from victoria_burnt.config import Config


def fire_groups(fires: gpd.GeoDataFrame, cfg: Config) -> pd.Series:
    """Group name per fire. Bounding boxes within ``group_distance_m`` are linked, and links chain.

    Seasons play no part. Groups are numbered by their first fire ID, so the names do not depend on row order.
    """
    if fires.crs != cfg.area_crs:
        raise ValueError(f"fires must be in {cfg.area_crs}, got {fires.crs}")
    fires = fires.sort_values("fire_id")
    boxes = shapely.box(*fires.bounds.to_numpy().T)
    near = shapely.distance(boxes[:, None], boxes[None, :]) <= cfg.folds.group_distance_m
    label = np.arange(len(fires))
    while True:  # every fire takes the lowest label among its neighbours until nothing changes
        lowest = np.where(near, label, len(fires)).min(axis=1)
        if (lowest == label).all():
            break
        label = lowest
    number = pd.factorize(label)[0] + 1
    return pd.Series([f"G{n:02d}" for n in number], index=fires.index).sort_index()


def assign_folds(fires: gpd.GeoDataFrame, cfg: Config) -> pd.DataFrame:
    """fire_id, group and fold (1 to ``n_folds``).

    Groups are placed one by one, most fires first, then largest area. Each goes to the fold with the
    fewest fires, then the smallest area. The config seed only orders groups that are equal in both.
    """
    table = pd.DataFrame({"fire_id": fires["fire_id"], "group": fire_groups(fires, cfg), "area_ha": fires["area_ha"]})
    groups = table.groupby("group").agg(n=("fire_id", "size"), area=("area_ha", "sum")).sort_index()
    groups["tie"] = np.random.default_rng(cfg.seed).permutation(len(groups))
    groups = groups.sort_values(["n", "area", "tie"], ascending=[False, False, True])
    load = {fold: (0, 0.0) for fold in range(1, cfg.folds.n_folds + 1)}
    chosen = {}
    for group in groups.itertuples():
        fold = min(load, key=lambda f: (*load[f], f))
        load[fold] = (load[fold][0] + group.n, load[fold][1] + group.area)
        chosen[group.Index] = fold
    return table.assign(fold=table["group"].map(chosen))[["fire_id", "group", "fold"]]
