"""Classes and coverage of the DataVic severity map on the grids of the ready test fires (PRD C12). Nothing else.

  python scripts/check_severity_map.py

Reads each severity grid and the fire polygon, never a label class, a prediction or a spectral value.
Writes reports/phase_08/severity_check.csv, in percent of the polygon's pixels.
"""

from __future__ import annotations

import pickle

import numpy as np
import pandas as pd

from victoria_burnt import imagery, supplement, testset
from victoria_burnt.config import assert_test_unlocked, load_config

PHASE = 8


def main() -> None:
    cfg = load_config()
    assert_test_unlocked(PHASE, cfg)
    names = {code: name for name, code in cfg.evaluation.severity["classes"].items()}
    region = pickle.loads((cfg.paths.interim / "phase_08" / "region_test.pkl").read_bytes())["region"]
    shapes, reports, rows = region.events.set_index("fire_id")["geometry"], cfg.paths.reports / "phase_08", []
    for prefix, version in (("", cfg), ("supplementary_", supplement.supplementary_config(cfg))):
        for fire_id in pd.read_csv(reports / f"{prefix}image_pairs.csv")["fire_id"]:
            grid = testset.read_severity(fire_id, version)
            if grid is None:
                print(f"{fire_id}: no severity grid")
                continue
            polygon = shapes[supplement.official_id(fire_id) if supplement.is_supplementary(fire_id) else fire_id]
            inside = imagery.polygon_mask(polygon, imagery.fire_geobox(polygon, cfg))
            found = {int(c) for c in np.unique(grid)} - {testset.OUTSIDE_SEVERITY_MAP}
            share = np.bincount(grid[inside], minlength=256) * 100 / inside.sum()
            rows.append({"fire_id": fire_id, "unknown_classes_on_grid": len(found - set(names)), "outside_the_map_pct": round(share[testset.OUTSIDE_SEVERITY_MAP], 2),
                         **{f"{name.replace(' ', '_')}_pct": round(share[code], 2) for code, name in names.items()}})  # fmt: skip
    table = pd.DataFrame(rows)
    table.to_csv(reports / "severity_check.csv", index=False)
    print(table.to_string(index=False))


if __name__ == "__main__":
    main()
