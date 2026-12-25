# How to reproduce this project

All commands run from the repo root, in the activated environment. The parameters are in [configs/config.yaml](../configs/config.yaml).

**You can check the test scores without any data:** set up the environment and run `python scripts/recheck_scores.py`.

## What was tested, and what was not

In Phase 9 the repo was cloned to a new folder on the Mac this project was made on (macOS, Apple Silicon). **No other computer was tested.**

- **Both environments build,** from the lock file and from `environment.yml`.
- **The tests pass** in both. Seven are skipped when the data are not there.
- **The test scores** are the same when recomputed from the committed counts (4,882 values, 0 differences).
- **Phases 5 and 6** were run again from the saved data. Every table and the final model are identical to the committed ones.

Details: [reports/phase_09.md](../reports/phase_09.md).

**Not tested again in a fresh clone:**

- **The full image download from an empty folder.** The DEA STAC catalogue is announced as offline until 2027-01-05, so this was not tried in Phase 9. The scene lists now come from DEA's public file bucket instead (`imagery.scene_list: bucket`). In Phase 8, both ways gave the same scenes for 59 fires.
- **The label download** (Phase 2) and **the dataset build** (Phase 4). The clone used copies of the saved data.
- **The scoring run itself.** It happens once and refuses to run again. The scores are recomputed from the committed counts instead.

**Any other computer or platform is untested.** The lock file is for macOS on Apple Silicon only.

## 1. Environment

The lock file rebuilds exactly the same packages (macOS, Apple Silicon):

```bash
conda create -y -n victoria-burnt --file conda-osx-arm64.lock
conda run -n victoria-burnt python -m pip install --no-deps --no-build-isolation -e .
conda activate victoria-burnt
```

On another platform, use the pinned main packages. Their dependencies can then be newer:

```bash
conda env create -f environment.yml
```

Check the setup. Tests that need downloaded data are skipped when it is not there:

```bash
python -m pytest
python scripts/smoke_test.py
python scripts/recheck_scores.py
```

## 2. Labels (Phase 2)

Downloads about 2.5 GB from the Victorian Government and rebuilds the Phase 2 tables and figures:

```bash
python scripts/download_labels.py
python scripts/run_phase_02.py
```

`victoria_burnt.labels.load_labels()` removes the test fires and every fire that could leak into the test area.

## 3. Images (Phase 3)

Estimates the fire end dates from DEA Hotspots, then downloads one image before and one after each fire. No account is needed. An interrupted run continues where it stopped:

```bash
python scripts/run_phase_03.py --step select
python scripts/run_phase_03.py --step finalise
```

Every image was also checked by eye. The verdicts are in [visual_log.csv](../reports/phase_03/visual_log.csv), and both steps read them. `python scripts/measure_cloud_outlines.py` repeats the measurements of cloud that the mask missed.

## 4. Datasets (Phase 4)

Builds features and labels per fire (about 1.9 GB) and assigns the validation folds:

```bash
python scripts/run_phase_04.py --step build
python scripts/run_phase_04.py --step finalise
```

Each folder `data/processed/<fire_id>/` holds two rasters on the same 20 m grid:

- `features.tif`: 39 named bands. Reflectance, NBR, NDVI and NDMI before and after the fire, and the change in each.
- `labels.tif`: band 1 is the label (1 burnt, 0 unburnt, 255 ignored), band 2 is the reason a pixel is ignored.

Ignored pixels are cloud and shadow with a 100 m buffer, snow, water before the fire, a 40 m grey zone on each side of the outline, and land that another fire or planned burn burnt in the same period.

## 5. Baseline (Phase 5)

About a minute:

```bash
python scripts/run_phase_05.py --step baseline
python scripts/run_phase_05.py --step check
```

## 6. Model (Phase 6)

About an hour. An interrupted run continues where it stopped:

```bash
python scripts/run_phase_06.py --step run
python scripts/run_phase_06.py --step evidence
python scripts/run_phase_06.py --step check
```

## 7. Final test (Phase 8)

**Two locks protect the test set.** `test_lock` was opened for Phase 8. `evaluation.scores_locked` was opened for the single scoring run and is closed again. The rules, the code and the model are frozen in [frozen_rules_c13.json](../reports/phase_08/frozen_rules_c13.json), and the steps below stop if one of them has changed.

These steps build the test data and compute no score:

```bash
python scripts/run_phase_08.py --step rehearse
python scripts/run_phase_08.py --step dates
python scripts/run_phase_08.py --step select --inspect-first 2020-W202045016
python scripts/run_phase_08.py --step build
python scripts/run_phase_08.py --step audit
```

With `--supplementary`, `select`, `build` and `audit` do the same for the Snowy Complex with corrected dates. The image verdicts are in [visual_check.csv](../reports/phase_08/visual_check.csv) and [supplementary_visual_check.csv](../reports/phase_08/supplementary_visual_check.csv).

The fire severity map has no direct download. Order it on [DataVic](https://discover.data.vic.gov.au/dataset/089eb4d7-9a41-4c46-aba1-d0da98863c7c) and put the GeoTIFF in `data/raw/severity/`.

The scoring run was `python scripts/run_phase_08.py --step score --final-run`, at commit `8a408c2`. To compute the scores again from its counts:

```bash
python scripts/recheck_scores.py
```

## 8. Map (Phase 9)

Needs the test data of step 7. `check` predicts the six fires again and stops if one pixel count differs from the committed ones. `map` writes the overlays and the page:

```bash
python scripts/run_phase_09.py --step check
python scripts/run_phase_09.py --step map
```

The display settings are in [configs/map.yaml](../configs/map.yaml). To view the page, open [docs/map/index.html](map/index.html) in a browser.
