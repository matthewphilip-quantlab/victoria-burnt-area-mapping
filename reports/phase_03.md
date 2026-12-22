# Phase 3/9 — Imagery access and areas

**DS purpose:** Acquire one valid pre-fire and one valid post-fire Sentinel-2 image per candidate fire, so later features compare the same ground before and after a finished fire.

> **Status: in progress, stopped before the visual check.** All selected images are downloaded and verified by code. No image has been judged by eye yet, so nothing below is a final pair or a final drop.

**Result so far:** 53 of 59 candidates have a qualifying pre and post image (PRD C2 and C6). 6 do not.

## What was done

- **PRD C6** was added as approved and committed alone (`PRD: C6 qualifying image rule`).
- **Access check** passed for DEA Hotspots and DEA STAC. No registration is needed for either (details below).
- **Pilot** on three fires, including the largest, then the full run.
- **Fire end dates** (C2) estimated for all 59 fires.
- **Image selection** (C2, C6) on 829 dates. Clear percentages come from the pixels, not from tile metadata.
- **Download** of 106 images (53 pairs): 10 NBART bands and the cloud mask, EPSG:3577, 20 m.
- **Verification** of every selected image (`--step verify`): both files open and read in full, bands complete, CRS, 20 m grid identical for pre and post, date inside the window, C6 met on the saved pixels. No failure.
- **Tests** written, synthetic data only, network blocked.

## What is left

1. Visual check of the 53 figures in `reports/figures/phase_03/`, one verdict per image in `reports/phase_03/visual_log.csv`.
2. After any rejection: rerun `select`, then inspect the new date. Repeat until every selected image has a verdict.
3. `--step finalise`: writes `image_pairs.csv`, `dropped_fires.csv`, `visual_check.csv`, the final sensitivity and the C3 season coverage. **It has not been run yet.** It replaces `phase_03.json`.
4. C3: read the season coverage and write the proposed Decision log text.
5. Final tests. The 3 skipped tests check the final tables and run once these exist.
6. Rewrite this report as the final one, and commit it with the figures.

## How to resume

Start a new session, read `PRD.md`, `CLAUDE.md` and this file. Data in `data/` is reused, so nothing is downloaded twice.

```bash
conda activate victoria-burnt
python scripts/run_phase_03.py --step select      # redraws the figures and lists the images still "TO INSPECT"
```

Open every figure, then create `reports/phase_03/visual_log.csv` with exactly these columns and one row per image. `verdict` is `pass`, `reject` or `review`; `reason` may not be blank; quote it if it contains a comma.

```csv
fire_id,role,date,verdict,reason
2019-W201915122,pre,2019-03-27,pass,clear and no scar
2019-W201915122,post,2019-04-16,pass,clear and scar matches the label
```

`reject` moves to the next qualifying date. `review` keeps the pair and marks the fire for Philip. After each round of rejections run `select` again. When nothing is left to inspect:

```bash
python scripts/run_phase_03.py --step finalise
python -m pytest --junitxml=junit.xml
python scripts/run_phase_03.py --junit-xml junit.xml
rm junit.xml
```

## Notes for the visual check

Look for smoke, missed cloud, misalignment, and a fire that is still burning. Mark uncertain cases `review`; do not guess.

| Fire | Selected dates | What to judge |
| --- | --- | --- |
| `2020-W202037079` | pre 2019-12-29, post 2020-01-13 | 17.94% of the polygon is "snow" in January, which is probably misclassified cloud or smoke. C6 counts snow as clear, and C6 must not be changed. If the fire area is obscured, reject the date. **This is the only qualifying post-fire date, so a rejection drops the fire.** |
| `2022-W20221315` | pre 2022-01-03, post 2022-01-13 | The start date (2022-01-05) may be wrong: 3,667 detections in the 14 days before it, from 2021-12-31. The pre-fire image falls inside that period. |
| `2021-W202113009` | pre 2020-11-14, post 2020-12-04 | The start date (2020-11-19) may be wrong: 642 detections before it, from 2020-11-16, and none after. The pre-fire image is from before the first of them. |
| `2020-W201937225` | pre 2020-02-27, post 2020-03-03 | The start date (2020-03-01) may be wrong: no detections, and the fire number starts with W2019, which other fires of season 2018–19 have. |
| `2020-W202034041` | pre 2019-12-24, post 2020-02-07 | 3.44% "snow" in February, same suspicion. Later qualifying dates exist. |

**Rule for the three start-date fires (Philip):** do not change the start date. If the pre-fire image already shows this fire's burn scar or active burning, or the post-fire image shows no new scar matching the label, mark the fire `review` with the reason.

## Fires without a qualifying pair

Source: `reports/phase_03/without_pair_before_visual_check.csv`. These become final drops in `finalise`.

| Fire ID | Name | Area (ha, EPSG:3577) | Why |
| --- | --- | --- | --- |
| `2017-W201722036` | Yanac Red Bluff Track | 733.9 | Post: only 1 date in the window, 0% clear |
| `2018-W201812048` | Otway 48 – Cobden – Camperdown peat fire | 6,636.8 | Post: 12 dates, best 84.8% of the polygon (needs 90%) |
| `2019-W201944091` | Macalister 91 – Licola – Mt Margaret Tk | 76,661.2 | Post: 6 dates, best 10.1% of the polygon |
| `2019-W201944097` | Macalister 97 – Mt Darling – Cynthia Range Tk | 28,797.9 | Post: 6 dates, best 76.7% of the polygon |
| `2019-W201952027` | Metropolitan 27 – Little River – Edgars Rd | 1,268.1 | Pre: 6 dates, best 87.7% of the polygon |
| `2019-W201953049` | Yarra 49 – Gembrook – Helmet Tk | 14,531.2 | Post: 12 dates, best 44.3% of the polygon |

## Flagged fires (C2)

Source: `reports/phase_03/fire_end_dates.csv`. No start date was changed.

- **No detections, so the start date is the post-fire anchor (12):** `2017-NK-1f8d245a4759`, `2017-W201722017`, `2017-W201722024`, `2017-W201722025`, `2017-W201722036`, `2018-W201813013`, `2018-W201813035`, `2019-W201952027`, `2020-W201937225`, `2021-W202113009`, `2024-W202422032`, `2024-W202422048`.
- **Detections in the 14 days before the start date (2):** `2021-W202113009`, `2022-W20221315`.

## Access check

**DEA Hotspots.** Public WFS `https://hotspots.dea.ga.gov.au/geoserver/public/wfs`, layer `public:hotspots`, CC BY 4.0, times in UTC. The full field list is in `phase_03.json` → `hotspots.fields`.

- MODIS (Terra, Aqua) and VIIRS (Suomi NPP, NOAA-20, later NOAA-21) are used. Himawari and AVHRR are in the same layer and are dropped.
- Every month from 2016-07 to 2024-12 has detections from both sensors (`reports/phase_03/hotspot_archive_coverage.csv`).
- **One partial gap:** in July 2016 VIIRS reports on only 15 of 31 days, even over the wide check area. MODIS reports on all 31. No candidate starts before 2016-11-21, so no fire is affected.

**DEA STAC.** `https://explorer.dea.ga.gov.au/stac`, collections `ga_s2am_ard_3` (2A) and `ga_s2bm_ard_3` (2B), CC BY 4.0. Sentinel-2C (`ga_s2cm_ard_3`) starts in January 2025, after the last season in scope, so it is not used.

- **NBR band:** `nbart_swir_3` is Sentinel-2 B12, 2,202.4 nm on 2A and 2,185.7 nm on 2B ([DEA product page](https://knowledge.dea.ga.gov.au/data/product/dea-surface-reflectance-sentinel-2a-msi/)). `nbart_swir_2` is B11, about 1.6 µm, and must not be used for NBR.
- **Cloud mask:** `oa_fmask`, with 0 no data, 1 clear, 2 cloud, 3 shadow, 4 snow, 5 water. It is the only DEA mask with cloud shadow. Classes 0, 2 and 3 count as not clear, and so does any pixel without reflectance.

**Resampling:** 10 m bands are averaged to 20 m, 20 m bands are bilinear, masks are nearest neighbour.

## Artefacts produced

- `scripts/run_phase_03.py` — steps `pilot`, `select`, `verify`, `finalise`
- `src/victoria_burnt/areas.py` — candidate loader and the Test AOI guard
- `src/victoria_burnt/hotspots.py`, `src/victoria_burnt/imagery.py`, `tests/test_phase_03.py`
- `reports/phase_03/fire_end_dates.csv`, `scene_log.csv`, `hotspot_archive_coverage.csv`
- `reports/phase_03/selected_before_visual_check.csv`, `without_pair_before_visual_check.csv` — interim tables
- `reports/metrics/phase_03.json` — interim metrics
- Updated `configs/config.yaml`, `src/victoria_burnt/config.py`, `README.md`
- Not committed: `data/raw/hotspots/`, `data/interim/imagery/`, and for now `reports/figures/phase_03/` (53 figures, final after the visual check)

## Metrics

All sources are keys in `reports/metrics/phase_03.json`.

| Metric | Value | Source |
| --- | --- | --- |
| Candidates / with a pair / without | 59 / 53 / 6 | `before_visual_check` |
| Images verified | 106 | `before_visual_check.n_images_verified` |
| Lowest clear share, polygon / bounding box | 91.79% / 86.37% | `before_visual_check` |
| Dates considered | 829 | `scenes.n_dates_considered` |
| Fires that qualify at 80 / 90 / 95% clear in the polygon | 55 / 53 / 49 | `sensitivity_polygon_threshold` |
| Disk use, imagery / hotspots | 474 MB / 322 MB | `disk_bytes` |
| Pilot: largest fire, both images | 178 MB, 402 s | `pilot.fires` |
| Tests | 91 passed, 0 failed, 3 skipped | `pytest` |

The pilot's `seconds_hotspots` values are near zero because the detections were already cached.

## Deviations from PRD

None. Choices within the rules:

1. The rectangular hotspot request of the largest fire would have touched the Test AOI, although its polygon plus 1 km does not. The request is split into smaller boxes that stay outside. The guard was not relaxed.
2. Acquisition dates are Melbourne dates, like the detection dates.
3. Snow and water count as clear, because C6 lists only missing pixels, cloud and cloud shadow as not clear.

## Open issues

- The six fires without a pair include three of the five largest candidates.
- `2017-W201722036` has only one acquisition in its 30-day post-fire window. DEA has no Sentinel-2B data before 30 June 2017. Not investigated further.

## How to reproduce

```bash
conda activate victoria-burnt
python scripts/run_phase_03.py --step pilot
python scripts/run_phase_03.py --step select
python scripts/run_phase_03.py --step verify
python -m pytest --junitxml=junit.xml
python scripts/run_phase_03.py --junit-xml junit.xml
```
