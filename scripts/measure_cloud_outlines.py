"""Phase 3: share of an image hidden by cloud and shadow that can be seen but that the DEA mask missed.

Reads the hand-tuned thresholds from cloud_outlines in configs/config.yaml and rewrites two tables in
reports/phase_03/. Run "run_phase_03.py --step select" first. Images that step did not keep, such as
rejected dates, are downloaded here.

  visible_cloud_outlines.csv               one row per measurement
  outline_sensitivity_<fire_id>.csv        one image at other thresholds

  python scripts/measure_cloud_outlines.py
"""

from __future__ import annotations

from itertools import product

import pandas as pd

from victoria_burnt import imagery
from victoria_burnt.areas import load_candidates, load_test_aoi
from victoria_burnt.config import load_config


def main() -> None:
    cfg = load_config()
    spec, out = cfg.cloud_outlines, cfg.paths.reports / "phase_03"
    fires, aoi = {f.fire_id: f for f in load_candidates(cfg).itertuples(index=False)}, load_test_aoi(cfg)
    imagery.configure_access(cfg)

    def measure(image: dict, blue: int, nir: int) -> dict[str, float]:
        fire = fires[image["fire_id"]]
        reflectance, mask, _ = imagery.read_image(imagery.download_image(fire, image["role"], image["date"], aoi, cfg))
        inside = imagery.polygon_mask(fire.geometry, imagery.fire_geobox(fire.geometry, cfg))
        return imagery.outline_stats(reflectance, mask, inside, blue, nir, cfg)

    rows = []
    for image in spec.images:
        stats = measure(image, image["blue_above"], image["nir_below"])
        shares = {f"not_clear_pct_{where}_{name}": stats[f"{key}_pct_{where}"]
                  for where in ("polygon", "bbox") for name, key in (("mask", "mask"), ("outline", "combined"))}  # fmt: skip
        rows.append({**{k: v for k, v in image.items() if k != "used_for"}, **shares, "used_for": image["used_for"]})
    pd.DataFrame(rows).to_csv(out / "visible_cloud_outlines.csv", index=False, float_format="%.1f")

    image = spec.sensitivity
    grid = [
        {"fire_id": image["fire_id"], "role": image["role"], "date": image["date"], "blue_above": blue, "nir_below": nir, **measure(image, blue, nir)}
        for blue, nir in product(image["blue_above"], image["nir_below"])
    ]
    pd.DataFrame(grid).to_csv(out / f"outline_sensitivity_{image['fire_id']}.csv", index=False, float_format="%.2f")
    print(f"{len(rows)} measurements and {len(grid)} sensitivity rows written to {out.relative_to(cfg.repo_root)}")


if __name__ == "__main__":
    main()
