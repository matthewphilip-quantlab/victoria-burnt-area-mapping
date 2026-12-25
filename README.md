# Victoria Burnt Area Mapping

A machine learning model that maps burnt land in Victoria, Australia, from Sentinel-2 satellite images and measures it in hectares. It was trained on 45 Victorian bushfires and tested **once** on fires it had never seen: East Gippsland during Black Summer 2019–20.

This is a data science portfolio project. The question was: does a trained model map burnt land better than a simple threshold on dNBR, the standard burn index?

**[Open the interactive map](https://matthewphilip-quantlab.github.io/victoria-burnt-area-mapping/)**

## The result

**Yes on the official test, but not on the largest fire.**

- **Official score:** a mean per-fire IoU of **0.894** for the model against **0.828** for the baseline. This covers **five fires** and only **41.7% of the evaluated hectares**.
- **On the Snowy Complex, the largest fire, the baseline wins: 0.865 against 0.819.** No image pair for this fire passed the rules, so it is not in the official score. It was scored separately with corrected dates.

IoU is the overlap between the mapped and the official burnt area. 1 is perfect, 0 is no overlap.

| Method | Mean per-fire IoU | Pooled IoU | Area error |
| --- | ---: | ---: | ---: |
| **OFFICIAL: five fires, 41.7% of the evaluated hectares** | | | |
| **Model** | **0.894** | 0.872 | -3.4% |
| dNBR baseline (above 0.07) | 0.828 | 0.785 | +14.7% |
| dNBR above 0.10 (untuned reference) | 0.835 | 0.820 | +5.5% |
| *Secondary:* model with a 5x5 filter | 0.913 | 0.891 | -4.2% |
| *Interim product, not ground truth:* BurnCube moderate | 0.650 | 0.681 | +37.9% |
| *Interim product, not ground truth:* BurnCube severe | 0.814 | 0.796 | +6.3% |
| **SUPPLEMENTARY: the Snowy Complex alone, corrected dates** | | | |
| Model | 0.819 | 0.819 | -15.05% |
| **dNBR baseline (above 0.07)** | **0.865** | 0.865 | -3.3% |
| dNBR above 0.10 (untuned reference) | 0.842 | 0.842 | -7.9% |
| *Secondary:* model with a 5x5 filter | 0.834 | 0.834 | -13.8% |
| *Interim product, not ground truth:* BurnCube moderate | 0.854 | 0.854 | +12.4% |
| *Interim product, not ground truth:* BurnCube severe | 0.876 | 0.876 | -1.9% |

- **Mean per-fire IoU** gives every fire the same weight. **Pooled IoU** counts every pixel once, so large fires dominate.
- **Area error** compares mapped with official hectares. The target was ±15%. The model misses it on the Snowy Complex (-15.05%).
- **BurnCube** is an interim Geoscience Australia product. It covers a whole financial year, so extra burnt land in it is not proof of an error.
- The model beats the baseline on all five official fires. Five fires are too few to claim statistical significance.

Full results: [reports/phase_08.md](reports/phase_08.md). One-page version: [docs/summary.md](docs/summary.md).

## The map

![The interactive map: errors of the model on the Tambo Complex](reports/figures/phase_09/map.jpg)

*Blue: burnt and found. Green: burnt but missed. Orange: marked as burnt by mistake. Dark grey: not scored.*

The [interactive map](https://matthewphilip-quantlab.github.io/victoria-burnt-area-mapping/) shows all six fires: images before and after, the official outline, the model's map, and the errors of the model and of the baseline. You can also download the repo and open `docs/map/index.html` in a browser; it needs only an internet connection.

## How it works

1. **Labels.** Official fire outlines from the Victorian Government. Planned burns are never used as examples of bushfire.
2. **Images.** One Sentinel-2 image before and one after each fire, each within 30 days. Every image was checked for cloud and smoke, by rule and by eye.
3. **Features.** 39 values per 20 m pixel: ten bands and three indices before the fire, after it, and the change.
4. **Baseline.** A pixel is burnt when dNBR is above 0.07. The threshold was tuned on the training fires.
5. **Model.** LightGBM, chosen from six random forest and LightGBM candidates. All validation is split **by fire**, never by pixel, and fires close to each other stay together.
6. **Test.** Rules, model and scoring code were frozen before the test was scored. Scoring ran once. Training fires that touch the test area were removed.

On the 45 training fires, scored only when held out, the model reached a mean IoU of 0.933 and the baseline 0.823. A U-Net was considered and dropped before testing.

**Who did what.** Claude Code wrote the code. Claude chat planned the phases and audited each one. Philip ran the work and made the decisions. The rules are in [PRD.md](PRD.md), the audits in [docs/audit](docs/audit), and there is one report per phase in [reports](reports).

## What went wrong, and what the result does not show

- **Only five test fires.** One or two difficult fires can move the mean a lot.
- **Two large fires are missing from the official score.** The Snowy Complex (665,370 ha) has a recorded start date that comes after most of the burning, and smoke and winter images left no usable pair. Hotham Heights (14,070 ha) had too much cloud and haze, and it has no score at all.
- **The model is weak on private land:** pooled IoU 0.387, against 0.926 on public land. The baseline is weaker still there (0.283).
- **It misses light burns under a living canopy.** On the Snowy Complex it finds 72% of the "low canopy scorch" land. The baseline finds 92%.
- **The labels are not perfect.** Outlines include farmland and unburnt patches, and one test label counts an older scar as burnt. A correct map can lose points for this.
- **The training fires are not a random sample.** 14 of 59 candidates (38.5% of the area) were lost, mostly to cloud.
- **One training fire holds 45% of the training area.** This is why the main score weighs every fire the same.
- **Five training labels were traced from satellite imagery,** so they are not independent of it. Without them the validation scores are 0.925 for the model and 0.802 for the baseline.
- **The process had a flaw.** While the test data were prepared, the test lock was opened before the code was committed, and rules were corrected after fire outlines, satellite hotspot dates and cloud cover had been read. The rule for the Snowy Complex was written after its date problem was known. No test prediction existed at any of these moments. The [Phase 8 report](reports/phase_08.md) gives the full order of events.

**Not fit for insurance, emergency response or legal use.** This is a portfolio project, not an operational product.

## Run it

**Only one computer was tested:** the Mac this project was made on (macOS, Apple Silicon), with conda. Other computers and platforms are untested.

```bash
conda create -y -n victoria-burnt --file conda-osx-arm64.lock
conda run -n victoria-burnt python -m pip install --no-deps --no-build-isolation -e .
conda activate victoria-burnt
python -m pytest
python scripts/recheck_scores.py
```

The last command computes the test scores again from the committed pixel counts. It needs no data download.

[docs/reproduce.md](docs/reproduce.md) has the commands for every phase, and says what was tested in a clean clone and what was not. **The downloads (labels and images) and the dataset build of Phase 4 were not tested again in a fresh clone.** The clone used copies of the saved data.

| Folder | What it holds |
| --- | --- |
| [configs](configs) | Every parameter of the project |
| [src/victoria_burnt](src/victoria_burnt) | The code |
| [scripts](scripts) | One script per phase, and the checks |
| [reports](reports) | Reports, metrics, tables and figures |
| [docs](docs) | Summary, map, audits and how to reproduce |
| `data` | Not in the repo; the scripts download and build it |

## Author

Philip Matthew · [LinkedIn](https://www.linkedin.com/in/philipmatthew-data)

## Data and licenses

**The code is under the [MIT license](LICENSE).** The data, and every figure, table and map layer made from them, are not. They stay under [Creative Commons Attribution 4.0 (CC BY 4.0)](https://creativecommons.org/licenses/by/4.0/) with the attributions below.

- [Fire History Records of Fires across Victoria](https://discover.data.vic.gov.au/dataset/fire-history-records-of-fires-across-victoria) © State of Victoria (Department of Energy, Environment and Climate Action), CC BY 4.0. Changed: reprojected to EPSG:3577, filtered, merged into one polygon per fire, rasterised to 20 m, and simplified for the map.
- [Vicmap Admin – Local Government Area (LGA) Polygon Aligned to Property](https://discover.data.vic.gov.au/dataset/vicmap-admin-local-government-area-lga-polygon-aligned-to-property) © State of Victoria (Department of Transport and Planning), CC BY 4.0. Changed: reprojected and merged.
- [Geoscience Australia Sentinel-2 Analysis Ready Data Collection 3](https://knowledge.dea.ga.gov.au/data/product/dea-surface-reflectance-sentinel-2a-msi/) © Commonwealth of Australia (Geoscience Australia), CC BY 4.0. Contains modified Copernicus Sentinel data 2016–2024. Changed: mosaicked per date, clipped to each fire, resampled to 20 m in EPSG:3577, and turned into indices and differences. Reduced further for the map.
- [DEA Hotspots](https://knowledge.dea.ga.gov.au/data/product/dea-hotspots/) © Commonwealth of Australia (Geoscience Australia), CC BY 4.0. Changed: detections near each fire were filtered and summarised into estimated dates.
- [Public Land Management (PLM25)](https://discover.data.vic.gov.au/dataset/public-land-management-plm25) © State of Victoria (Department of Energy, Environment and Climate Action), CC BY 4.0. Changed: rasterised to 20 m as public or private land.
- [DEA BurnCube, Sentinel-2, 2020 financial year](https://ecat.ga.gov.au/geonetwork/srv/api/records/0303294e-02d1-43bf-a43c-36519c2e4b49) © Commonwealth of Australia (Geoscience Australia), CC BY 4.0. An interim product, not quality assured. Changed: classified as burnt, unburnt or no data and resampled to 20 m.
- [Fire severity map of the major fires in Gippsland and north east Victoria in 2019/20](https://discover.data.vic.gov.au/dataset/089eb4d7-9a41-4c46-aba1-d0da98863c7c) © State of Victoria (Department of Energy, Environment and Climate Action), DataVic, CC BY 4.0. Ordered through DataShare. About 85% accurate and not checked on the ground. Changed: resampled to 20 m. Used only to see which burns are missed, never as a label.
- [National Base Map](https://services.ga.gov.au/gis/rest/services/NationalBaseMap/MapServer) © Commonwealth of Australia (Geoscience Australia), CC BY 4.0, with © OpenStreetMap contributors. The background of the interactive map, loaded from Geoscience Australia and visible in its screenshot.
