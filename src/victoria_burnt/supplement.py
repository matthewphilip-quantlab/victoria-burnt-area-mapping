"""The supplementary version of a test fire whose recorded start date is wrong (PRD C13).

It is the same polygon with corrected dates, under its own fire ID, in its own folders and with its own pixel ownership.
Everything else is the code of the official version: C2 windows, C6, the C12 tiers and the C7 masks. The official set is
made without this module, so a supplementary fire cannot enter it.
"""

from __future__ import annotations

from dataclasses import replace

import geopandas as gpd
import pandas as pd

from victoria_burnt.config import Config
from victoria_burnt.labels import Region

SUFFIX = "-C13"


def supplementary_id(fire_id: str) -> str:
    return fire_id + SUFFIX


def official_id(fire_id: str) -> str:
    return fire_id.removesuffix(SUFFIX)


def is_supplementary(fire_id: str) -> bool:
    return fire_id.endswith(SUFFIX)


def supplementary_config(cfg: Config) -> Config:
    """Images, layers and datasets of the supplementary versions, apart from every official file. Raw data are shared."""
    base = cfg.paths.interim / "phase_08" / "supplementary"
    return replace(cfg, paths=replace(cfg.paths, interim=base / "interim", processed=base / "datasets"))


def supplementary_region(region: Region, dates: pd.DataFrame) -> tuple[Region, pd.DataFrame]:
    """The region with only the fires C13 applies to, under their own IDs and with the corrected start, and their end dates.

    The fire's own records get the new ID too, so they are not taken for another fire in its box.
    """
    wanted = dates[dates["c13_applies"]].set_index("fire_id")
    events = region.events[region.events["fire_id"].isin(wanted.index)].reset_index(drop=True)
    if len(events) != len(wanted):
        raise ValueError("C13 dates for fires that are not in the region")
    ids = {f: supplementary_id(f) for f in events["fire_id"]}
    corrected = events.assign(fire_id=events["fire_id"].map(ids), start_date=events["fire_id"].map(wanted["corrected_start"]))
    records = region.records.assign(fire_id=region.records["fire_id"].replace(ids))
    ends = pd.DataFrame({"fire_id": corrected["fire_id"], "start_date": corrected["start_date"], "end_date": events["fire_id"].map(wanted["corrected_end"])})
    return replace(region, events=corrected, records=records), ends


def scored_with(official: gpd.GeoDataFrame, supplementary: gpd.GeoDataFrame, fire_id: str) -> gpd.GeoDataFrame:
    """The scored official fires with one supplementary version added, or put in place of its official version (C13)."""
    this = supplementary[supplementary["fire_id"] == fire_id]
    others = official[official["fire_id"] != official_id(fire_id)]
    if len(this) != 1 or official["fire_id"].map(is_supplementary).any():
        raise ValueError(f"{fire_id}: expected one supplementary fire and official fires only")
    return gpd.GeoDataFrame(pd.concat([others, this], ignore_index=True), geometry="geometry", crs=official.crs)
