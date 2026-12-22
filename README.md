# Victoria Burnt Area Mapping

Burnt area mapping in Victoria from Sentinel-2 imagery, tested once on East Gippsland during Black Summer 2019–20. See [PRD.md](PRD.md) for scope and method. The full README comes in Phase 9.

## Setup

Tested on macOS arm64 (Apple Silicon) with conda. All packages come from conda-forge with exact pinned versions.

**1. Create the environment from the lock file** (recommended: rebuilds exactly the same packages):

```bash
conda create -y -n victoria-burnt --file conda-osx-arm64.lock
conda run -n victoria-burnt python -m pip install --no-deps --no-build-isolation -e .
```

On another platform, or if the lock file does not apply, use the pinned spec instead. **`environment.yml` is untested as a full build on any platform:** so far it has only been solved as a dry run on macOS arm64.

```bash
conda env create -f environment.yml
```

**2. Activate it and check the setup:**

```bash
conda activate victoria-burnt
python -m pytest
python scripts/smoke_test.py
```

**Configuration.** Every project parameter (seed, fire size filter, imagery window, grid resolution, area CRS, test set definition, paths) lives in [configs/config.yaml](configs/config.yaml). Code reads it with `victoria_burnt.config.load_config()`.

**Data is not committed.** `data/raw`, `data/interim` and `data/processed` are git-ignored, as are rasters (`*.tif`, `*.nc`, `*.zarr`). Later phases download and build the data with scripts in this repo.

**Locked test set.** East Gippsland 2019–20 stays locked until Phase 8. Any code that touches it calls `victoria_burnt.config.assert_test_unlocked(phase)` first.
