"""Audit tables and figures for the Phase 2 label EDA.

Every function takes labels that already went through ``exclude_test`` (via
``labels.load_labels``). The Test AOI is only ever drawn as an outline.
"""

from __future__ import annotations

from pathlib import Path

import geopandas as gpd
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import shapely
from matplotlib.lines import Line2D
from matplotlib.patches import Patch
from matplotlib.ticker import FuncFormatter, PercentFormatter

from victoria_burnt.config import Config
from victoria_burnt.labels import M2_PER_HA, dissolve_events, season_end_year, season_label

# Colours (colour-blind safe pair) and text inks shared by all figures
BLUE, ORANGE = "#257de0", "#f47230"
INK, MUTED, GRID, LAND = "#191919", "#666666", "#e4e4e4", "#f1f1ef"
DERIVED_COLUMNS = ["geometry", "geometry_repaired", "event_id"]


# --- tables -----------------------------------------------------------------------------------


def _is_blank(values: pd.Series) -> pd.Series:
    return values.isna() | (values.astype(str).str.strip() == "")


def in_scope(records: pd.DataFrame, fire_type: str, cfg: Config) -> pd.DataFrame:
    col = cfg.labels.columns
    first, last = season_end_year(cfg.fire_seasons.first), season_end_year(cfg.fire_seasons.last)
    return records[(records[col.fire_type] == fire_type) & records[col.season].between(first, last)]


def schema_audit(records: gpd.GeoDataFrame, published: dict[str, str], cfg: Config, n_examples: int = 3) -> pd.DataFrame:
    """Every source column: type as published, share of null or blank values, first distinct values.

    ``published`` maps column names to types (``download.read_schema``). FID is added by the server.
    """
    bushfires = in_scope(records, cfg.labels.bushfire_type, cfg)
    rows = []
    for name in records.columns.drop(DERIVED_COLUMNS):
        blank = _is_blank(records[name])
        values = records.loc[~blank, name]
        rows.append(
            {
                "column": name,
                "type": published.get(name, "string (server feature ID)"),
                "null_pct": round(100 * blank.mean(), 2),
                "null_pct_in_scope_bushfires": round(100 * _is_blank(bushfires[name]).mean(), 2),
                "examples": " | ".join(str(v)[:40] for v in values.drop_duplicates().head(n_examples)),
            }
        )
    types = "/".join(sorted(records.geometry.geom_type.unique()))
    rows.append({"column": cfg.labels.columns.geometry, "type": types, "null_pct": 0.0, "null_pct_in_scope_bushfires": 0.0, "examples": "(not shown)"})
    return pd.DataFrame(rows)


def date_check(records: pd.DataFrame, cfg: Config) -> dict:
    """C2: are start and end dates present and plausible?"""
    col = cfg.labels.columns
    start = pd.to_datetime(records[col.start_date].str[:10], errors="coerce")
    end = pd.to_datetime(records[col.under_control_date].astype("string").str[:10], errors="coerce")
    first_month = cfg.labels.season_first_month
    season_of_start = start.dt.year + (start.dt.month >= first_month)
    has_start, both = start.notna(), start.notna() & end.notna()
    in_season = season_of_start[has_start] == records.loc[has_start, col.season]
    return {
        "n": len(records),
        "start_date_pct": round(100 * float(has_start.mean()), 2),
        "end_date_pct": round(100 * float(end.notna().mean()), 2),
        "start_within_season_pct": round(100 * float(in_season.mean()), 2),
        "n_start_outside_season": int((~in_season).sum()),
        "n_with_both_dates": int(both.sum()),
        "n_end_before_start": int((end[both] < start[both]).sum()),
    }


def source_area_check(records: gpd.GeoDataFrame, cfg: Config) -> tuple[dict, pd.DataFrame]:
    """Published area_ha against the EPSG:3577 area of the same record. Returns stats and outliers."""
    col = cfg.labels.columns
    table = pd.DataFrame(
        {
            "record_id": records[col.record_id],
            "event_id": records["event_id"],
            "source_ha": pd.to_numeric(records[col.area_ha], errors="coerce"),
            "epsg3577_ha": records.geometry.area / M2_PER_HA,
        }
    )
    table["diff_pct"] = 100 * (table["source_ha"] - table["epsg3577_ha"]) / table["epsg3577_ha"]
    outlier = table["diff_pct"].abs() > cfg.labels.area_outlier_pct
    outliers = table[outlier].assign(diff_ha=lambda t: (t["source_ha"] - t["epsg3577_ha"]).abs())
    stats = {
        "n_records": len(table),
        "source_total_ha": round(table["source_ha"].sum(), 1),
        "epsg3577_total_ha": round(table["epsg3577_ha"].sum(), 1),
        "median_diff_pct": round(table["diff_pct"].median(), 3),
        "within_1_pct_share": round(100 * (table["diff_pct"].abs() <= 1).mean(), 2),
        "outlier_threshold_pct": cfg.labels.area_outlier_pct,
        "n_outliers": int(outlier.sum()),
        "largest_outlier_ha": round(float(outliers["epsg3577_ha"].max()), 6) if len(outliers) else 0.0,
    }
    return stats, outliers.sort_values("diff_ha", ascending=False, ignore_index=True)


def source_agency(records: pd.DataFrame, cfg: Config) -> pd.DataFrame:
    """Records and hectares by which agency database ID is filled in. A proxy, not an official field."""
    col = cfg.labels.columns
    has = {c: pd.to_numeric(records[c], errors="coerce").fillna(0) != 0 for c in (col.deeca_id, col.cfa_id)}
    label = np.select(
        [has[col.deeca_id] & has[col.cfa_id], has[col.deeca_id], has[col.cfa_id]],
        ["both IDs", "DEECA ID only", "CFA ID only"],
        default="no agency ID",
    )
    table = pd.DataFrame({"agency_id": label, "event": records["event_id"], "ha": records.geometry.area / M2_PER_HA})
    table = table.groupby("agency_id").agg(records=("ha", "size"), events=("event", "nunique"), area_ha=("ha", "sum"))
    return table.round(1).reset_index()


def planned_burn_share(records: gpd.GeoDataFrame, bushfire_events: pd.DataFrame, burn_events: pd.DataFrame) -> pd.DataFrame:
    """Planned burns as a share of all burn and bushfire events, and of their hectares, per season."""
    parts = {"bushfire": bushfire_events, "planned_burn": burn_events}
    table = pd.concat(
        {name: ev.groupby("season").agg(events=("fire_id", "size"), area_ha=("area_ha", "sum")) for name, ev in parts.items()},
        axis=1,
    ).fillna(0)
    out = pd.DataFrame(index=table.index)
    for name in parts:
        out[f"{name}_events"] = table[(name, "events")].astype(int)
        out[f"{name}_ha"] = table[(name, "area_ha")].round(1)
    out["planned_burn_event_pct"] = (100 * out["planned_burn_events"] / (out["bushfire_events"] + out["planned_burn_events"])).round(1)
    out["planned_burn_area_pct"] = (100 * out["planned_burn_ha"] / (out["bushfire_ha"] + out["planned_burn_ha"])).round(1)
    return out.reset_index()


def planned_burn_overlap(candidates: gpd.GeoDataFrame, burn_events: gpd.GeoDataFrame, cfg: Config) -> pd.DataFrame:
    """Planned burns per candidate that start within the imagery window of the fire's start date.

    Two areas are tested: the bounding box, where Phase 4 takes its negatives, and the fire polygon.
    """
    window = pd.Timedelta(days=cfg.imagery_window_days)
    burn_start = pd.to_datetime(burn_events["start_date"])
    rows = []
    for fire in candidates.itertuples():
        start = pd.Timestamp(fire.start_date)
        near = burn_events[burn_start.between(start - window, start + window)]
        box = shapely.box(*fire.geometry.bounds)
        in_box = near[near.intersects(box)]
        in_box_ha = in_box.intersection(box).area.sum() / M2_PER_HA
        rows.append(
            {
                "fire_id": fire.fire_id,
                "burns_in_bbox": len(in_box),
                "burn_ha_in_bbox": round(in_box_ha, 1),
                "burn_pct_of_bbox": round(100 * in_box_ha / (box.area / M2_PER_HA), 2),
                "burns_touching_polygon": int(in_box.intersects(fire.geometry).sum()),
            }
        )
    return pd.DataFrame(rows)


def negative_area_risks(candidates: gpd.GeoDataFrame, events: gpd.GeoDataFrame, aoi: shapely.Polygon, cfg: Config) -> pd.DataFrame:
    """Per candidate: does its bounding box (Phase 4 negatives) reach the Test AOI or another bushfire?"""
    window = pd.Timedelta(days=cfg.imagery_window_days)
    event_start = pd.to_datetime(events["start_date"])
    rows = []
    for fire in candidates.itertuples():
        start, box = pd.Timestamp(fire.start_date), shapely.box(*fire.geometry.bounds)
        near = events[event_start.between(start - window, start + window) & (events["fire_id"] != fire.fire_id)]
        near = near[near.intersects(box)]
        ha = near.intersection(box).area.sum() / M2_PER_HA
        rows.append(
            {
                "fire_id": fire.fire_id,
                "bbox_overlap_with_aoi_pct": round(100 * box.intersection(aoi).area / box.area, 2),
                "distance_to_aoi_km": round(fire.geometry.distance(aoi) / 1000, 1),
                "other_bushfires_in_bbox": len(near),
                "other_bushfire_ha_in_bbox": round(ha, 1),
                "other_bushfire_pct_of_bbox": round(100 * ha / (box.area / M2_PER_HA), 2),
            }
        )
    return pd.DataFrame(rows)


def share_in_victoria(events: gpd.GeoDataFrame, lga: gpd.GeoDataFrame) -> pd.Series:
    """Percentage of each event's area that lies inside any Victorian LGA polygon."""
    state = shapely.union_all(lga.geometry.to_numpy())
    return (100 * events.geometry.intersection(state).area / events.geometry.area).round(1)


def same_season_overlaps(candidates: gpd.GeoDataFrame, events: gpd.GeoDataFrame, min_ha: float = 1) -> pd.DataFrame:
    """Pairs of events of one season that overlap: a sign that one fire was split into two events."""
    pairs = gpd.sjoin(candidates[["fire_id", "season", "geometry"]], events[["fire_id", "season", "geometry"]], predicate="intersects")
    pairs = pairs[(pairs["season_left"] == pairs["season_right"]) & (pairs["fire_id_left"] != pairs["fire_id_right"])]
    other = events.geometry.loc[pairs["index_right"]].to_numpy()
    ha = shapely.area(shapely.intersection(pairs.geometry.to_numpy(), other)) / M2_PER_HA
    pairs = pairs.assign(overlap_ha=ha.round(1))
    return pairs.loc[ha > min_ha, ["fire_id_left", "fire_id_right", "overlap_ha"]].reset_index(drop=True)


# --- figures ----------------------------------------------------------------------------------


def _axes(title: str, subtitle: str, size: tuple[float, float] = (8, 4.6)):
    fig, ax = plt.subplots(figsize=size, dpi=150, layout="constrained")
    fig.patch.set_facecolor("white")
    ax.set_title(f"{title}\n", loc="left", fontsize=12, fontweight="bold", color=INK)
    ax.text(0, 1.02, subtitle, transform=ax.transAxes, fontsize=8.5, color=MUTED)
    ax.spines[["top", "right", "left"]].set_visible(False)
    ax.spines["bottom"].set_color("#bbbbbb")
    ax.tick_params(colors=MUTED, labelsize=8.5, length=0)
    ax.set_axisbelow(True)
    return fig, ax


def _save(fig, path: Path):
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, metadata={"Software": None})
    return fig


def _thousands(axis) -> None:
    axis.set_major_formatter(FuncFormatter(lambda v, _: f"{v:,.0f}" if v >= 1 else f"{v:g}"))


def plot_size_distribution(events: pd.DataFrame, cfg: Config, path: Path):
    big = events["area_ha"] >= cfg.min_fire_area_ha
    fig, ax = _axes(
        "Most bushfires are far smaller than the 500 ha cut-off",
        f"Bushfire events, {cfg.fire_seasons.first} to {cfg.fire_seasons.last}, test and leakage fires removed. Area in {cfg.area_crs}.",
    )
    limit = np.log10(cfg.min_fire_area_ha)
    # Bin edges are aligned with the cut-off so that no bar straddles it.
    lo = limit - np.ceil((limit - np.log10(max(events["area_ha"].min(), 1e-3))) / 0.25) * 0.25
    bins = 10 ** np.arange(lo, np.log10(events["area_ha"].max()) + 0.25, 0.25)
    for mask, color, label in ((~big, "#b9b9b5", f"below {cfg.min_fire_area_ha} ha"), (big, BLUE, f"{cfg.min_fire_area_ha} ha or more")):
        ax.hist(events.loc[mask, "area_ha"], bins=bins, color=color, edgecolor="white", linewidth=1.5, label=f"{label} ({mask.sum():,} fires)")
    ax.set_xscale("log")
    _thousands(ax.xaxis)
    ax.grid(axis="y", color=GRID, linewidth=0.8)
    ax.set_xlabel("Fire area, ha (log scale)", color=MUTED, fontsize=9)
    ax.set_ylabel("Number of fires", color=MUTED, fontsize=9)
    ax.legend(frameon=False, fontsize=8.5, labelcolor=INK)
    return _save(fig, path)


def plot_counts(share: pd.DataFrame, path: Path):
    fig, ax = _axes(
        "Planned burns outnumber bushfires in most seasons",
        "Fire events per season and type, test and leakage fires removed (so counts are not state totals).",
    )
    x, width = np.arange(len(share)), 0.38
    for shift, column, color, label in ((-0.5, "bushfire_events", BLUE, "Bushfire"), (0.5, "planned_burn_events", ORANGE, "Planned burn (Burn)")):
        bars = ax.bar(x + shift * (width + 0.03), share[column], width, color=color, label=label)
        ax.bar_label(bars, fmt="{:,.0f}", fontsize=8, color=INK, padding=2)
    ax.set_xticks(x, share["season"])
    ax.set_yticks([])
    ax.legend(frameon=False, fontsize=8.5, labelcolor=INK, ncols=2, loc="upper right")
    ax.margins(y=0.15)
    return _save(fig, path)


def plot_planned_burn_share(share: pd.DataFrame, path: Path):
    fig, ax = _axes(
        "Planned burns as a share of each season",
        "Planned burns / (planned burns + bushfires), by events and by hectares (EPSG:3577). Test and leakage fires removed.",
    )
    x = np.arange(len(share))
    columns = ["planned_burn_event_pct", "planned_burn_area_pct"]
    for column, color, label in zip(columns, (BLUE, ORANGE), ("Share of events", "Share of hectares"), strict=True):
        other = share[columns[1 - columns.index(column)]]
        ax.plot(x, share[column], color=color, linewidth=2, marker="o", markersize=7, markeredgecolor="white", label=label)
        for i, value in enumerate(share[column]):
            # The higher series is labelled above its marker, the lower one below.
            above = value > other[i]
            ax.annotate(f"{value:.0f}%", (i, value), xytext=(0, 8 if above else -8), textcoords="offset points", ha="center", va="bottom" if above else "top", fontsize=8, color=INK)
    ax.set_xticks(x, share["season"])
    ax.set_ylim(-6, 108)
    ax.yaxis.set_major_formatter(PercentFormatter())
    ax.grid(axis="y", color=GRID, linewidth=0.8)
    ax.legend(frameon=False, fontsize=8.5, labelcolor=INK, loc="lower right")
    return _save(fig, path)


def plot_area_agreement(records: gpd.GeoDataFrame, outliers: pd.DataFrame, cfg: Config, path: Path):
    source = pd.to_numeric(records[cfg.labels.columns.area_ha], errors="coerce")
    ours = records.geometry.area / M2_PER_HA
    odd = records[cfg.labels.columns.record_id].isin(outliers["record_id"])
    fig, ax = _axes(
        f"Published area matches {cfg.area_crs}",
        f"In-scope bushfire records. Differences above {cfg.labels.area_outlier_pct}% are slivers, a rounding effect.",
        (6.4, 6),
    )
    shown = (source > 0) & (ours > 0)
    for mask, color, label, size in ((~odd, BLUE, "within", 6), (odd, ORANGE, "above", 16)):
        ax.scatter(ours[mask & shown], source[mask & shown], s=size, color=color, linewidths=0, alpha=0.7, rasterized=True, label=f"{label} {cfg.labels.area_outlier_pct}% ({mask.sum():,})")
    ends = [ours[shown].min(), ours[shown].max()]
    ax.plot(ends, ends, color=MUTED, linewidth=1, zorder=0)
    ax.set_xscale("log")
    ax.set_yscale("log")
    _thousands(ax.xaxis)
    _thousands(ax.yaxis)
    ax.grid(color=GRID, linewidth=0.8)
    ax.set_xlabel(f"Record area in {cfg.area_crs}, ha (log scale)", color=MUTED, fontsize=9)
    ax.set_ylabel("Published area_ha (log scale)", color=MUTED, fontsize=9)
    ax.legend(frameon=False, fontsize=8.5, labelcolor=INK)
    return _save(fig, path)


def plot_candidate_map(candidates: gpd.GeoDataFrame, lga: gpd.GeoDataFrame, aoi: shapely.Polygon, cfg: Config, path: Path):
    fig, ax = _axes(
        f"{len(candidates)} candidate fires for training and validation",
        f"Bushfires of {cfg.min_fire_area_ha} ha or more, {cfg.fire_seasons.first} to {cfg.fire_seasons.last}. Dots mark each fire's centroid. Map in {cfg.area_crs}.",
        (9, 6.6),
    )
    lga.assign(geometry=lga.geometry.simplify(500)).plot(ax=ax, color=LAND, edgecolor="#cfcfcb", linewidth=0.5)
    candidates.plot(ax=ax, color=BLUE, linewidth=0)
    centroids = candidates.geometry.centroid
    ax.scatter(centroids.x, centroids.y, s=26, facecolor="none", edgecolor=BLUE, linewidth=1.2)
    gpd.GeoSeries([aoi], crs=candidates.crs).boundary.plot(ax=ax, color=ORANGE, linewidth=2)
    handles = [Patch(color=BLUE), Line2D([], [], color=ORANGE, linewidth=2)]
    ax.legend(handles, ["Candidate fire", "Test AOI (locked, outline only)"], frameon=False, fontsize=9, labelcolor=INK, loc="lower left")
    ax.set_xticks([])
    ax.set_yticks([])
    ax.set(xlabel="", ylabel="")
    ax.spines["bottom"].set_visible(False)
    ax.set_aspect("equal")
    return _save(fig, path)


def burn_events_in_scope(records: gpd.GeoDataFrame, cfg: Config) -> gpd.GeoDataFrame:
    """Planned burns of the in-scope seasons, one row per event. For risk checks only, never labels."""
    return dissolve_events(in_scope(records, cfg.labels.planned_burn_type, cfg), cfg)


def season_type_counts(records: pd.DataFrame, cfg: Config) -> pd.DataFrame:
    """Records and events per fire type over the whole history (after exclusion)."""
    col = cfg.labels.columns
    table = records.groupby(col.fire_type).agg(records=("event_id", "size"), events=("event_id", "nunique"), first=(col.season, "min"), last=(col.season, "max"))
    return table.assign(first=table["first"].map(season_label), last=table["last"].map(season_label)).reset_index()
