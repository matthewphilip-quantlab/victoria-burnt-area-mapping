"""Import every pinned library, print its version and the loaded config.

Exits 0 only if every import works and the config loads.
Run: python scripts/smoke_test.py
"""

from __future__ import annotations

import importlib
import platform
import sys
from dataclasses import asdict
from importlib.metadata import PackageNotFoundError, version

# (import name, distribution name) for every library pinned in environment.yml.
LIBRARIES = [
    ("numpy", "numpy"),
    ("pandas", "pandas"),
    ("geopandas", "geopandas"),
    ("shapely", "shapely"),
    ("pyproj", "pyproj"),
    ("rasterio", "rasterio"),
    ("xarray", "xarray"),
    ("rioxarray", "rioxarray"),
    ("pystac_client", "pystac-client"),
    ("odc.stac", "odc-stac"),
    ("sklearn", "scikit-learn"),
    ("lightgbm", "lightgbm"),
    ("matplotlib", "matplotlib"),
    ("folium", "folium"),
    ("yaml", "pyyaml"),
    ("jupyterlab", "jupyterlab"),
    ("ipykernel", "ipykernel"),
    ("pytest", "pytest"),
    ("victoria_burnt", "victoria-burnt"),
]


def main() -> int:
    print(f"python          {platform.python_version()} ({sys.executable})")
    print(f"platform        {platform.system()} {platform.machine()}")
    failures = []
    for module_name, dist_name in LIBRARIES:
        try:
            importlib.import_module(module_name)
            print(f"{dist_name:<15} {version(dist_name)}")
        except (ImportError, PackageNotFoundError) as exc:
            failures.append(dist_name)
            print(f"{dist_name:<15} FAILED: {exc!r}")

    if not failures:
        # Native libraries behind the geospatial stack, useful when numbers differ across machines.
        import pyproj
        import rasterio

        print(f"{'GDAL':<15} {rasterio.__gdal_version__}")
        print(f"{'PROJ':<15} {pyproj.proj_version_str}")

        from victoria_burnt.config import load_config

        cfg = load_config()
        print(f"\nLoaded config (paths relative to repo root, {cfg.config_path.relative_to(cfg.repo_root)}):")
        for key, value in asdict(cfg).items():
            if key in ("repo_root", "config_path"):
                continue
            if key == "paths":
                value = {name: str(p.relative_to(cfg.repo_root)) for name, p in value.items()}
            print(f"  {key}: {value}")

    if failures:
        print(f"\nSmoke test FAILED: {', '.join(failures)}")
        return 1
    print("\nSmoke test passed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
