# Phase 3/9 — Imagery access and areas

**DS purpose:** Acquire one valid pre-fire and one valid post-fire Sentinel-2 image per candidate fire, so later features compare the same ground before and after a finished fire.

**Result:** 48 of 59 candidates have a final image pair (238,671.8 ha). 11 are dropped (139,914.0 ha, 37.0% of the candidate area). 4 of the 48 are flagged `review` and wait for Philip's decision. All areas are in EPSG:3577.

## What was done

- **Access check** passed for DEA Hotspots and DEA STAC. Neither needs registration (details below).
- **Fire end dates** (PRD C2) were estimated for all 59 fires.
- **Image selection** (C2, C6) ran on 829 dates. Clear percentages come from the pixels, not from tile metadata.
- **Visual check.** All 53 figures were opened. 14 images were rejected, which gave 9 replacement images; these were inspected too. The log has 115 verdicts: 94 pass, 14 reject, 7 review.
- **Final check** of the 48 pairs on the saved files: bands complete, EPSG:3577, 20 m, same grid for pre and post, dates inside the windows, C6 met by the mask.

## Review fires: decision needed

These keep their pair until Philip decides.

| Fire ID | Area (ha) | Why | Figure |
| --- | --- | --- | --- |
| `2017-NK-1f8d245a4759` | 868.0 | Suspect start date (2017-02-02, no detections). Curved burn edges already fill the label on 2017-01-11, and no new scar appears afterwards | `reports/figures/phase_03/2017-NK-1f8d245a4759.jpg` |
| `2019-W201934107` | 2,672.6 | Second and last post-fire date. One cloud and its shadow hide part of the scar; at the C6 limit by eye | `reports/figures/phase_03/2019-W201934107.jpg` |
| `2020-W201937225` | 2,179.5 | Suspect start date (2020-03-01, no detections). A browned area in the shape of the label is visible before the start, and nothing changes afterwards | `reports/figures/phase_03/2020-W201937225.jpg` |
| `2022-W20221315` | 7,354.1 | Suspect start date (2022-01-05). The complete scar is already visible on 2022-01-03 | `reports/figures/phase_03/2022-W20221315.jpg` |

For the three start-date fires the pair shows no change where the label says "burnt". Used as they are, they would teach the model wrong labels.

## Dropped fires

Source: `reports/phase_03/dropped_fires.csv`. Six failed on the mask alone, five after a visual rejection.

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

`2018-NK-99cc0c42af1d` is the closest of the five visual drops.

## Share of candidate area lost

Source: `reports/phase_03/area_lost.csv`.

| Season | Candidates | Dropped | Candidate area (ha) | Dropped area (ha) | Area lost |
| --- | --- | --- | --- | --- | --- |
| 2016–17 | 8 | 3 | 9,863.9 | 3,450.8 | 35.0% |
| 2017–18 | 11 | 3 | 33,392.0 | 11,694.8 | 35.0% |
| 2018–19 | 12 | 4 | 157,628.6 | 121,258.5 | 76.9% |
| 2019–20 | 13 | 1 | 129,260.7 | 3,509.9 | 2.7% |
| 2020–21 | 4 | 0 | 5,939.5 | 0.0 | 0.0% |
| 2021–22 | 3 | 0 | 8,619.7 | 0.0 | 0.0% |
| 2022–23 | 1 | 0 | 1,008.5 | 0.0 | 0.0% |
| 2023–24 | 7 | 0 | 32,873.0 | 0.0 | 0.0% |
| **All** | **59** | **11** | **378,585.8** | **139,914.0** | **37.0%** |

| Size (lower edge included) | Candidates | Dropped | Candidate area (ha) | Dropped area (ha) | Area lost |
| --- | --- | --- | --- | --- | --- |
| 500 to 1,000 ha | 23 | 3 | 15,695.7 | 2,483.5 | 15.8% |
| 1,000 to 5,000 ha | 23 | 4 | 53,491.7 | 10,803.3 | 20.2% |
| 5,000 to 20,000 ha | 9 | 2 | 77,266.9 | 21,168.1 | 27.4% |
| 20,000 ha or more | 4 | 2 | 232,131.6 | 105,459.1 | 45.4% |

The loss is not random. It grows with fire size, and two large 2018–19 forest fires in the Macalister area make up three quarters of it. The final pairs hold only 2 fires of 20,000 ha or more.

## Clear-polygon threshold (information only)

C6 was not changed. The bounding box threshold stays at 80% in every row. Dates between 80% and 90% were never inspected, so the 80% row after rejections is an upper limit.

| Minimum clear in polygon | Fires by the mask | Fires after visual rejections |
| --- | --- | --- |
| 80% | 55 | 51 |
| 90% (C6) | 53 | 48 |
| 95% | 49 | 46 |

## C3: Sentinel-2 season range

**Finding:** DEA has Sentinel-2 imagery for every fire season from 2016–17 to 2023–24, so no season is dropped. 2016–17 has only Sentinel-2A and therefore fewer dates.

| Season | Dates, north-west (`2018-W201822037`) | Dates, north-east (`2018-W201834088`) | Satellites |
| --- | --- | --- | --- |
| 2016–17 | 56 | 23 | 2A only |
| 2017–18 | 124 | 55 | 2A and 2B |
| 2018–19 to 2023–24 | 142 to 146 | 70 to 74 | 2A and 2B |

The longest gap between dates is 20 days, in the north-east in 2016–17. Dates are counted before cloud is considered.

**Proposed Decision log text (for Philip, `PRD.md` was not edited):**

> C3 Sentinel-2 season range | Confirmed against DEA STAC in Phase 3: all fire seasons 2016–17 to 2023–24 have imagery and none is dropped. 2016–17 has Sentinel-2A only, so fewer acquisition dates | Phase 3

## How images were judged

- **`reject`**: the image itself fails. Visible cloud or shadow takes it below the C6 limits or hides a distinct part of the label, the fire area is veiled, or the fire is still burning with smoke or a cluster of flames.
- **`review`**: the image is usable but the start date or the label looks wrong, or the case is too close to call.
- **Single hot pixels without smoke** passed. For `2018-W201834066` and `2020-W202034020` the next date was opened as well, and the scar had the same extent.
- **Borderline cloud** was measured with a brightness outline (blue above, near infrared below a value chosen per image) that was checked by eye against the picture. The values are in `reports/phase_03/visible_cloud_outlines.csv`. They support the judgement and are not a new mask; the outline script is not in the repo.

**Special cases**

- `2020-W202037079`: the 13 January 2020 image is rejected and the fire dropped. A white veil covers most of the polygon in true colour and hides the south-eastern parts. The scar still shows in the short-wave infrared, but the visible bands are not usable. C6 was not relaxed.
- `2021-W202113009`: suspect start date, but not marked `review`. The new pre-fire image (2020-11-09) shows no scar and no flames, and a complete new scar follows.
- `2022-W20221315` and `2020-W201937225`: marked `review`, see above.
- `2020-W202034041`, the largest fire: the 7 February image had cloud and haze and was replaced by 22 February 2020.

**The 12 fires without detections** (start date used as the post-fire anchor)

| Outcome | Fires |
| --- | --- |
| Scar complete against the label, kept (5) | `2017-W201722025`, `2018-W201813035`, `2021-W202113009`, `2024-W202422032`, `2024-W202422048` |
| Marked `review` (2) | `2017-NK-1f8d245a4759`, `2020-W201937225` |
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

- `reports/phase_03/image_pairs.csv` — the 48 final pairs, with `visual_verdict`
- `reports/phase_03/dropped_fires.csv` — the 11 dropped fires with reasons
- `reports/phase_03/visual_log.csv` — one verdict per inspected image; `visual_check.csv` — one row per fire
- `reports/phase_03/area_lost.csv`, `visible_cloud_outlines.csv`
- `reports/phase_03/scene_log.csv`, `fire_end_dates.csv`, `hotspot_archive_coverage.csv`
- `reports/phase_03/selected_before_visual_check.csv`, `without_pair_before_visual_check.csv` — state before the visual check
- `reports/figures/phase_03/` — 53 pair figures (5 belong to dropped fires); `rejected/` — the 14 rejected images
- `reports/metrics/phase_03.json`
- `scripts/run_phase_03.py`, `src/victoria_burnt/areas.py`, `hotspots.py`, `imagery.py`, `tests/test_phase_03.py`
- Updated `configs/config.yaml`, `src/victoria_burnt/config.py`, `tests/test_config.py`, `README.md`
- Not committed: `data/raw/hotspots/`, `data/interim/imagery/`

## Metrics

All sources are keys in `reports/metrics/phase_03.json`.

| Metric | Value | Source |
| --- | --- | --- |
| Candidates / pairs / dropped | 59 / 48 / 11 | `result` |
| Area of pairs / dropped | 238,671.8 / 139,914.0 ha | `result.pairs_area_ha`, `result.dropped_area_ha` |
| Images inspected: pass / reject / review | 115: 94 / 14 / 7 | `visual_check` |
| Fires flagged `review` | 4 | `result.review_ids` |
| Median days before start / after end | 3 / 5 | `result` |
| Lowest clear share by the mask, polygon / box | 91.79% / 86.37% | `checks_on_saved_images` |
| Smallest distance from an image box to the Test AOI | 3.31 km | `checks_on_saved_images.min_distance_box_to_test_aoi_km` |
| Dates considered | 829 | `scenes.n_dates_considered` |
| Fires with no detections / early detections | 12 / 2 | `end_dates` |
| Threshold comparison | see above | `sensitivity_polygon_threshold` |
| Season coverage (C3) | see above | `stac.season_coverage` |
| Disk use, imagery / hotspots | 616 MB / 322 MB | `disk_bytes` |
| Tests | 97 passed, 0 failed, 0 skipped | `pytest` |

## Deviations from PRD

None. Choices within the rules:

1. The hotspot request of the largest fire is split into smaller boxes, because one rectangle would have touched the Test AOI. The guard was not relaxed.
2. Acquisition dates are Melbourne dates, like the detection dates.
3. Snow and water count as clear, because C6 lists only missing pixels, cloud and cloud shadow.

## Open issues

- **Four `review` fires** need a decision before Phase 4.
- **The DEA mask misses cloud and shadow**, mostly thin cloud and cloud edges. 13 of the 14 rejections were for cloud or haze on dates the mask had passed; the other was a fire still burning. Accepted images can still hold small missed clouds, so Phase 4 should not treat this mask as complete.
- **Labels are rough for some grass fires.** The scar runs slightly past the label in `2021-W202122016` and `2018-W201813035`.
- **Weak scars:** in `2018-W201834088` and `2018-W201837050` the forest change is faint, so a dNBR threshold may miss it.
- `2017-W201722036` has only one acquisition in its post-fire window, in the Sentinel-2A-only season.

## How to reproduce

`visual_log.csv` is written by hand and is read by both steps.

```bash
conda activate victoria-burnt
python scripts/run_phase_03.py --step pilot
python scripts/run_phase_03.py --step select
python scripts/run_phase_03.py --step finalise
python -m pytest --junitxml=junit.xml
python scripts/run_phase_03.py --junit-xml junit.xml
rm junit.xml
```
