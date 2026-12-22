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

**Get the labels.** This downloads about 2.5 GB from the Victorian Government open data service, then rebuilds every Phase 2 table and figure:

```bash
python scripts/download_labels.py
python scripts/run_phase_02.py
```

**Data is not committed.** `data/raw`, `data/interim` and `data/processed` are git-ignored, as are rasters (`*.tif`, `*.nc`, `*.zarr`). Later phases download and build the data with scripts in this repo.

**Locked test set.** East Gippsland 2019–20 stays locked until Phase 8. Any code that touches it calls `victoria_burnt.config.assert_test_unlocked(phase)` first.

Labels are always loaded with `victoria_burnt.labels.load_labels()`, which removes the test fires and every fire that could leak into the test area.

## Data sources and attribution

Both label sources are licensed under [Creative Commons Attribution 4.0 International (CC BY 4.0)](https://creativecommons.org/licenses/by/4.0/). They were changed for this project: reprojected to EPSG:3577, filtered, and merged into one polygon per fire.

- [Fire History Records of Fires across Victoria](https://discover.data.vic.gov.au/dataset/fire-history-records-of-fires-across-victoria) © State of Victoria (Department of Energy, Environment and Climate Action), CC BY 4.0.
- [Vicmap Admin – Local Government Area (LGA) Polygon Aligned to Property](https://discover.data.vic.gov.au/dataset/vicmap-admin-local-government-area-lga-polygon-aligned-to-property) © State of Victoria (Department of Transport and Planning), CC BY 4.0.
