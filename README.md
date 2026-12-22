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

**Get the images.** This estimates fire end dates from DEA Hotspots, then downloads one pre-fire and one post-fire Sentinel-2 image per fire. No account is needed, and an interrupted run continues where it stopped:

```bash
python scripts/run_phase_03.py --step select
python scripts/run_phase_03.py --step finalise
```

Every image was also checked by eye. The verdicts are in [reports/phase_03/visual_log.csv](reports/phase_03/visual_log.csv), and both steps read them, so rejected dates are skipped. Where missed cloud was measured, `python scripts/measure_cloud_outlines.py` reproduces the numbers.

**Data is not committed.** `data/raw`, `data/interim` and `data/processed` are git-ignored, as are rasters (`*.tif`, `*.nc`, `*.zarr`). Later phases download and build the data with scripts in this repo.

**Locked test set.** East Gippsland 2019–20 stays locked until Phase 8. Any code that touches it calls `victoria_burnt.config.assert_test_unlocked(phase)` first.

No image or hotspot request may touch the test area: `victoria_burnt.areas.assert_outside_test_aoi()` raises before anything is requested.

Labels are always loaded with `victoria_burnt.labels.load_labels()`, which removes the test fires and every fire that could leak into the test area.

## Data sources and attribution

All sources are licensed under [Creative Commons Attribution 4.0 International (CC BY 4.0)](https://creativecommons.org/licenses/by/4.0/). The labels were changed for this project: reprojected to EPSG:3577, filtered, and merged into one polygon per fire.

- [Fire History Records of Fires across Victoria](https://discover.data.vic.gov.au/dataset/fire-history-records-of-fires-across-victoria) © State of Victoria (Department of Energy, Environment and Climate Action), CC BY 4.0.
- [Vicmap Admin – Local Government Area (LGA) Polygon Aligned to Property](https://discover.data.vic.gov.au/dataset/vicmap-admin-local-government-area-lga-polygon-aligned-to-property) © State of Victoria (Department of Transport and Planning), CC BY 4.0.
- [DEA Hotspots](https://knowledge.dea.ga.gov.au/data/product/dea-hotspots/) © Commonwealth of Australia (Geoscience Australia), CC BY 4.0. Changed: MODIS and VIIRS detections near each fire were filtered and summarised into an estimated end date.
- [Geoscience Australia Sentinel-2 Analysis Ready Data Collection 3](https://knowledge.dea.ga.gov.au/data/product/dea-surface-reflectance-sentinel-2a-msi/) © Commonwealth of Australia (Geoscience Australia), CC BY 4.0. Changed: tiles were mosaicked per date, clipped to each fire and resampled to 20 m in EPSG:3577. Contains modified Copernicus Sentinel data 2016–2024. This also applies to the image figures in `reports/figures/phase_03/`.
