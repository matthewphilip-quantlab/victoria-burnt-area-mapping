"""Source check before Phase 8: can PLM25 and the DEA BurnCube product be read? Training fires only.

  python scripts/check_phase_08_sources.py    # writes reports/metrics/phase_08_sources.json

The Test AOI is never requested. BurnCube is read for the window of one training fire. The numbers for the other
BurnCube layers are information only: the rule was fixed in configs/config.yaml before any pixel was read.
"""

from __future__ import annotations

import json
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

import numpy as np
import pandas as pd

from victoria_burnt import benchmark, imagery
from victoria_burnt.areas import load_test_aoi
from victoria_burnt.benchmark import BURNT, NO_DATA
from victoria_burnt.config import Config, load_config
from victoria_burnt.dataset import load_training_fires, read_labels
from victoria_burnt.labels import M2_PER_HA
from victoria_burnt.rasterise import BURNT as LABEL_BURNT
from victoria_burnt.rasterise import UNBURNT as LABEL_UNBURNT

# Layers that hold a yes/no or month value per pixel and could therefore serve as burnt / unburnt.
CANDIDATES = ["severe", "moderate", "cleaned", "wofssevere", "wofsmoderate", "wofscleaned"]


def check_plm25(fires, aoi, cfg: Config) -> dict:
    fire = fires.loc[cfg.source_check.plm25_fire]
    land, request = benchmark.read_public_land(fire.geometry, aoi, cfg)
    inside = land.assign(part=land.geometry.intersection(fire.geometry).area / M2_PER_HA)
    inside = inside[inside["part"] > 0]
    categories = inside.groupby("mmtgen")["part"].sum().sort_values(ascending=False)
    union_ha = land.union_all().intersection(fire.geometry).area / M2_PER_HA
    return {
        "fire_id": cfg.source_check.plm25_fire,
        "layer": cfg.sources.plm25.layer,
        **request,
        "version_dates": sorted({value[:10] for value in land["vers_date"] if value}),
        "label_area_ha": round(fire.geometry.area / M2_PER_HA, 1),
        "public_ha": round(union_ha, 1),
        "public_share_pct": round(benchmark.public_share_pct(fire.geometry, land, cfg), 1),
        "overlap_ha": round(inside["part"].sum() - union_ha, 1),
        "area_by_management_ha": {k or "(blank)": round(v, 1) for k, v in categories.items()},
    }


def check_burncube(fires, aoi, cfg: Config) -> dict:
    spec, fire_id = cfg.burncube, cfg.source_check.burncube_fire
    polygon = fires.loc[fire_id].geometry
    grid = imagery.fire_geobox(polygon, cfg)
    label, _ = read_labels(fire_id, cfg)
    with ThreadPoolExecutor(cfg.imagery.read_workers) as pool:
        read = list(pool.map(lambda name: benchmark.read_burncube(tuple(grid.boundingbox), name, aoi, cfg), spec.layers))
    layers, box = {name: values for name, (values, _) in zip(spec.layers, read, strict=True)}, read[0][1]
    count, hectares = layers[spec.count_layer], spec.resolution_m**2 / M2_PER_HA
    observed = count >= spec.min_observations
    values = {}
    for name, data in layers.items():
        finite = data[np.isfinite(data)]
        low, high = finite.min(), finite.max()
        if name.endswith("startdate"):
            low, high = (str(np.datetime64(int(v), "ns"))[:10] for v in (finite[finite > 0].min(), high))
        values[name] = {
            "dtype": str(data.dtype), "min": low if isinstance(low, str) else float(low), "max": high if isinstance(high, str) else float(high),
            "nan_pct": round(100 * float(1 - finite.size / data.size), 2), "above_zero_pct": round(100 * float((data > 0).mean()), 2),
        }  # fmt: skip
    rules = {}
    for name in CANDIDATES:
        classes = benchmark.burncube_classes(layers[name], count, cfg)
        fine = benchmark.to_grid(classes, box, grid)
        rules[name] = {
            "burnt_ha_in_window": round(float((classes == BURNT).sum() * hectares), 1),
            "burnt_pct_of_label_burnt_pixels": round(100 * float((fine[(label == LABEL_BURNT) & (fine != NO_DATA)] == BURNT).mean()), 1),
            "burnt_pct_of_label_unburnt_pixels": round(100 * float((fine[(label == LABEL_UNBURNT) & (fine != NO_DATA)] == BURNT).mean()), 1),
        }
    chosen = benchmark.burncube_classes(layers[spec.burnt_layer], count, cfg) == BURNT
    started = pd.to_datetime(layers["wofsstartdate"][chosen & np.isfinite(layers["wofsstartdate"])].astype("int64"))
    months = started.strftime("%Y-%m").value_counts().sort_index()
    before_fire = float((started < pd.Timestamp(fires.loc[fire_id].start_date)).mean())
    return {
        "fire_id": fire_id,
        "fire_start": str(fires.loc[fire_id].start_date),
        "product": spec.product,
        "period": spec.period,
        "tiles": benchmark.burncube_tiles(tuple(box.boundingbox), cfg),
        "window_pixels_30m": list(box.shape),
        "window_km_from_test_aoi": round(imagery.shapely.box(*box.boundingbox).distance(aoi) / 1000, 2),
        "no_data_pixels": int((~observed).sum()),
        "observations_median": float(np.median(count)),
        "observations_min": int(count.min()),
        "severe_outside_moderate_pixels": int(((layers["severe"] > 0) & ~(layers["moderate"] > 0)).sum()),
        "removed_as_water_pixels": int(((layers["moderate"] > 0) & ~(layers["wofsmoderate"] > 0)).sum()),
        "values": values,
        "rule": {"layer": spec.burnt_layer, "second_layer": spec.second_layer, "burnt_above": spec.burnt_above, "min_observations": spec.min_observations},
        "candidate_layers": rules,
        "chosen_rule_started_before_fire_pct": round(100 * before_fire, 1),
        "chosen_rule_start_month_share_pct": {k: round(100 * v / months.sum(), 2) for k, v in months.items()},
    }


def main() -> None:
    cfg = load_config()
    aoi = load_test_aoi(cfg)
    fires = load_training_fires(cfg).set_index("fire_id")
    imagery.configure_access(cfg)
    result = {
        "checked_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "area_crs": cfg.area_crs,
        "plm25": check_plm25(fires, aoi, cfg),
        "burncube": check_burncube(fires, aoi, cfg),
    }
    path = cfg.paths.metrics / "phase_08_sources.json"
    path.write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
