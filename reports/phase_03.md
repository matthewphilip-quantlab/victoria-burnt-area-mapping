# Phase 3/9 — Imagery access and areas

**DS purpose:** Acquire one valid pre-fire and one valid post-fire Sentinel-2 image per candidate fire, so later features compare the same ground before and after a finished fire.

**Result:** 45 of 59 candidates have a final image pair (232,951.7 ha). 14 are dropped (145,634.1 ha, 38.5% of the candidate area). No fire is left as `review`. All areas are in EPSG:3577.

## What was done

- **Access check** passed for DEA Hotspots and DEA STAC. Neither needs registration (details below).
- **Fire end dates** (PRD C2) were estimated for all 59 fires.
- **Image selection** (C2, C6) ran on 829 dates. Clear percentages come from the pixels, not from tile metadata.
- **Visual check.** All 53 figures were opened. 21 images were rejected. 13 later or earlier dates were opened as replacements; 9 of them are in final pairs and 4 were rejected as well. The log has 119 verdicts: 96 pass, 21 reject, 2 review.
- **Final check** of the 45 pairs on the saved files: bands complete, EPSG:3577, 20 m, same grid for pre and post, dates inside the windows, C6 met by the mask.

## Review fires: outcome

A pre-fire image that already shows the scar of the fire fails the C6 visual check. It was rejected with that reason, and the next earlier qualifying date in the same 30-day window was opened, until an image had no scar or no date was left. Start dates, C2, C6 and the windows were not changed.

| Fire ID | Area (ha) | Pre-fire dates tried, latest first | Outcome |
| --- | --- | --- | --- |
| `2017-NK-1f8d245a4759` | 868.0 | 2017-01-11: scar. No other date qualifies (2017-01-14 is 76.7% clear, 2017-01-04 is 23.6% clear) | **Dropped** |
| `2020-W201937225` | 2,179.5 | 2020-02-27, 02-22, 02-12 and 02-07: scar on all four. No other date qualifies (02-17 is 87.3% clear, 02-02 is 16.9% clear) | **Dropped** |
| `2022-W20221315` | 7,354.1 | 2022-01-03: scar. 2021-12-29: clear, no scar | **Kept**, `pass`, with 2021-12-29 and 2022-01-13 |
| `2019-W201934107` | 2,672.6 | Not a start-date case. Pre-fire 2019-03-04 is clear; both qualifying post-fire dates (2019-03-24, 2019-03-29) are rejected for cloud and shadow | **Dropped** (Philip's decision) |

- **`2022-W20221315`:** the post-fire image shows a complete new scar that follows the label. The recorded start (2022-01-05) looks a few days late: detections begin on 2021-12-31. Small clouds and shadows cover 5.4% of the polygon by outline. That outline misses part of one shadow. Counting the whole area around that shadow gives 9.3%, still inside the 10% limit.
- **`2020-W201937225`:** on 2020-02-07 haze covers the true-colour image, but the same burnt patches show in the short-wave infrared.
- The post-fire images of `2017-NK-1f8d245a4759` and `2020-W201937225` keep the verdict `review` in the log, because they show no new scar. Both fires are dropped.

### `2019-W201934107`: measured obstruction on the last qualifying post-fire date (2019-03-29)

| Share not visible | Polygon | Bounding box |
| --- | --- | --- |
| Cloud, by brightness outline | 5.4% | 9.2% |
| Shadow, by brightness outline | 4.5% | 3.3% |
| **Cloud and shadow, by brightness outline** | **9.9%** | **12.5%** |
| Marked only by the DEA mask | 1.9% | 1.1% |
| **Outline and DEA mask combined** | **11.8%** | **13.6%** |
| DEA mask alone (used for C6) | 3.8% | 3.4% |

Source: `reports/phase_03/outline_sensitivity_2019-W201934107.csv`, row 900 / 1000. C6 allows 10% in the polygon and 20% in the box.

- **How it was measured:** a pixel is cloud if blue reflectance (x 10,000) is above 900, and shadow if near infrared (`nbart_nir_1`) is below 1000 and the mask does not call it water. Each outline had single pixels removed (one 3 x 3 cross opening). Shares are of all pixels in the polygon or box, missing ones included. Both thresholds were chosen by hand and checked against the picture.
- **Decision (Philip):** the fire is dropped. Visible cloud and shadow plus the DEA mask obscure 11.8% of the polygon, above the 10% allowed by C6. This matches how `2018-NK-99cc0c42af1d` was treated.
- **Close to the limit:** the outline alone gives 9.9%. Most of the mask-only part is a patch in the south-west where the ground looks clear.
- **Uncertainty:** with blue 800 to 1000 and near infrared 700 to 1100, the combined share runs from 9.2% to 14.4% in the polygon and from 9.0% to 19.4% in the box. The box value is too high, because the outline also catches bright paddocks in the west.

## Dropped fires

Source: `reports/phase_03/dropped_fires.csv`. Six failed on the mask alone and eight after a visual rejection: six for cloud or haze, two because every pre-fire image shows the scar.

| Fire ID | Name | Area (ha) | Reason |
| --- | --- | --- | --- |
| `2017-W201722036` | Yanac Red Bluff Track | 733.9 | Post: only 1 date, 0% clear |
| `2018-W201812048` | Otway 48 – Cobden – Camperdown peat fire | 6,636.8 | Post: 12 dates, best 84.8% of the polygon |
| `2019-W201944091` | Macalister 91 – Licola – Mt Margaret Tk | 76,661.2 | Post: 6 dates, best 10.1% of the polygon |
| `2019-W201944097` | Macalister 97 – Mt Darling – Cynthia Range Tk | 28,797.9 | Post: 6 dates, best 76.7% of the polygon |
| `2019-W201952027` | Metropolitan 27 – Little River – Edgars Rd | 1,268.1 | Pre: 6 dates, best 87.7% of the polygon |
| `2019-W201953049` | Yarra 49 – Gembrook – Helmet Tk | 14,531.2 | Post: 12 dates, best 44.3% of the polygon |
| `2017-W201722017` | Wyperfeld – Nhill Murrayville Track East | 781.7 | Rejected by eye: only qualifying pre-fire date (2016-11-15) is under thick cloud |
| `2017-W201722024` | Woomelang – Kellys Road | 1,935.2 | Rejected by eye: missed cloud and shadow on the only qualifying post-fire date (2017-01-14), about 19% of the polygon |
| `2018-NK-99cc0c42af1d` | Occupation Lane | 4,090.1 | Rejected by eye: scattered cloud across the scar on the only qualifying post-fire date (2018-04-09), 11 to 12% of the polygon plus thin cloud |
| `2018-W201813013` | Wimmera 13 – Mooralla – Carters Road | 967.9 | Rejected by eye: cloud and shadow on the only qualifying pre-fire date (2017-12-05), about 20% of the polygon |
| `2020-W202037079` | Goulburn 79 – Alpine National Park – Bluff Creek | 3,509.9 | Rejected by eye: the fire area is obscured on the only qualifying post-fire date (2020-01-13) |
| `2017-NK-1f8d245a4759` | Watchem – Lake Buloke Rd | 868.0 | Rejected by eye: the only qualifying pre-fire date (2017-01-11) already shows the scar of this fire |
| `2020-W201937225` | Goulburn 225 – Howqua – Steiners Road | 2,179.5 | Rejected by eye: all four qualifying pre-fire dates (2020-02-07, 02-12, 02-22, 02-27) already show the scar of this fire |
| `2019-W201934107` | Ovens 107 – Dandongadale – McCready Track | 2,672.6 | Rejected by eye: cloud and shadow on both qualifying post-fire dates (2019-03-24, 2019-03-29). On the last one, visible cloud and shadow plus the DEA mask obscure 11.8% of the polygon |

`2018-NK-99cc0c42af1d` and `2019-W201934107` are the closest of the six cloud or haze drops.

## Share of candidate area lost

Source: `reports/phase_03/area_lost.csv`.

| Season | Candidates | Dropped | Candidate area (ha) | Dropped area (ha) | Area lost |
| --- | --- | --- | --- | --- | --- |
| 2016–17 | 8 | 4 | 9,863.9 | 4,318.8 | 43.8% |
| 2017–18 | 11 | 3 | 33,392.0 | 11,694.8 | 35.0% |
| 2018–19 | 12 | 5 | 157,628.6 | 123,931.1 | 78.6% |
| 2019–20 | 13 | 2 | 129,260.7 | 5,689.4 | 4.4% |
| 2020–21 | 4 | 0 | 5,939.5 | 0.0 | 0.0% |
| 2021–22 | 3 | 0 | 8,619.7 | 0.0 | 0.0% |
| 2022–23 | 1 | 0 | 1,008.5 | 0.0 | 0.0% |
| 2023–24 | 7 | 0 | 32,873.0 | 0.0 | 0.0% |
| **All** | **59** | **14** | **378,585.8** | **145,634.1** | **38.5%** |

| Size (lower edge included) | Candidates | Dropped | Candidate area (ha) | Dropped area (ha) | Area lost |
| --- | --- | --- | --- | --- | --- |
| 500 to 1,000 ha | 23 | 4 | 15,695.7 | 3,351.5 | 21.4% |
| 1,000 to 5,000 ha | 23 | 6 | 53,491.7 | 15,655.4 | 29.3% |
| 5,000 to 20,000 ha | 9 | 2 | 77,266.9 | 21,168.1 | 27.4% |
| 20,000 ha or more | 4 | 2 | 232,131.6 | 105,459.1 | 45.4% |

The loss is not random. It is highest for fires of 20,000 ha or more, and two large 2018–19 forest fires in the Macalister area make up 72% of it. The final pairs hold only 2 fires of 20,000 ha or more.

## Clear-polygon threshold (information only)

C6 was not changed. The bounding box threshold stays at 80% in every row. Dates between 80% and 90% were never inspected, so the 80% row after rejections is an upper limit.

| Minimum clear in polygon | Fires by the mask | Fires after visual rejections |
| --- | --- | --- |
| 80% | 55 | 49 |
| 90% (C6) | 53 | 45 |
| 95% | 49 | 43 |

## C3: Sentinel-2 season range

**Finding:** DEA has Sentinel-2 imagery for every fire season from 2016–17 to 2023–24, so no season is dropped. 2016–17 has only Sentinel-2A and therefore fewer dates.

| Season | Dates, north-west (`2018-W201822037`) | Dates, north-east (`2018-W201834088`) | Satellites |
| --- | --- | --- | --- |
| 2016–17 | 56 | 23 | 2A only |
| 2017–18 | 124 | 55 | 2A and 2B |
| 2018–19 to 2023–24 | 142 to 146 | 70 to 74 | 2A and 2B |

The longest gap between dates is 20 days, in the north-east in 2016–17. Dates are counted before cloud is considered.

This is recorded in the `PRD.md` Decision log (C3), edited with Philip's approval as a one-time exception.

## How images were judged

- **`reject`**: the image itself fails. Visible cloud or shadow takes it below the C6 limits or hides a distinct part of the label, the fire area is veiled, the fire is still burning with smoke or a cluster of flames, or a pre-fire image already shows the scar of this fire.
- **`review`**: the image is usable but shows no new scar, or the case is too close to call.
- **Single hot pixels without smoke** passed. For `2018-W201834066` and `2020-W202034020` the next date was opened as well, and the scar had the same extent.
- **Borderline cloud** was measured with the brightness outline described for `2019-W201934107`. The outline is not a new mask. `scripts/measure_cloud_outlines.py` reproduces every measurement from the thresholds in `configs/config.yaml` → `cloud_outlines`.

**Images where a brightness threshold was tuned by hand**

These verdicts are partly subjective. The two thresholds were chosen per image until the outline looked right, so another person could get other percentages. The outline supported the judgement by eye and did not decide alone. All other cloud verdicts were given by eye without a measurement.

There are 12 images and 15 measurements. "Obscured" is the outline and the DEA mask combined. Source: `reports/phase_03/visible_cloud_outlines.csv`.

| Image | Blue above | NIR below | Obscured, polygon | Obscured, box | Verdict |
| --- | --- | --- | --- | --- | --- |
| `2017-W201722024` post 2017-01-14 | 1500 | 2000 | 19.3% | 17.6% | reject |
| `2018-NK-261d56637df7` post 2018-04-04 | 1200 | 1100 | 10.3% | 2.9% | pass; polygon value not used, the outline follows the dark scar |
| `2018-NK-99cc0c42af1d` post 2018-04-09 | 1200 | 1100 | 11.7% | 10.1% | reject |
| same image, second try | 1000 | 950 | 10.6% | 11.7% | reject |
| `2018-W201813013` pre 2017-12-05 | 1000 | 1700 | 20.3% | 22.6% | reject |
| `2018-W201822052` pre 2018-01-14 | 1100 | 1500 | 23.4% | 22.7% | reject |
| `2019-W201934107` post 2019-03-29 | 900 | 1000 | 11.8% | 13.6% | reject |
| `2019-W201953051` post 2019-03-19 | 800 | 900 | 3.5% | 3.8% | pass |
| `2020-W202034041` post 2020-02-22 | 900 | 700 | 5.0% | 7.8% | pass |
| `2021-W202113009` pre 2020-11-14 | 1000 | 1500 | 36.2% | 34.1% | reject |
| `2022-W20221315` post 2022-01-13 | 1300 | 1000 | 25.2% | 17.2% | not used: the outline covers burnt ground |
| same image, second try | 1300 | 600 | 5.4% | 8.4% | pass |
| `2022-W20222243` pre 2021-12-04 | 1400 | 1500 | 6.7% | 8.5% | pass |
| `2024-W202415104` post 2024-03-25 | 1100 | 1100 | 11.1% | 18.7% | not used: replaced by the second try |
| same image, second try | 1000 | 700 | 4.7% | 17.8% | reject: hides a distinct part of the scar |

An earlier version of this report left out two of these images and the first tries for two others. The threshold matters most for `2018-NK-99cc0c42af1d` and `2019-W201934107`, which are both close to the 10% limit and both dropped.

**Special cases**

- `2020-W202037079`: the 13 January 2020 image is rejected and the fire dropped. A white veil covers most of the polygon in true colour and hides the south-eastern parts. The scar still shows in the short-wave infrared, but the visible bands are not usable. C6 was not relaxed.
- `2021-W202113009`: suspect start date, but kept. The new pre-fire image (2020-11-09) shows no scar and no flames, and a complete new scar follows.
- `2020-W202034041`, the largest fire: the 7 February image had cloud and haze and was replaced by 22 February 2020.

**The 12 fires without detections** (start date used as the post-fire anchor)

| Outcome | Fires |
| --- | --- |
| Scar complete against the label, kept (5) | `2017-W201722025`, `2018-W201813035`, `2021-W202113009`, `2024-W202422032`, `2024-W202422048` |
| Dropped because every qualifying pre-fire image shows the scar (2) | `2017-NK-1f8d245a4759`, `2020-W201937225` |
| Dropped for their images, not for the scar (5) | `2017-W201722017`, `2017-W201722024`, `2017-W201722036`, `2018-W201813013`, `2019-W201952027` |

## Access check

**DEA Hotspots.** Public WFS `https://hotspots.dea.ga.gov.au/geoserver/public/wfs`, layer `public:hotspots`, CC BY 4.0, times in UTC. Fields are in `phase_03.json` → `hotspots.fields`.

- MODIS and VIIRS are used. Himawari and AVHRR are in the same layer and are dropped.
- Every month from 2016-07 to 2024-12 has detections from both sensors. In July 2016 VIIRS reports on only 15 of 31 days; no candidate starts before 2016-11-21, so no fire is affected.

**DEA STAC.** `https://explorer.dea.ga.gov.au/stac`, collections `ga_s2am_ard_3` (2A) and `ga_s2bm_ard_3` (2B), CC BY 4.0. Sentinel-2C starts in January 2025, after the last season in scope.

- **NBR band:** `nbart_swir_3` is Sentinel-2 B12 (about 2.2 µm). `nbart_swir_2` is B11 (about 1.6 µm) and must not be used for NBR ([DEA product page](https://knowledge.dea.ga.gov.au/data/product/dea-surface-reflectance-sentinel-2a-msi/)).
- **Cloud mask:** `oa_fmask`. No data, cloud and shadow count as not clear, and so does any pixel without reflectance.

**Resampling:** 10 m bands are averaged to 20 m, 20 m bands are bilinear, masks are nearest neighbour.

## Artefacts produced

- `reports/phase_03/image_pairs.csv` — the 45 final pairs, with `visual_verdict`
- `reports/phase_03/dropped_fires.csv` — the 14 dropped fires with reasons
- `reports/phase_03/visual_log.csv` — one verdict per inspected image; `visual_check.csv` — one row per fire
- `reports/phase_03/area_lost.csv`, `visible_cloud_outlines.csv`, `outline_sensitivity_2019-W201934107.csv`
- `reports/phase_03/scene_log.csv`, `fire_end_dates.csv`, `hotspot_archive_coverage.csv`
- `reports/phase_03/selected_before_visual_check.csv`, `without_pair_before_visual_check.csv` — state before the visual check
- `reports/figures/phase_03/` — 53 pair figures (8 belong to dropped fires); `rejected/` — the 21 rejected images
- `reports/metrics/phase_03.json`
- `scripts/run_phase_03.py`, `scripts/measure_cloud_outlines.py`, `src/victoria_burnt/areas.py`, `hotspots.py`, `imagery.py`, `tests/test_phase_03.py`
- Updated `configs/config.yaml`, `src/victoria_burnt/config.py`, `tests/test_config.py`, `README.md`
- Not committed: `data/raw/hotspots/`, `data/interim/imagery/`

## Metrics

All sources are keys in `reports/metrics/phase_03.json`.

| Metric | Value | Source |
| --- | --- | --- |
| Candidates / pairs / dropped | 59 / 45 / 14 | `result` |
| Area of pairs / dropped | 232,951.7 / 145,634.1 ha | `result.pairs_area_ha`, `result.dropped_area_ha` |
| Images inspected: pass / reject / review | 119: 96 / 21 / 2 | `visual_check` |
| Final pairs flagged `review` | 0 | `result.review_ids` |
| Median days before start / after end | 3 / 5 | `result` |
| Lowest clear share by the mask, polygon / box | 91.79% / 86.37% | `checks_on_saved_images` |
| Smallest distance from an image box to the Test AOI | 3.31 km | `checks_on_saved_images.min_distance_box_to_test_aoi_km` |
| Dates considered | 829 | `scenes.n_dates_considered` |
| Fires with no detections / early detections | 12 / 2 | `end_dates` |
| Threshold comparison | see above | `sensitivity_polygon_threshold` |
| Season coverage (C3) | see above | `stac.season_coverage` |
| Disk use, imagery / hotspots | 627 MB / 322 MB | `disk_bytes` |
| Tests | 99 passed, 0 failed, 0 skipped | `pytest` |

## Deviations from PRD

None. Choices within the rules:

1. The hotspot request of the largest fire is split into smaller boxes, because one rectangle would have touched the Test AOI. The guard was not relaxed.
2. Acquisition dates are Melbourne dates, like the detection dates.
3. Snow and water count as clear, because C6 lists only missing pixels, cloud and cloud shadow.

## Open issues

- **Cloud verdicts near the 10% limit are partly subjective**, see the table of hand-tuned thresholds.
- **The DEA mask misses cloud and shadow**, mostly thin cloud and cloud edges. 14 of the 21 rejections were for cloud or haze on dates the mask had passed. The others were a fire still burning (1) and pre-fire images that already show the scar (6). Accepted images can still hold small missed clouds, so Phase 4 should not treat this mask as complete.
- **Labels are rough for some grass fires.** The scar runs slightly past the label in `2021-W202122016` and `2018-W201813035`.
- **Weak scars:** in `2018-W201834088` and `2018-W201837050` the forest change is faint, so a dNBR threshold may miss it.
- `2017-W201722036` has only one acquisition in its post-fire window, in the Sentinel-2A-only season.

## How to reproduce

`visual_log.csv` is written by hand and is read by the `select` and `finalise` steps.

```bash
conda activate victoria-burnt
python scripts/run_phase_03.py --step pilot
python scripts/run_phase_03.py --step select
python scripts/measure_cloud_outlines.py
python scripts/run_phase_03.py --step finalise
python -m pytest --junitxml=junit.xml
python scripts/run_phase_03.py --junit-xml junit.xml
rm junit.xml
```
