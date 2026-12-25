"""SHA-256 of the pixel values (not the file tags) of the ready official test datasets.

  python scripts/hash_test_data.py reports/phase_08/<name>.json

Labels and features of a ready fire must stay identical when another fire is added. Only its layer "own" may change.
"""

from __future__ import annotations

import hashlib
import json
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import rasterio
from rasterio.windows import Window

from victoria_burnt.config import load_config

root = load_config().paths.interim / "phase_08"


def digest(path, band=None):
    h = hashlib.sha256()
    with rasterio.Env(GDAL_NUM_THREADS="2"), rasterio.open(path) as s:
        step = s.block_shapes[0][0] * 2
        for r in range(0, s.height, step):
            h.update(s.read(band, window=Window(0, r, s.width, min(step, s.height - r))).tobytes())
    return h.hexdigest()


def one(d):
    layers = root / d.name / "layers.tif"
    with rasterio.open(layers) as s:
        names = s.descriptions
    return d.name, {"labels": digest(d/"labels.tif"), "features": digest(d/"features.tif"), **{f"layer_{n}": digest(layers, i) for i, n in enumerate(names, 1)}}


if __name__ == "__main__":
    t = time.time()
    with ProcessPoolExecutor(4) as pool:
        out = dict(pool.map(one, sorted((root / "test_datasets").iterdir())))
    Path(sys.argv[1]).write_text(json.dumps(out, indent=2) + "\n")
    for k, v in out.items():
        print(k, {n: x[:10] for n, x in v.items()})
    print(f"{time.time() - t:.0f} s")
