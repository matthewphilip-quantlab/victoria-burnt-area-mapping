# Phase 8/9 — Final evaluation, Part A: rules, rehearsal and test data

**DS purpose:** Fix every evaluation rule and test the scoring code on training-side fires first, so that the test set can be scored once, without choices made after seeing a result. This part then builds the East Gippsland test data.

**No model, baseline or BurnCube result exists for the test set.** `evaluation.scores_locked` is still true.

## What was done

- The scoring code was compared with PRD C12, corrected, rehearsed on four fires outside the Test AOI and frozen.
- 24 test fires were identified. Seven have 500 ha or more in the AOI and Victoria and are evaluated.
- **Official: five fires are ready (tier 1), two fail (tier 3).** The five hold 485,586.7 ha, which is **41.7%** of the evaluated hectares. The Snowy Complex, `2020-W202045016`, is one of the two that fail.
- **Supplementary (C13):** the Snowy Complex with corrected dates is tier 1. See "Part A2, STEP 2".
- Every image was checked by eye. 27 dates were rejected for smoke or cloud, 23 of them for the official Snowy Complex.
- With the supplementary version, the set covers 1,150,956.9 ha, which is **98.8%** of the evaluated hectares.
- Labels and features were rebuilt at 75,071 random pixels of the official set and 19,998 of the supplementary version by a second route: 0 differences in label, ignore reason and pixel owner.

### C12 against the code

| C12 rule | First version (`b580bfe`) | Now | Match |
| --- | --- | --- | --- |
| Test fires are events with a C1 test record; polygon clipped to AOI and Victoria | Clipped to the AOI only | Clipped to both | Yes, fixed |
| 500 ha or more is evaluated, smaller ones are listed | Yes, on the area before the Victoria clip | On the clipped area | Yes, fixed |
| Own grid, image pair and C7 masks per fire | Yes | Yes | Yes |
| Outside Victoria is ignored | Yes | Yes | Yes |
| Outside the AOI is ignored | No explicit mask | Own mask and reason code | Yes, fixed |
| Other 2019–20 bushfires in the grid are ignored | Counted as burnt | Ignored, whatever their date | Yes, fixed |
| Tier 1: one date per image, C6 | Yes | Yes | Yes |
| Tier 2: composite of the usable dates closest to the anchor, only when no date qualifies | Missing | Built, must pass C6 | Yes, fixed |
| Tier 3: not scored, logged | Dropped | Logged as tier 3 with reason | Yes, fixed |
| Official score: mean per-fire IoU on the whole grid, model against baseline | On owned pixels | On the whole grid | Yes, fixed |
| Pooled scores and area error count each pixel once | Ties to the larger fire | Ties to the first fire ID | Yes, fixed |
| Say so when mean and pooled scores disagree | Missing | In the verdict | Yes, fixed |
| Per-fire scores, tier 1 alone, share of hectares | Partly | All three | Yes, fixed |
| BurnCube only where it has data | Yes | Yes | Yes |
| Error analysis: land tenure, edge distance, cloud, NDVI, severity | Other classes, no severity | The classes of C12 | Yes, fixed |
| Scored once, with `--final-run` | Single run, no flag | Both | Yes, fixed |

Where C12 leaves room, the code does this:

- A composite pixel without a usable date keeps the class snow, or water before the fire, when a cloud-free date shows it. It is ignored for that reason.
- For a composite, the C7 window for other fires runs from the earliest pre-fire date used to the latest post-fire date used.

### Order of events

This is stated plainly because it is a weakness of the process:

- **The test lock was opened before the code was committed.** The first freeze was at 01:47:13 UTC on 2026-12-25 and the lock was opened at 01:47:32. The commits came later.
- Philip approved C12 before the lock was opened, but the text did not reach the coder until afterwards.
- The rules were therefore corrected **after** fire outlines, hotspot dates and cloud cover had been read, and before any test label or prediction existed.
- A second correction came after the first test images had been looked at. It fixed a bug (next section) and changed no rule.

Evidence: file times and SHA-256 hashes in [first_freeze_file_times.csv](phase_08/first_freeze_file_times.csv), and the freeze files with a [note](phase_08/frozen_rules_note.md). Files changed after the first freeze, before the C12 correction: `configs/config.yaml` (lock and comment), `src/victoria_burnt/imagery.py`, `scripts/check_test_data.py` (new), `README.md`, `tests/test_config.py`, `tests/test_benchmark.py`, `tests/test_phase_03.py`. The frozen modules kept their hashes until then.

### A bug found in the test images

On 2020-01-28 two scenes per tile overlap. The first scene's "no data" flag hid the data of the second, and the log called 0% of `2020-W202044043` clear. The true value is 83.5%.

- Fixed in `8584d73`, with a test. A pixel now has data when any scene of the date has.
- All scene statistics of the seven test fires were computed again. Apart from 2020-01-28, no value moved by more than 0.14 points.
- Phase 3 has nine dates with doubled scenes. All nine keep the same values.
- Of the 334 Phase 3 dates that span several tiles, only those among the nine were computed again. None of the 334 lies within 0.5 points below a C6 limit, so an effect of the size seen here could not change a selection.

### Rehearsal

| Fire | Tier | Why chosen | Result |
| --- | --- | --- | --- |
| 2019-W201915122 | 1 | Plain fire | Labels equal Phase 4, baseline counts equal Phase 5, held-out model counts equal Phase 6 |
| 2020-W202014018 | 1 | Neighbouring fires in its box | The same, 0 differing label pixels |
| 2018-W201812048 | 2 | No qualifying post-fire date | Composite of ten dates; every sampled pixel has the right date and value |
| 2019-W201952027 | 3 | Composite fails C6 (88.5%) | Logged as tier 3 |

The first version differed from Phase 4 in 367 label pixels of `2020-W202014018`, because it counted the neighbours as burnt. With C12 the difference is gone. The rehearsal scores are not reported: the model was trained on these fires.

### Test fires of 500 ha or more

| Fire | Name | Start | C2 end | ha | Pre | Post | Status |
| --- | --- | --- | --- | ---: | --- | --- | --- |
| 2020-W202034022 | Glen Valley | 2019-11-22 | 2019-11-29 | 601.3 | 2019-11-19 | 2019-12-04 | Tier 1 |
| 2020-W202036026 | Upper Murray, Walwa | 2019-12-29 | 2020-02-07 | 111,937.2 | 2019-12-26 | 2020-02-22 | Tier 1 |
| 2020-W202041035 | Tambo Complex | 2019-11-22 | 2020-02-24 | 325,228.4 | 2019-11-16 | 2020-02-27 | Tier 1 |
| 2020-W202041060 | Shannonvale | 2020-01-01 | 2020-01-25 | 44,329.3 | 2019-12-09 | 2020-02-22 | Tier 1 |
| 2020-W202041066 | Bindi | 2020-01-02 | 2020-01-18 | 3,490.5 | 2019-12-26 | 2020-01-25 | Tier 1 |
| 2020-W202044043 | Hotham Heights | 2019-12-31 | 2020-01-16 | 14,069.9 | 2019-12-24 | none | Tier 3 |
| 2020-W202045016 | Snowy Complex | 2020-01-06 | 2020-06-07 | 665,370.2 | none | none | Tier 3 |

The other 17 fires (1,621.4 ha) are listed only, see [test_fires.csv](phase_08/test_fires.csv). `2020-W202041064` had 1,530 ha in the AOI, but only 102 ha of it are in Victoria.

**Unrelated fires under one key.** No event has more than one name or start date. Two deserve a look, and the rule was not changed:

- `2020-W202045016`: the hotspots show the area burning at least 15 days before its recorded start (next section). Several fires were probably merged into this complex.
- `2020-W202036026`: two large parts lie 9.8 km apart.

### `2020-W202045016`: how the end date comes about

- Recorded start 2020-01-06, C2 end 2020-06-07, 20,346 detections on 89 days.
- Before the recorded start there are **37,600 detections on 15 days**, back to 2019-12-22, the first day searched. The other six fires have at most 10.
- Activity drops after 9 February: 19,703 of the 20,346 detections lie before that date.

| Week from | Detections | Week from | Detections | Week from | Detections |
| --- | ---: | --- | ---: | --- | ---: |
| 01-06 | 1,944 | 03-02 | 3 | 04-27 | 3 |
| 01-13 | 6,926 | 03-09 | 69 | 05-04 | 7 |
| 01-20 | 2,238 | 03-16 | 42 | 05-11 | 8 |
| 01-27 | 7,114 | 03-23 | 119 | 05-18 | 4 |
| 02-03 | 1,481 | 03-30 | 33 | 05-25 | 1 |
| 02-10 | 1 | 04-06 | 11 | 06-01 | 1 |
| 02-17 | 93 | 04-13 | 73 | | |
| 02-24 | 126 | 04-20 | 49 | | |

- The longest gaps are 11 days (27 May to 7 June), 9 days (18 to 27 May) and 8 days (2 to 10 March). None reaches the 14 days of C2, so the chain never breaks.
- After 31 March there are 169 detections, 149 of them inside the polygon. They form small clusters along the southern edge between 148.2° and 149.8° E ([map](figures/phase_08/end_date_2020-W202045016.png), [table](phase_08/end_date_2020-W202045016_late.csv)).
- None lies within 1 km and 14 days of a recorded planned burn. The data do not say what they are.
- The last detection, on 7 June, is a single one outside the polygon. It alone moves the end date from 27 May to 7 June.
- Under C2 the post-fire image would come from June or July, five months after most of the burning.

### Images rejected by eye

The state of Part A. The 23 rejected dates of the Snowy Complex are in [visual_check.csv](phase_08/visual_check.csv).

| Fire | Date | Reason |
| --- | --- | --- |
| 2020-W202041060 | pre 2019-12-24 | Dense smoke over the north-east and south-east; replaced by 2019-12-09 |
| 2020-W202044043 | post 2020-02-02 | Wide thin cloud and shadow that the mask misses |
| 2020-W202044043 | post 2020-02-07 | Haze veil over the whole image; Phase 3 rejected the same date for a neighbouring fire |
| 2020-W202044043 | post 2020-02-12 | Cloud over almost the whole image |

**The two verdicts on 2 and 7 February decide the tier of `2020-W202044043`.** With both rejected, its composite covers 86.0% of the polygon, below the 90% of C6. With them it passed. The verdicts were written before the new composite was computed and were not changed afterwards. The pass for 2020-01-18 is borderline (haze, ground visible).

### Data sources

- **Scene lists.** The DEA STAC service was offline from 23 December 2026. The lists were read from the STAC records in DEA's public bucket. Check: for 59 fires and 1,281 scenes of Phase 3, both ways give the same scenes and data types.
- **BurnCube:** downloaded for the five ready fires; no pixel without an observation. The product has interim status and covers 1 July 2019 to 30 June 2020. Only files, grid and coverage were checked, not the values against the labels.
- **PLM25:** 90,536 records, CC BY 4.0. It shows land tenure as of 2026, not 2020.
- **Severity map:** ordered by Philip through [DataShare](https://datashare.maps.vic.gov.au/search?md=7b4e8b68-7803-5844-8b12-4edda539cb4d), on disk since 2026-12-25. See "Part A2, STEP 2".

### Part A2, STEP 1: code for PRD C13

STEP 1 of [phase_08_part_A2.md](../docs/phase_08_part_A2.md) is finished. The rules were frozen at 03:51:55 UTC on 2026-12-25 in [frozen_rules_c13.json](phase_08/frozen_rules_c13.json) and committed in `c80b259`. No image of `2020-W202045016` had been opened or downloaded at that time. Everything above this section is the state of Part A, except the status of this fire.

- The C13 parameters (10%, 14 days, 99%) are in the config. The hotspot search now also goes backwards until a gap of more than 14 days is seen.
- A supplementary version has its own fire ID (`2020-W202045016-C13`), folders, tables and pixel ownership.
- The scoring step writes `test/official/` and `test/supplementary/<fire ID>/` in one run. Each fire is predicted once. The verdict uses the official counts only.
- A composite is made only after every date that could enter it has a written verdict. This holds for fires named with `--inspect-first` and for every supplementary version.
- **Rehearsal.** The earlier checks still equal Phases 4 to 6. The supplementary path ran on `2020-W202014018` with the 10% limit forced. Its corrected dates equal its recorded dates, and both versions gave the same counts, as they should.
- **Dry run.** `select`, `build` and `audit` also ran for both versions on the rehearsal fires, with a supplementary composite (`2018-W201812048`). Its tables went to a temporary folder and are not kept.
- **Not rehearsed on a real fire:** corrected dates that differ from the recorded ones. No rehearsal fire has them, so only unit tests cover this.

### Part A2, STEP 2: the Snowy Complex

**Dates (point 8).** `--step dates` gives the values listed in the handover below, now saved in [corrected_dates.csv](phase_08/corrected_dates.csv). C13 applies to `2020-W202045016` only: 66.1% of its detections lie before the recorded start. Detections per week from the corrected start, 2019-11-25:

| Week from | Detections | Week from | Detections | Week from | Detections |
| --- | ---: | --- | ---: | --- | ---: |
| 11-25 | 189 | 01-06 | 1,944 | 02-17 | 93 |
| 12-02 | 103 | 01-13 | 6,926 | 02-24 | 126 |
| 12-09 | 315 | 01-20 | 2,238 | 03-02 | 3 |
| 12-16 | 1,689 | 01-27 | 7,114 | 03-09 | 69 |
| 12-23 | 1,401 | 02-03 | 1,481 | 03-16 | 42 |
| 12-30 | 35,982 | 02-10 | 1 | later | 309 |

Up to the day of the supplementary pre-fire image (2019-11-01) there are 0 detections. The official version uses no pre-fire image. Up to 2019-12-26, the date that was rejected, there were 3,207 (5.3%).

**Status**

| Version | Tier | Pre-fire | Post-fire | Reason |
| --- | --- | --- | --- | --- |
| Official | **3, not scored** | Composite of 6 dates: 5.98% of the polygon clear | Composite of 7 dates: 88.46% clear | Both below the 90% of C6 |
| Supplementary | **1** | 2019-11-01: 100.0% clear | 2020-03-20: 92.7% clear | One qualifying date on each side |

- **2019-12-26, the only pre-fire date that qualified by the mask (93.2%), was rejected by eye.** Dense smoke hides the ground over the western third, and the mask calls most of it clear.
- Every verdict was committed before the composite that depends on it: post-fire dates in `b331c32`, pre-fire dates in `6abccef`.
- The November image shows a few small burn scars bounded by tracks east of Cann River. In the March image roughly 2% of the land is cloud or shadow that the mask misses. Both are estimates by eye.

**Two definitions of missing data in the frozen code.** Found in STEP 2. Philip decided on 2026-12-25 to keep the frozen code and every tier as they are. The official version is tier 3 under both definitions, because its pre-fire composite reaches only 5.98%. The selection uses the contiguity flag of the product. The later check of saved images asks for a value in all ten saved bands. On the edges of steep slopes in winter shade the averaged 20 m pixel has a value while the flag says no. This moves the official post-fire composite across the 90% line, but not the tier:

| Composites of the official version | Pre-fire | Post-fire | Meets C6 |
| --- | ---: | ---: | --- |
| Flag, with the verdicts by eye (**official**) | 5.98% | 88.46% | No |
| Flag, all dates | 95.54% | 89.20% | No |
| Saved bands, with the verdicts by eye | 5.98% | 90.49% | No |
| Saved bands, all dates | 95.54% | 91.12% | Yes |

- Under the definition that selects images, the verdicts by eye did not decide the tier.
- In the image pairs in use the two definitions differ by at most 0.07 points, and Hotham Heights has the same values under both.
- Source: [composite_coverage.csv](phase_08/composite_coverage.csv).

**Severity map (point 15).** The file `ANZVI0803008638_FireSeverityFinal_20200414.tif` is a 20 m raster in EPSG:3111 with exactly the classes 0 to 6 of the config. It is on the grids of all six datasets. Only classes and coverage were checked. Share of the polygon with a class other than "no data":

| Fire | Mapped |
| --- | ---: |
| 2020-W202034022 Glen Valley | **0%** |
| 2020-W202036026 Walwa | 99.8% |
| 2020-W202041035 Tambo Complex | 99.0% |
| 2020-W202041060 Shannonvale | 99.9% |
| 2020-W202041066 Bindi | **0%** |
| 2020-W202045016-C13 Snowy Complex | 95.6% |

- The map does not cover Glen Valley and Bindi (4,091.8 ha together), so recall by severity class cannot include them.
- `severity_map_coverage_pct` in the dataset summaries says 100% for all fires. It only means that the raster reaches there, because "no data" is a class in this file. Use [severity_check.csv](phase_08/severity_check.csv) instead.

**Server outage and fallback.** The Victorian WFS server has answered with HTTP 504 since about 19:12 AEDT on 2026-12-25, and the build asks it for the land tenure source (PLM25). Philip decided the same day to use the files on disk in that case.

- `src/victoria_burnt/download.py` now does this only when the server cannot be reached (no connection, or a 5xx status), every page matches its recorded checksum, the source matches its recorded sha256, and all records are there. Otherwise it stops. A refusal such as 404 also stops it.
- It writes nothing, so the recorded sha256 and download date stay the same. Each use is logged with the word `FALLBACK`.
- This file is not frozen, and no frozen file changed. Tests: `tests/test_download.py`.

- The fallback was used in both builds on 2026-12-25.

**Datasets (points 12 to 14)**

- **Supplementary version:** 32,932,400 pixels, of which 13,992,445 are burnt, 4,576,500 unburnt and 14,363,455 ignored. Most ignored pixels lie outside Victoria (9,655,882) or in cloud or shadow, grown by 100 m (2,788,429). The burnt pixels cover 559,697.8 ha.
- **Alignment:** the outline follows the edge of the burn in the image and in the dNBR map ([figure](figures/phase_08/supplementary_alignment/2020-W202045016-C13.jpg)). Cloud, water, neighbouring fires and New South Wales are ignored as they should be. dNBR was only looked at in this figure; no statistic by class was computed.
- **Five ready fires unchanged:** labels, features and all four layers have the same SHA-256 as before STEP 2. The pixel owners did not change either, because the official version was not added ([before](phase_08/dataset_hashes_before_a2.json), [after](phase_08/dataset_hashes_after_a2.json)).
- **Independent pixel check:** 19,998 pixels of the supplementary version, 0 differences in label, ignore reason, public land, edge class, nearness to cloud and owner. The largest feature difference is 1.7e-07. The owner was compared at 19,873 pixels; the others lie almost equally far from two fires. The repeated check of the official set gives the same result as in Part A.
- **Both audits** pass, with the frozen rules unchanged.
- The data folder grew from 16.1 to 36.9 GB in STEP 2, features included. This is below the 60 GB limit.

### Handover for STEP 2 (written before it, now done)

**Philip's decisions.** C2 is unchanged. The rejections of 2 and 7 February for `2020-W202044043` stand, so it stays tier 3. The image pair of `2020-W202041066` stays.

**Dates under C13.** The backward search was tried on the seven fires before the freeze, from hotspots alone. These values were read from the screen. `--step dates` writes them to `corrected_dates.csv` in STEP 2, and that file is then the source.

| Fire | Detections, corrected start to C2 end | Before the recorded start | Share | C13 applies |
| --- | ---: | ---: | ---: | --- |
| 2020-W202034022 | 83 | 0 | 0% | No |
| 2020-W202036026 | 8,263 | 0 | 0% | No |
| 2020-W202041035 | 46,272 | 1 | 0.002% | No |
| 2020-W202041060 | 3,053 | 0 | 0% | No |
| 2020-W202041066 | 445 | 10 | 2.2% | No |
| 2020-W202044043 | 560 | 0 | 0% | No |
| 2020-W202045016 | 60,025 | 39,679 | 66.1% | **Yes** |

For `2020-W202045016`:

| | Start | End | Pre-fire window | Post-fire window |
| --- | --- | --- | --- | --- |
| Official (C2) | 2020-01-06 | 2020-06-07 | 2019-12-07 to 2020-01-05 | 2020-06-08 to 2020-07-07 |
| Supplementary (C13) | 2019-11-25 | 2020-02-23 | 2019-10-26 to 2019-11-24 | 2020-02-24 to 2020-03-24 |

- Part A counted 37,600 detections before the recorded start, because it searched back to 2019-12-22 only. The search now reaches 2019-10-23.
- The scene list and cloud cover of the supplementary windows have not been read.
- Official version: 2019-12-26 is the only pre-fire date that passes C6 (93.2% of the polygon clear). No post-fire date passes; the best is 2020-06-18 with 88.1%. A composite is needed, and tier 3 is an acceptable outcome.

**Order of commands.** Do not change a frozen file, or every step refuses to run.

```bash
python scripts/run_phase_08.py --step dates
python scripts/run_phase_08.py --step select --inspect-first 2020-W202045016   # downloads the dates to inspect
# write a verdict for every listed date in visual_check.csv, then select again; inspect the composite and the pair too
python scripts/run_phase_08.py --step select --supplementary                   # the same, with supplementary_visual_check.csv
python scripts/report_corrected_dates.py                                       # weeks, detections up to each pre-fire image
python scripts/run_phase_08.py --step build
python scripts/run_phase_08.py --step build --supplementary                    # after the official build
python scripts/run_phase_08.py --step audit
python scripts/run_phase_08.py --step audit --supplementary
python scripts/hash_test_data.py reports/phase_08/dataset_hashes_after_a2.json
python scripts/check_test_data.py --region test --samples 20000
python scripts/check_test_data.py --region supplementary --samples 20000
```

**Watch out for:**

- **Verdicts.** The columns are `fire_id,role,date,verdict,reason`. Reject only for cloud, smoke, shadow or missing data. A burn scar in a pre-fire image is reported, not rejected. Supplementary rows use the ID `2020-W202045016-C13`.
- **Size.** The grid is 7,888 x 4,175 pixels (32.9 million). The 39 features alone take about 5 GB of memory. The official post-fire window has 18 dates to download. Stop and tell Philip if downloads would exceed 60 GB; 188 GB of disk were free on 2026-12-25.
- **Hashes.** `dataset_hashes_before_a2.json` holds the five ready fires before STEP 2. Labels and features must stay identical. Only `layer_own` may change, and only if the official version is added.
- **Not run yet:** `report_corrected_dates.py` and `check_test_data.py --region supplementary`. Neither is frozen, so they can be fixed.
- **Do not rerun `report_end_date.py`.** It reads every saved hotspot file, so its counts before the start date would now include the longer search.

## Artefacts produced

- `src/victoria_burnt/{composite,evaluation,testset}.py`, `scripts/run_phase_08.py` — composites, scoring, test data; steps for rehearsal, data and scoring
- `scripts/check_test_data.py`, `scripts/report_end_date.py` — independent pixel check; end date analysis
- `src/victoria_burnt/download.py`, `tests/test_download.py` — fallback to the files on disk, with tests
- `scripts/check_severity_map.py`, `reports/phase_08/severity_check.csv` — classes and coverage of the severity map
- `reports/phase_08/dataset_hashes_after_a2.json`, `pixel_check_supplementary.csv` — checks after STEP 2
- `scripts/report_composite_coverage.py`, `reports/phase_08/composite_coverage.csv` — tier 3 composites with and without the verdicts by eye, under both definitions of missing data
- `reports/phase_08/corrected_dates*.csv`, `reports/phase_08/supplementary_*.csv` — dates, scenes, verdicts and images of the C13 version
- `src/victoria_burnt/supplement.py` — the supplementary version of a fire (C13)
- `scripts/report_corrected_dates.py`, `scripts/hash_test_data.py` — detections per week and per image; hashes of the test data
- `reports/phase_08/frozen_rules_c13.json` — rules in force; the three older versions stay
- `reports/phase_08/dataset_hashes_before_a2.json` — labels, features and layers of the five ready fires before STEP 2
- `reports/phase_08/{test_fires,image_pairs,scene_log,visual_check,dataset_summary}.csv` — the test data, fire by fire and date by date
- `reports/phase_08/{detections_before_start,fire_end_dates}.csv`, `end_date_2020-W202045016_*.csv` — hotspot dates
- `reports/phase_08/pixel_check_{rehearsal,test}.csv` — independent check
- `reports/figures/phase_08/{images,alignment}/` — image and alignment figures. The composite shown for `2020-W202044043` is the first one, which includes the rejected dates.
- `data/interim/phase_08/test_datasets/` — features and labels, not committed

## Metrics

| Metric | Value | Source |
| --- | --- | --- |
| Test fires, evaluated, listed only | 24, 7, 17 | `reports/metrics/phase_08_data.json` → `test_data` |
| Ready fires per tier, official | 5 in tier 1, 0 in tier 2 | same → `test_data.fires_per_tier` |
| Evaluated fires in tier 3, official | 2 | same → `test_data.tier_3` |
| Hectares that can be scored, official | 485,586.7 of 1,165,026.8 (41.7%) | same → `test_data.ready_share_pct` |
| Hectares with the supplementary version | 1,150,956.9 of 1,165,026.8 (98.8%) | same → `test_data_supplementary.sets` |
| Images rejected by eye, official and supplementary | 27, 0 | same → `images_rejected_by_eye` |
| Datasets of the ready fires that changed in STEP 2 | 0 of 5 | `reports/phase_08/dataset_hashes_{before,after}_a2.json` |
| Test label grids at each C12 freeze | 0 | `reports/phase_08/frozen_rules_c12*.json` |
| Pixels checked by a second route, official | 75,071, label differences 0 | `reports/phase_08/pixel_check_test.csv` |
| The same, supplementary | 19,998, label differences 0 | `reports/phase_08/pixel_check_supplementary.csv` |
| Edge distance class differences, official | 7, on the class limit | `reports/phase_08/pixel_check_test.csv` |
| Tests passed after STEP 2 of Part A2 | 252 of 252 | `reports/metrics/phase_08_data.json` → `pytest` |

## Deviations from PRD

- None in the rules. The process deviation (lock opened before the commit) is described under "Order of events".
- The first build wrote the test datasets into `data/processed`, next to the training fires. A Phase 4 test caught it. They were built again in their own folder, with the same labels, and the test was not loosened. No training step ran in between.
- Edge distance classes come from a drawn buffer, so pixels within 0.64 m of a limit can fall in the neighbouring class. This touches the error analysis only.

## Open issues

1. **Part B, the single scoring run**, has not started. `evaluation.scores_locked` is still true.
2. **The official result covers 41.7% of the evaluated hectares.** This needs to stand next to every official score.
3. `2020-W202041066`: the pre-fire image already shows an older scar in the north-east of the polygon. The label counts this patch as burnt. Philip decided to keep the pair.
4. The severity map has no data for `2020-W202034022` and `2020-W202041066`. Recall by severity class leaves them out.
5. `2020-W202034022`: one cloud shadow and a few small clouds, about 2% of the box, are not masked.

## How to reproduce

The state of Part A comes from commit `ba556b5`, where `select` still had the option `--hold`. With the code in force:

```bash
conda activate victoria-burnt
python scripts/run_phase_08.py --step rehearse
python scripts/run_phase_08.py --step dates
python scripts/run_phase_08.py --step select --inspect-first 2020-W202045016
python scripts/run_phase_08.py --step select --supplementary
python scripts/report_corrected_dates.py
python scripts/report_composite_coverage.py
python scripts/run_phase_08.py --step build
python scripts/run_phase_08.py --step build --supplementary
python scripts/run_phase_08.py --step audit
python scripts/run_phase_08.py --step audit --supplementary
python scripts/hash_test_data.py reports/phase_08/dataset_hashes_after_a2.json
python scripts/check_test_data.py --region test --samples 20000
python scripts/check_test_data.py --region supplementary --samples 20000
python scripts/check_severity_map.py
pytest
```
