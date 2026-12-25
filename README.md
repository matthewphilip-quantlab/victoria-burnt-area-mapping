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

**Build the datasets.** This turns the image pairs and labels into features and labels per fire (about 1.9 GB in `data/processed`), and assigns the validation folds. An interrupted run continues where it stopped, and a finished fire is rebuilt only when its inputs or parameters change:

```bash
python scripts/run_phase_04.py --step build
python scripts/run_phase_04.py --step finalise
```

Each fire has a folder `data/processed/<fire_id>/` with two rasters on the same 20 m grid:

- `features.tif`: 39 named bands. Reflectance before and after the fire, NBR, NDVI and NDMI before and after, and the change in each. Values are not clipped, filled or normalised.
- `labels.tif`: band 1 is the label (1 burnt, 0 unburnt, 255 ignore), band 2 is the reason a pixel is ignored.

Ignored pixels are never used for training or metrics: cloud and shadow with a 100 m buffer, snow, water before the fire, a 40 m grey zone on each side of the label edge, and land that another recorded fire or planned burn burnt in the same period. The label outline of every fire was checked by eye against its image. The verdicts are in [reports/phase_04/alignment_check.csv](reports/phase_04/alignment_check.csv).

**Run the dNBR baseline.** This tunes and validates the threshold on the five folds in about a minute, then checks the scores that look too good:

```bash
python scripts/run_phase_05.py --step baseline
python scripts/run_phase_05.py --step check
```

The baseline reaches a mean per-fire validation IoU of 0.823 over 45 fires. The final rule, dNBR above 0.07, is frozen for Phase 8. See [reports/phase_05.md](reports/phase_05.md).

**Run the per-pixel model.** This selects, trains and validates random forest and LightGBM models on the same folds in about an hour. An interrupted run continues where it stopped:

```bash
python scripts/run_phase_06.py --step run
python scripts/run_phase_06.py --step evidence
python scripts/run_phase_06.py --step check
```

The model reaches a mean per-fire validation IoU of 0.933, against 0.823 for the baseline, and is better on 40 of 45 fires. The final model is [models/phase_06_model.txt](models/phase_06_model.txt), frozen for Phase 8. See [reports/phase_06.md](reports/phase_06.md).

**Data is not committed.** `data/raw`, `data/interim` and `data/processed` are git-ignored, as are rasters (`*.tif`, `*.nc`, `*.zarr`). Later phases download and build the data with scripts in this repo.

**Prepare the final evaluation (Phase 8 Part A).** The rules of PRD C12 and C13 and the scoring code were rehearsed outside the test area and frozen in [reports/phase_08/frozen_rules_c13.json](reports/phase_08/frozen_rules_c13.json). These steps build the East Gippsland test data and compute no score. An interrupted download continues where it stopped:

```bash
python scripts/run_phase_08.py --step rehearse
python scripts/run_phase_08.py --step dates
python scripts/run_phase_08.py --step select --inspect-first 2020-W202045016
python scripts/run_phase_08.py --step build
python scripts/run_phase_08.py --step audit
```

With `--supplementary`, `select`, `build` and `audit` do the same for a fire with a wrong recorded start date (PRD C13). Its files are kept apart from the official ones.

Every image is checked by eye between `select` and `build`; the verdicts are in [reports/phase_08/visual_check.csv](reports/phase_08/visual_check.csv). `python scripts/check_test_data.py --region test --samples 20000` rebuilds labels and features at random pixels by another route and compares them. See [reports/phase_08.md](reports/phase_08.md).

**Locked test set.** Two locks in `configs/config.yaml` protect East Gippsland 2019–20. `test_lock` was opened for Phase 8 Part A, and any code that touches the test data calls `victoria_burnt.config.assert_test_unlocked(phase)` first. `evaluation.scores_locked` stays true until Part B, so no method can be scored yet.

Outside Phase 8, no image or hotspot request may touch the test area: `victoria_burnt.areas.assert_outside_test_aoi()` raises before anything is requested.

Labels are always loaded with `victoria_burnt.labels.load_labels()`, which removes the test fires and every fire that could leak into the test area.

## Known limitations

- **The fires that were lost are not a random sample.** 14 of 59 candidate fires, 38.5% of the candidate area, have no usable image pair, mostly because of cloud. In 2018–19 the loss is 78.6% of the area. See [reports/phase_03.md](reports/phase_03.md).
- **One fire dominates.** `2020-W202034041` holds 45% of the remaining area.
- **Labels are not perfect.** In some grass fires the scar runs past the mapped outline, and some missed cloud and shadow remains in the valid pixels. See [reports/phase_04.md](reports/phase_04.md).
- **Some labels are not independent of the imagery.** Five fire outlines were traced from a 10 m satellite raster, and four of them give the four highest baseline scores. Without these five the mean IoU is 0.802 for the baseline and 0.925 for the model. See [reports/phase_05.md](reports/phase_05.md) and [reports/phase_06.md](reports/phase_06.md).

## Data sources and attribution

All sources are licensed under [Creative Commons Attribution 4.0 International (CC BY 4.0)](https://creativecommons.org/licenses/by/4.0/). The labels were changed for this project: reprojected to EPSG:3577, filtered, merged into one polygon per fire, and rasterised to a 20 m grid.

- [Fire History Records of Fires across Victoria](https://discover.data.vic.gov.au/dataset/fire-history-records-of-fires-across-victoria) © State of Victoria (Department of Energy, Environment and Climate Action), CC BY 4.0.
- [Vicmap Admin – Local Government Area (LGA) Polygon Aligned to Property](https://discover.data.vic.gov.au/dataset/vicmap-admin-local-government-area-lga-polygon-aligned-to-property) © State of Victoria (Department of Transport and Planning), CC BY 4.0.
- [DEA Hotspots](https://knowledge.dea.ga.gov.au/data/product/dea-hotspots/) © Commonwealth of Australia (Geoscience Australia), CC BY 4.0. Changed: MODIS and VIIRS detections near each fire were filtered and summarised into an estimated end date.
- [Geoscience Australia Sentinel-2 Analysis Ready Data Collection 3](https://knowledge.dea.ga.gov.au/data/product/dea-surface-reflectance-sentinel-2a-msi/) © Commonwealth of Australia (Geoscience Australia), CC BY 4.0. Changed: tiles were mosaicked per date, clipped to each fire and resampled to 20 m in EPSG:3577, and spectral indices and differences were computed. Contains modified Copernicus Sentinel data 2016–2024. This also applies to the image figures in `reports/figures/phase_03/`, `reports/figures/phase_04/`, `reports/figures/phase_05/`, `reports/figures/phase_06/` and `reports/figures/phase_08/`.
- [Public Land Management (PLM25)](https://discover.data.vic.gov.au/dataset/public-land-management-plm25) © State of Victoria (Department of Energy, Environment and Climate Action), CC BY 4.0. Changed: reprojected to EPSG:3577 and rasterised to 20 m as public or private land around the fires of Phase 8.
- [DEA BurnCube, Sentinel-2, 2020 financial year](https://ecat.ga.gov.au/geonetwork/srv/api/records/0303294e-02d1-43bf-a43c-36519c2e4b49) © Commonwealth of Australia (Geoscience Australia), CC BY 4.0. An interim product, not quality assured. Changed: windows around the fires of Phase 8 were classified as burnt, unburnt or no data and resampled to 20 m.
