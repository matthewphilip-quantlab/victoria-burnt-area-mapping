# Phase 5/9 — dNBR baseline

**DS purpose:** Record an honest, simple benchmark before any machine learning, so that Phase 6 has a fixed number to beat on the same folds, pixels and primary score.

**Result:** the baseline scores a **mean per-fire validation IoU of 0.823** (median 0.868, lowest 0.342) over 45 fires, each scored once on its held-out fold. The chosen thresholds are 0.07 or 0.08. The final threshold, **dNBR above 0.07**, is frozen for Phase 8. Two things limit how good this looks:

- **Tuning adds almost nothing.** The untuned reference of 0.10 scores 0.818, wins on more fires (24 against 21, no tie on unrounded IoU) and is better on pooled pixels (IoU 0.775 against 0.735).
- **Five labels were traced from a 10 m satellite raster**, so they are not independent of the imagery. They include all four scores above 0.99. Without these five fires the mean is 0.802.

## What was done

- **Counts:** TP, FP, FN and TN were counted once per fire at each of 101 thresholds, over valid pixels only (label 0 or 1). Every threshold and score comes from these counts, and they equal the Phase 4 valid pixels for every fire.
- **Validation (C9):** each fold was scored with the threshold that gave the highest mean per-fire IoU on the other four folds.
- **References:** dNBR above 0.10, dNBR above 0.27 and "everything burnt" were scored on the same pixels, without tuning.
- **High scores:** ten fires score above 0.95. All were investigated before reporting.
- **Error review:** maps of the five lowest fires and the three low-dNBR fires were inspected. Two fires are in both groups, so there are six maps.
- **Test set:** not used. `assert_test_unlocked` and `test_lock` are unchanged, and labels were read only through `load_labels()`, which removes test fires.

Hectares are computed in EPSG:3577 at 0.04 ha per pixel and **cover valid pixels only**, so they are smaller than the official fire areas.

### Threshold per fold

| Held-out fold | Threshold | Mean IoU, tuning fires | Mean IoU, held-out fires |
| --- | --- | --- | --- |
| 1 | 0.07 | 0.833 | 0.808 |
| 2 | 0.08 | 0.814 | 0.879 |
| 3 | 0.07 | 0.827 | 0.829 |
| 4 | 0.08 | 0.849 | 0.740 |
| 5 | 0.08 | 0.820 | 0.858 |

Source: `reports/phase_05/fold_thresholds.csv`. The thresholds differ by one step (0.01), so the choice is stable. No threshold is near the edge of the search range. Fold scores differ much more (0.740 to 0.879): fold 4 holds three of the five lowest fires.

### Baseline against the references

| Rule | Mean IoU | Median | Lowest | Mean without 13 review fires | Pooled IoU | Pooled IoU without `2020-W202034041` | Pooled area error |
| --- | --- | --- | --- | --- | --- | --- | --- |
| **dNBR baseline, held-out** | **0.823** | 0.868 | 0.342 | 0.875 | 0.735 | 0.698 | +23.2% |
| dNBR above 0.10 | 0.818 | 0.870 | 0.203 | 0.877 | 0.775 | 0.738 | +11.5% |
| dNBR above 0.27 | 0.530 | 0.558 | 0.000 | 0.585 | 0.640 | 0.648 | -33.0% |
| Everything burnt | 0.420 | 0.440 | 0.135 | 0.433 | 0.376 | 0.354 | +165.9% |

Source: `reports/metrics/phase_05.json` → `validation`, `references`; per fire in `reports/phase_05/reference_metrics.csv`. Leaving fires out of an average did not retune anything.

- The mean per-fire score and the pooled score disagree on which rule is better. The low threshold helps fires with a weak signal, but adds false positives in large fires: `2024-W202415104` and `2020-W202034041` together hold 78% of all false positive pixels (`fire_metrics.csv`).
- The baseline beats "everything burnt" on 44 fires. The exception is `2022-W20222243`.

**Source of 0.10 and 0.27.** Key, C.H. and Benson, N.C. (2006), *Landscape Assessment (LA)*, in FIREMON, USDA Forest Service Gen. Tech. Rep. RMRS-GTR-164-CD, table LA-2, page LA-38. Low severity starts at +100 and moderate-low severity at +270, with dNBR multiplied by 1,000. This was checked in [a copy of the chapter](https://gsp.humboldt.edu/olm/Courses/GSP_216/labs/rmrs_gtr164_13_land_assess.pdf). The table calls these example ranges, dependent on the image pair, and they were set for severity in Landsat images, not for mapping burnt area with Sentinel-2.

### Scores above 0.95

Source: `reports/phase_05/high_iou_check.csv`, which holds the same checks for all 45 fires.

| Question | Finding |
| --- | --- |
| Is it a bug? | No sign of one. A second count from the Phase 3 images, without `features.tif` or the main counting code, gives the same IoU for all 45 fires. |
| Is the label independent of the imagery? | **Not for five fires.** In `2021-W202122049`, `2018-W201822037`, `2019-W201922051`, `2018-W201822052` and `2024-W202422032`, 96.5% to 100% of the label edges are whole multiples of 10 m. In every other fire it is 34% or less. Fire History records all five as mapped from satellite images. |
| Does the grey zone help? | Yes, in 41 of the 45 fires. With the grey zone put back, the mean IoU falls from 0.823 to 0.790. The ten high fires stay between 0.87 and 0.97. |
| Do the other masks help? | Possibly in two fires. In `2024-W202444010` and `2020-W202022070` 35% to 36% of the box is ignored for reasons other than the grey zone. |
| Are the classes really separate? | In nine of the ten, the lowest 1% of burnt dNBR lies above the highest 1% of unburnt dNBR. The exception is `2018-W201813035`, whose scar runs past the label. |

The scores are therefore computed correctly, but four of the ten partly measure agreement with another satellite product. That the raster was Sentinel-2 is a guess based on its 10 m bands; the source does not name it. More labels were drawn from satellite images by hand, so some dependence may remain in other fires.

### Error review

Maps: `reports/figures/phase_05/errors_<fire_id>.jpg`. dNBR medians: `reports/phase_04/dnbr_medians.csv`.

**Group 1: unburnt land called burnt**

| Fire | IoU | Observed | Guess at the cause |
| --- | --- | --- | --- |
| `2017-W201722025` | 0.342 | Recall 0.995, precision 0.343. False positives fill most paddocks, with sharp changes at fence lines. Median unburnt dNBR is 0.113, above the threshold. The scar itself is clearly stronger. A small part is the burnt strip outside the label found in Phase 4. | Crops drying or being harvested between 25 December and 11 January |
| `2024-W202415104` | 0.415 | Recall 0.960, precision 0.423. False positives cover farmland south and north-east of the fire, while forest outside the label is mostly correct. Missed pixels are clustered in the eastern forest, which is still green after the fire. | Grass drying over the 40 days between images; light burning under the tree canopy in the east |
| `2020-W202014018` | 0.589 | Recall 0.998, precision 0.589. False positives fill the bright green farmland north and west, and forest strips along the south-western edge. The large forest blocks outside are correct. | Pasture drying in early summer |

**Group 2: burnt land missed**

| Fire | IoU | Observed | Guess at the cause |
| --- | --- | --- | --- |
| `2022-W20222243` | 0.359 | Precision 0.914, recall 0.371. The scar is visible in the false-colour image, but median burnt dNBR is only 0.069. The false positives in the south-east lie where the pre-fire image has unmasked cloud shadow. | Sparse vegetation before the fire, so little NBR to lose |
| `2017-W201722031` | 0.459 | Precision 0.996, recall 0.460. The scar is bright and sharp in the false-colour image and matches the label, yet its brightest centre has dNBR near zero. Median burnt dNBR is 0.075. | Dry grass burnt down to bright soil: both bands rise together, so their ratio hardly changes |
| `2019-W201915122` | 0.596 | Precision 0.966, recall 0.609. Most missed pixels are pale paddocks in the east. One green paddock inside the label looks the same before and after. The paddock on the northern edge is a false positive. | Dry grass or stubble burnt to bright soil. The green paddock probably did not burn, which would be a label error |

The two groups pull in opposite directions: a higher threshold helps the first and hurts the second. **No single dNBR threshold can fix both.** The scars of group 2 are visible in the separate bands, so a model that sees the bands and not only dNBR has room to improve there. That is an expectation, not a result.

## Artefacts produced

- `src/victoria_burnt/baseline.py` — counts, metrics, the C9 protocol, the high-score check and the figures
- `scripts/run_phase_05.py` — runs this phase
- `tests/test_phase_05.py` — tests for this phase
- `configs/config.yaml` → `baseline` — every C9 parameter
- `reports/phase_05/fire_metrics.csv` — held-out counts, scores and hectares per fire
- `reports/phase_05/fold_thresholds.csv` — threshold per fold
- `reports/phase_05/threshold_curve.csv` — mean IoU of the tuning fires at every threshold
- `reports/phase_05/reference_metrics.csv` — the three references per fire
- `reports/phase_05/threshold_counts.csv` — TP, FP, FN and TN per fire at every threshold
- `reports/phase_05/high_iou_check.csv` — the checks behind the high scores
- `reports/figures/phase_05/` — threshold curve, IoU per fire, six error maps
- `reports/metrics/phase_05.json` — all totals and the frozen baseline

## Metrics

Sources are keys in `reports/metrics/phase_05.json`.

| Metric | Value | Source |
| --- | --- | --- |
| Fires scored, each once | 45 | `validation.n_fires` |
| Valid pixels | 13,867,536 | `n_valid_pixels` |
| Thresholds per fold | 0.07 to 0.08, standard deviation 0.0055 | `fold_thresholds` |
| **Mean per-fire IoU (primary score)** | **0.8227** | `validation.mean_iou` |
| Median per-fire IoU | 0.8683 | `validation.median_iou` |
| Lowest per-fire IoU | 0.3424, `2017-W201722025` | `validation.lowest_iou` |
| Mean F1, precision, recall | 0.8911, 0.8975, 0.9171 | `validation.mean_f1`, `mean_precision`, `mean_recall` |
| Mean IoU per fold, 1 to 5 | 0.8076, 0.8786, 0.8288, 0.7404, 0.8582 | `validation.mean_iou_by_fold` |
| Mean IoU without the 13 review fires | 0.8748 | `validation.mean_iou_without_review_fires` |
| Mean IoU of the 13 review fires | 0.6946 | `validation.mean_iou_review_fires_only` |
| Mean IoU without the 5 traced labels | 0.8021 | `high_iou_check.mean_iou_without_traced_fires` |
| Pooled IoU, F1, precision, recall | 0.7354, 0.8475, 0.7678, 0.9457 | `validation.pooled` |
| Pooled IoU without `2020-W202034041` | 0.6980 | `validation.pooled_without_dominant_fire` |
| Label and predicted area | 208,587.6 ha and 256,928.7 ha (+48,341.1 ha, +23.2%) | `validation.pooled` |
| Median absolute area error per fire | 7.7% | `validation.median_abs_difference_pct` |
| **Frozen threshold for Phase 8** | **dNBR above 0.07** | `frozen_baseline_for_phase_8.threshold` |
| Mean IoU of that threshold on its own tuning fires, **not a validation score** | 0.8276 | `frozen_baseline_for_phase_8.tuning_mean_iou` |
| Tests | 164 passed, 0 failed, 0 skipped | `pytest` |

### Scores per fire

Held-out fold, lowest IoU first. Source: `reports/phase_05/fire_metrics.csv`.

| Fire ID | Fold | IoU | F1 | Precision | Recall | Label ha | Predicted ha | Difference ha | Difference % |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `2017-W201722025` | 4 | 0.342 | 0.510 | 0.343 | 0.996 | 1,030.7 | 2,992.2 | +1,961.6 | +190.3 |
| `2022-W20222243` | 4 | 0.359 | 0.528 | 0.914 | 0.371 | 428.0 | 174.0 | -254.0 | -59.3 |
| `2024-W202415104` | 3 | 0.415 | 0.587 | 0.423 | 0.960 | 20,204.9 | 45,862.6 | +25,657.7 | +127.0 |
| `2017-W201722031` | 5 | 0.459 | 0.629 | 0.996 | 0.460 | 861.2 | 397.5 | -463.6 | -53.8 |
| `2020-W202014018` | 4 | 0.589 | 0.741 | 0.589 | 0.998 | 5,379.5 | 9,117.3 | +3,737.8 | +69.5 |
| `2019-W201915122` | 5 | 0.596 | 0.747 | 0.966 | 0.609 | 1,457.5 | 919.2 | -538.3 | -36.9 |
| `2018-W201834088` | 1 | 0.627 | 0.771 | 1.000 | 0.627 | 361.5 | 226.8 | -134.7 | -37.3 |
| `2018-NK-261d56637df7` | 3 | 0.646 | 0.785 | 0.818 | 0.754 | 3,165.5 | 2,917.4 | -248.1 | -7.8 |
| `2024-W202422048` | 2 | 0.687 | 0.815 | 0.687 | 1.000 | 637.9 | 928.5 | +290.6 | +45.6 |
| `2020-W202014015` | 1 | 0.751 | 0.858 | 0.751 | 1.000 | 767.9 | 1,021.4 | +253.5 | +33.0 |
| `2018-W201837050` | 1 | 0.752 | 0.859 | 0.755 | 0.995 | 600.4 | 791.3 | +190.9 | +31.8 |
| `2018-W201844056` | 2 | 0.760 | 0.863 | 0.906 | 0.825 | 8,211.8 | 7,475.6 | -736.1 | -9.0 |
| `2022-W20221315` | 1 | 0.771 | 0.871 | 0.782 | 0.983 | 6,388.4 | 8,030.2 | +1,641.8 | +25.7 |
| `2019-W201947126` | 1 | 0.781 | 0.877 | 0.830 | 0.930 | 1,697.7 | 1,901.6 | +204.0 | +12.0 |
| `2019-W201953051` | 2 | 0.784 | 0.879 | 0.963 | 0.809 | 1,897.5 | 1,594.4 | -303.0 | -16.0 |
| `2020-W202034041` | 1 | 0.786 | 0.880 | 0.818 | 0.953 | 94,064.4 | 109,642.6 | +15,578.2 | +16.6 |
| `2024-W202415099` | 4 | 0.850 | 0.919 | 0.922 | 0.916 | 503.8 | 500.5 | -3.3 | -0.7 |
| `2021-W202122016` | 4 | 0.853 | 0.921 | 0.907 | 0.935 | 617.7 | 637.1 | +19.4 | +3.1 |
| `2021-W202113008` | 4 | 0.853 | 0.921 | 0.862 | 0.988 | 2,239.6 | 2,565.9 | +326.2 | +14.6 |
| `2020-W202014017` | 5 | 0.862 | 0.926 | 0.865 | 0.996 | 2,858.3 | 3,291.2 | +432.9 | +15.1 |
| `2020-W202022069` | 2 | 0.867 | 0.929 | 0.994 | 0.871 | 1,010.8 | 885.8 | -125.0 | -12.4 |
| `2024-W202413021` | 3 | 0.867 | 0.929 | 0.919 | 0.939 | 1,983.0 | 2,024.5 | +41.6 | +2.1 |
| `2020-W202034020` | 1 | 0.868 | 0.929 | 0.979 | 0.885 | 545.5 | 493.0 | -52.6 | -9.6 |
| `2020-NK-8ae643b0d1db` | 3 | 0.892 | 0.943 | 0.938 | 0.948 | 827.6 | 837.0 | +9.5 | +1.1 |
| `2023-W202338047` | 2 | 0.893 | 0.943 | 0.987 | 0.903 | 919.0 | 840.6 | -78.4 | -8.5 |
| `2019-W201947086` | 5 | 0.899 | 0.947 | 0.969 | 0.926 | 5,504.0 | 5,258.5 | -245.4 | -4.5 |
| `2020-W202015030` | 3 | 0.902 | 0.949 | 0.979 | 0.920 | 2,593.3 | 2,437.2 | -156.1 | -6.0 |
| `2019-W201944040` | 3 | 0.906 | 0.951 | 0.917 | 0.987 | 11,770.5 | 12,671.1 | +900.6 | +7.7 |
| `2017-W201744035` | 4 | 0.909 | 0.952 | 0.996 | 0.912 | 2,337.8 | 2,141.2 | -196.7 | -8.4 |
| `2021-W202113009` | 4 | 0.925 | 0.961 | 0.945 | 0.978 | 1,855.3 | 1,919.2 | +63.9 | +3.4 |
| `2019-W201944079` | 3 | 0.932 | 0.965 | 0.942 | 0.989 | 8,284.1 | 8,701.4 | +417.3 | +5.0 |
| `2020-W202015031` | 5 | 0.941 | 0.970 | 0.951 | 0.989 | 521.0 | 541.6 | +20.7 | +4.0 |
| `2018-W201834066` | 3 | 0.942 | 0.970 | 0.951 | 0.990 | 611.3 | 636.5 | +25.2 | +4.1 |
| `2024-W202422032` | 1 | 0.947 | 0.973 | 0.947 | 1.000 | 350.5 | 370.2 | +19.7 | +5.6 |
| `2024-W202413020` | 2 | 0.947 | 0.973 | 0.962 | 0.984 | 3,719.7 | 3,804.3 | +84.6 | +2.3 |
| `2018-W201813035` | 3 | 0.957 | 0.978 | 0.961 | 0.996 | 508.2 | 526.9 | +18.7 | +3.7 |
| `2020-W202022070` | 2 | 0.976 | 0.988 | 0.984 | 0.992 | 460.5 | 464.0 | +3.5 | +0.8 |
| `2017-W201722023` | 5 | 0.983 | 0.992 | 0.985 | 0.998 | 340.4 | 344.8 | +4.4 | +1.3 |
| `2022-W20222249` | 4 | 0.984 | 0.992 | 1.000 | 0.984 | 667.5 | 656.6 | -10.9 | -1.6 |
| `2020-W202013018` | 5 | 0.984 | 0.992 | 0.999 | 0.985 | 1,309.0 | 1,291.1 | -18.0 | -1.4 |
| `2024-W202444010` | 1 | 0.985 | 0.992 | 0.989 | 0.996 | 3,205.6 | 3,229.4 | +23.7 | +0.7 |
| `2018-W201822052` | 2 | 0.995 | 0.998 | 1.000 | 0.995 | 4,399.9 | 4,378.1 | -21.8 | -0.5 |
| `2019-W201922051` | 2 | 0.999 | 0.999 | 1.000 | 0.999 | 382.2 | 381.7 | -0.4 | -0.1 |
| `2018-W201822037` | 5 | 0.999 | 1.000 | 1.000 | 0.999 | 514.2 | 513.9 | -0.3 | -0.1 |
| `2021-W202122049` | 5 | 1.000 | 1.000 | 1.000 | 1.000 | 592.8 | 592.9 | +0.1 | +0.0 |

## Deviations from PRD

None. Added beyond the task list: `threshold_counts.csv`, so that every threshold and score can be recomputed without the imagery, and `high_iou_check.csv`.

## Proposed changes to the PRD success targets

**Decision (Philip, 2026-12-24): 1, 3 and 4 accepted. 2 accepted as a secondary target, not a pass condition**, because one fire holds 45% of the burnt pixels. Phase 8 also reports dNBR above 0.10 next to the frozen 0.07. Applied in `PRD.md` (success metrics, C9).

1. **Accepted. Put a number on "beats the baseline".** Proposed: the mean per-fire validation IoU is above 0.823, **and** the model is better on at least 30 of the 45 fires. The gap between the tuned baseline and the untuned 0.10 is only 0.005, so a small gain in the mean alone proves little. If two rules were equally good, 30 or more wins out of 45 for either one would happen by chance about 4% of the time (two-sided sign test, which treats fires as independent).
2. **Accepted as a secondary target. Add a pooled condition.** Proposed: pooled validation IoU above 0.775, the better of the two dNBR rules. Otherwise a model could win on small fires and still map large ones worse.
3. **Accepted. Keep ±15% for the East Gippsland area error.** The baseline misses it on pooled validation pixels (+23.2%) and dNBR above 0.10 meets it (+11.5%), so the target is demanding but realistic. Always report it with IoU, because false positives and missed pixels cancel out in an area total.
4. **Accepted. Report the mean without the five traced labels** next to the primary score in Phases 6 and 7 (baseline: 0.802).

## Open issues

- **Decided (Philip, 2026-12-24):** the four proposals above.
- **Traced labels.** The five fires stay in, because the fire list is fixed. The test labels cannot be checked for the same problem before Phase 8. The method column should be reported there.
- **The frozen threshold may not be the strongest simple rule on large fires.** It follows C9, but 0.10 is better on pooled pixels. **Decision (Philip, 2026-12-24):** Phase 8 reports 0.10 as an untuned reference next to it.
- **Some errors belong to the labels**, not the rule: scars that run past the outline and at least one paddock that looks unburnt inside it. Labels were not changed.
- **The causes in the error review are guesses.** No land cover or crop data was used to test them.

## How to reproduce

```bash
conda activate victoria-burnt
python scripts/run_phase_05.py --step baseline
python scripts/run_phase_05.py --step check
python -m pytest --junitxml=junit.xml
python scripts/run_phase_05.py --junit-xml junit.xml
rm junit.xml
```
