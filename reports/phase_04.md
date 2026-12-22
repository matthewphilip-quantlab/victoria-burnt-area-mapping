# Phase 4/9 — Features and label rasterisation

**DS purpose:** Turn each image pair and fire polygon into a clean per-pixel dataset, with labels that match the imagery and folds that keep whole fires together, so that later scores are not inflated by bad pixels or leakage.

**Result:** all 45 fires have a dataset, a fold and an alignment verdict. No fire was dropped. 13,867,536 pixels are valid (5,214,690 burnt, 8,652,846 unburnt) and 1,808,667 (11.5%) are ignored. 32 fires pass the alignment check and 13 are marked `review`. Three fires have a weak dNBR signal.

## What was done

- **Labels** (PRD FR-4, C7): polygons were rasterised on the Phase 3 grid by pixel centre. Label 1 is burnt, 0 unburnt, 255 ignore. Every ignored pixel carries one reason.
- **Features** (FR-3): 39 per pixel. Ten bands before and after, NBR, NDVI and NDMI before and after, their changes (before minus after for all), and the change in each band. Undefined values stay missing. Nothing is clipped, filled or normalised.
- **Folds** (C8): fires whose bounding boxes lie within 5 km were linked into 36 groups, then assigned to five folds by number of fires, then area.
- **Alignment check:** all 45 figures were opened, and unclear places were viewed at full resolution next to the true-colour image.
- **dNBR sanity check:** median dNBR of burnt and unburnt pixels per fire. Information only: no fire was dropped and nothing was tuned.
- **Test set:** nothing was built for the Test AOI, and `assert_test_unlocked` and `test_lock` are unchanged.

### Folds

| Fold | Fires | Groups | Area (ha) | Largest fire (ha) | Seasons (fires) |
| --- | --- | --- | --- | --- | --- |
| 1 | 9 | 7 | 121,318.9 | 105,360.8 | 2017–18 (2), 2018–19 (1), 2019–20 (3), 2021–22 (1), 2023–24 (2) |
| 2 | 9 | 7 | 25,432.3 | 9,766.1 | 2017–18 (2), 2018–19 (2), 2019–20 (2), 2022–23 (1), 2023–24 (2) |
| 3 | 9 | 8 | 52,868.5 | 21,311.6 | 2017–18 (3), 2018–19 (2), 2019–20 (2), 2023–24 (2) |
| 4 | 9 | 7 | 17,266.9 | 6,289.9 | 2016–17 (2), 2019–20 (1), 2020–21 (3), 2021–22 (2), 2023–24 (1) |
| 5 | 9 | 7 | 16,065.1 | 6,389.6 | 2016–17 (2), 2017–18 (1), 2018–19 (2), 2019–20 (3), 2020–21 (1) |

Source: `reports/metrics/phase_04.json` → `folds`; per fire in `reports/phase_04/folds.csv`. The areas cannot be balanced, because `2020-W202034041` alone is larger than any other whole fold.

### Fires marked `review`

Source: `reports/phase_04/alignment_check.csv`. All 45 stay in the dataset.

| Problem | Fires | What was seen |
| --- | --- | --- |
| Scar runs past the label, so burnt ground is used as unburnt | `2017-W201722025`, `2018-W201813035`, `2021-W202122016` | Strip and tongue south of the main scar; eastern spur and south-western edge; western and eastern sides |
| Missed cloud or shadow used as valid | `2018-NK-261d56637df7`, `2019-W201953051`, `2020-W202022069`, `2020-W202034041`, `2022-W20221315`, `2022-W20222243` | Whole shadows, small clouds or haze. `2018-NK-261d56637df7` also has burnt-looking patches without a matching record |
| Grey zone covers burnt ground around hairline slits | `2018-W201834088`, `2020-W202014018` | Outline and scar agree, but slits inside the label count as edges |
| Cause cannot be told from the images | `2019-W201915122`, `2021-W202113008` | A paddock on the northern edge changed on both sides of the outline; two paddocks at the southern box edge were burnt or ploughed |

### Weak dNBR signal

Median dNBR burnt minus unburnt is below 0.1. Source: `reports/phase_04/dnbr_medians.csv`.

| Fire ID | Burnt | Unburnt | Difference | Alignment |
| --- | --- | --- | --- | --- |
| `2017-W201722031` | 0.075 | 0.009 | 0.066 | pass |
| `2022-W20222243` | 0.069 | -0.004 | 0.073 | review |
| `2019-W201915122` | 0.098 | 0.007 | 0.091 | review |

### Residual visible cloud

For the kept images with a hand-tuned cloud outline from Phase 3, this is the visible cloud and shadow still inside valid pixels after the 100 m buffer. Source: `reports/phase_04/residual_cloud.csv`.

| Fire ID | Image | Burnt pixels | Unburnt pixels |
| --- | --- | --- | --- |
| `2019-W201953051` | post | 700 (1.48%) | 266 (0.63%) |
| `2020-W202034041` | post | 11,064 (0.47%) | 24,156 (0.71%) |
| `2022-W20221315` | post | 683 (0.43%) | 3,897 (1.92%) |
| `2022-W20222243` | pre | 727 (6.79%) | 1,248 (9.05%) |

The buffer repairs the edges of clouds the DEA mask found. It cannot repair a cloud or shadow the mask missed completely. Shadow the mask calls water is not in this count.

## Artefacts produced

- `scripts/run_phase_04.py` — builds, checks and summarises this phase
- `src/victoria_burnt/rasterise.py` — label classes, grey zone and ignore reasons
- `src/victoria_burnt/features.py` — the 39 features
- `src/victoria_burnt/folds.py` — groups and folds
- `src/victoria_burnt/dataset.py` — builds, saves, reads, summarises and plots one dataset per fire
- `src/victoria_burnt/labels.py` → `other_burnt_masks()` — the one function that reads other fires for the ignore mask; it returns only true/false grids
- `tests/test_phase_04.py` — tests for this phase
- `reports/phase_04/folds.csv` — fold and group per fire
- `reports/phase_04/dataset_summary.csv` — pixels per class and reason, and label hectares, per fire
- `reports/phase_04/alignment_check.csv` — verdict and reason per fire, written by hand
- `reports/phase_04/dnbr_medians.csv` — median dNBR per class
- `reports/phase_04/label_slits.csv` — narrow holes per label and the burnt pixels they cost
- `reports/phase_04/residual_cloud.csv` — visible cloud left in valid pixels
- `reports/figures/phase_04/<fire_id>.jpg` — 45 alignment figures
- `reports/metrics/phase_04.json` — all totals
- `data/processed/<fire_id>/features.tif` and `labels.tif` — the datasets, not committed

## Metrics

Sources are keys in `reports/metrics/phase_04.json` unless another file is named.

| Metric | Value | Source |
| --- | --- | --- |
| Fires with dataset, fold and verdict | 45 | `n_fires` |
| Features per pixel | 39 | `features.n` |
| Total pixels | 15,676,203 | `pixels.total_pixels` |
| Burnt | 5,214,690 | `pixels.burnt` |
| Unburnt | 8,652,846 | `pixels.unburnt` |
| Ignored | 1,808,667 (11.5%) | `pixels.ignored`, `pixels.ignored_pct` |
| – cloud or shadow, with buffer | 921,302 | `pixels.ignored_by_reason.cloud_or_shadow` |
| – grey zone | 626,853 | `pixels.ignored_by_reason.grey_zone` |
| – water before the fire | 115,218 | `pixels.ignored_by_reason.water` |
| – other burnt land | 93,668 | `pixels.ignored_by_reason.other_burnt_land` |
| – no data | 37,639 | `pixels.ignored_by_reason.no_data` |
| – snow | 13,987 | `pixels.ignored_by_reason.snow` |
| – undefined index | 0 | `pixels.ignored_by_reason.undefined_index` |
| Burnt share of valid pixels | 37.6% | `pixels.burnt_pct_of_valid` |
| Fewest valid pixels in a fire | 8,510 burnt, 9,470 unburnt | `pixels.min_valid_burnt_per_fire`, `pixels.min_valid_unburnt_per_fire` |
| Valid pixels with reflectance below 0 or above 1 | 0 | `pixels.valid_with_reflectance_below_0`, `pixels.valid_with_reflectance_above_1` |
| Polygon area | 232,951.7 ha | `label_ha.polygon_ha` |
| Rasterised label before masking | 232,951.8 ha | `label_ha.label_ha_before_masking` |
| Valid burnt area after masking | 208,587.9 ha (89.5%) | `label_ha.label_ha_after_masking`, `label_ha.kept_pct` |
| Alignment | 32 pass, 13 review | `alignment.n_by_verdict` |
| Median over fires of the dNBR difference | 0.282 | `dnbr.median_difference_over_fires` |
| Fires with a difference below 0.1 | 3 | `dnbr.low_difference_ids` |
| Fires with slits; burnt pixels they cost | 12; 22,869 | `label_slits` |
| Valid pixels called water after the fire | 111,852 burnt, 3,773 unburnt | `valid_pixels_called_water_post_fire` |
| Disk use | 1,878,647,752 bytes features, 478,722 bytes labels (about 1.9 GB) | `disk_bytes` |
| Tests | 140 passed, 0 failed, 0 skipped | `pytest` |

Each pixel is counted under the first reason that applies: grey zone, no data, cloud or shadow, snow, water, other burnt land, undefined index. The counts per reason are therefore not the full extent of each problem.

## Deviations from PRD

None. Where C7 and C8 leave room, these readings were used:

1. **Pieces of test fires in the ignore mask.** Some leakage-excluded records belong to the same fire event as a test record but are not test records themselves. C7 allows leakage-excluded records and forbids test fire records, so these pieces are used and every record with a test ID is removed first. **Decision (Philip, 2026-12-23): keep as built.** A stricter reading would have left them out. Only the 11 training fires of 2019–20 are affected by this choice. No count is given, because it would describe the pieces of test fires.
2. The grey zone follows the edges of the fire's own polygon, not those of other burns in the box.
3. All recorded fire types, planned burns included, count as other burnt land. None is ever a positive label.
4. The bounding box for the 5 km rule is the image grid of the fire, which is the polygon box snapped outward to whole pixels.
5. A seventh ignore reason, undefined index, was added for pixels where an index divides by zero. No pixel needs it.

Added beyond the task list: `label_slits.csv`, `residual_cloud.csv` and `dnbr_medians.csv`, and the modules `folds.py` and `dataset.py`.

## Open issues

**Known limits of the data**

- **13 fires are marked `review`.** The three scars that run past the label put wrong labels into the unburnt class. **Decision (Philip, 2026-12-23): keep all 13 review fires, with no manual label edits. Phase 5 reports metrics with and without them.**
- **Slits in the labels cost burnt pixels.** C7 applies the grey zone to every polygon edge, including holes. This costs `2020-W202014018` 12,466 burnt pixels and `2018-W201834088` 2,846, equal to 9.3% and 31.5% of the burnt pixels they have left (`reports/phase_04/label_slits.csv`). The slits look like digitising gaps, not unburnt ground. **Decision (Philip, 2026-12-23): leave as is**, C7 is unchanged.
- **Missed cloud and shadow remain** in valid pixels, worst in `2022-W20222243`. Only four images were measured, so other fires may hold some too.
- **Fresh scars are often called water after the fire**, for example 57,642 valid burnt pixels in `2019-W201944040` (`reports/phase_04/dataset_summary.csv`). This supports C7 in excluding only water before the fire. Real flooding after a fire would stay in.
- **Cloud just outside the image box** is not known, so it cannot be grown into the box.
- **Fire History covers Victoria only.** Burns across the border are not masked.
- **Unrecorded burns** cannot be masked and stay labelled unburnt.
- **One fire dominates:** `2020-W202034041` has 2,351,609 of the burnt pixels (`reports/phase_04/label_slits.csv`). Its weight should be capped when pixels are sampled.

## How to reproduce

`alignment_check.csv` is written by hand after looking at the figures. The `finalise` step reads it.

```bash
conda activate victoria-burnt
python scripts/run_phase_04.py --step build
python scripts/run_phase_04.py --step finalise
python -m pytest --junitxml=junit.xml
python scripts/run_phase_04.py --junit-xml junit.xml
rm junit.xml
```
