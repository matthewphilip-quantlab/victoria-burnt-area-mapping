# Phase 6/9 — Per-pixel ML model

**DS purpose:** Test whether a per-pixel model that sees all bands beats the dNBR baseline on fires it has never seen, using the same folds, pixels and primary score.

**Result: the primary target is met.** The model scores a **mean per-fire validation IoU of 0.933** against 0.823 for the baseline, and has the higher IoU on **40 of 45 fires**.

| Success target (PRD) | Target | Result | Met? |
| --- | --- | --- | --- |
| Mean per-fire IoU (primary) | above 0.823 | 0.933 | **Yes** |
| Fires with a higher IoU than the baseline (primary) | at least 30 of 45 | 40 | **Yes** |
| Pooled IoU (secondary, not a pass condition) | above 0.775 | 0.897 | **Yes** |
| Mean IoU without the five traced labels | reported (baseline 0.802) | 0.925 | – |
| East Gippsland area error | within ±15% | not measured before Phase 8 | – |

Source: `reports/metrics/phase_06.json` → `success_targets`, `validation`.

The gain is large, so it was investigated before reporting. No sign of leakage or a counting error was found ([Investigation](#investigation-of-the-high-scores)). Two limits remain:

- **The largest fire scores below the average.** `2020-W202034041` holds 45% of the burnt pixels and reaches 0.863.
- **Validation is not the test.** These fires come from the same regions and seasons as the training fires. East Gippsland may be harder.

## What was done

- **Candidates (C10):** three random forests and three LightGBM settings were committed in `configs/config.yaml` (commit `1fd8f55`) before any score was computed, and not changed afterwards.
- **Training sample:** 5,000 burnt and 5,000 unburnt valid pixels per fire, 450,000 in total, with the 39 bands of `features.tif`.
- **Selection:** for each outer fold, every candidate was fitted on three of the other four folds and scored on the fourth, on a fixed sample of 20,000 valid pixels per fire. The candidate and threshold with the highest mean per-fire IoU were refitted on all four folds.
- **Scoring:** all 13,867,536 valid pixels of the held-out fires, without clean-up. The counts per fire equal those of Phase 5.
- **Time:** fold 1 took 17 minutes. All fits together took 65 minutes, under the 3-hour limit.
- **Test set:** not used. `assert_test_unlocked` and `test_lock` are unchanged.

Hectares are computed in EPSG:3577 at 0.04 ha per pixel and **cover valid pixels only**.

### Choice per fold

| Held-out fold | Candidate | Threshold | IoU on the inner fires | IoU on the held-out fires | Best random forest: candidate, threshold, held-out IoU |
| --- | --- | --- | --- | --- | --- |
| 1 | `lgbm_large` | 0.65 | 0.936 | 0.911 | `rf_leaf_100_wide`, 0.54, 0.902 |
| 2 | `lgbm_medium` | 0.63 | 0.930 | 0.947 | `rf_leaf_5`, 0.56, 0.936 |
| 3 | `lgbm_large` | 0.58 | 0.940 | 0.907 | `rf_leaf_5`, 0.53, 0.903 |
| 4 | `lgbm_medium` | 0.60 | 0.925 | 0.943 | `rf_leaf_5`, 0.50, 0.930 |
| 5 | `lgbm_medium` | 0.57 | 0.924 | 0.957 | `rf_leaf_5`, 0.52, 0.962 |

Source: `reports/phase_06/fold_selection.csv`; all candidates in `candidate_scores.csv`.

- LightGBM was chosen in every fold, so **the primary result and "best LightGBM" are the same numbers**.
- `lgbm_medium` and `lgbm_large` are nearly tied: their inner scores differ by less than 0.003 in every fold. The choice between them means little.
- No threshold is at the edge of the search range.

### Comparison with the baseline

| Measure | Model (= best LightGBM) | Best random forest | dNBR baseline | dNBR above 0.10 |
| --- | --- | --- | --- | --- |
| **Mean IoU** | **0.933** | 0.927 | 0.823 | 0.818 |
| Median IoU | 0.951 | 0.950 | 0.868 | 0.870 |
| Lowest IoU | 0.678 | 0.671 | 0.342 | 0.203 |
| Wins / ties / losses against the baseline | 40 / 0 / 5 | 42 / 0 / 3 | – | 24 / 0 / 21 |
| Mean IoU difference (95% interval) | +0.110 (0.073 to 0.152) | +0.104 (0.069 to 0.143) | – | -0.005 (-0.020 to 0.011) |
| Mean IoU without the 5 traced labels | 0.925 | 0.919 | 0.802 | 0.796 |
| Mean IoU without the 13 review fires | 0.955 | 0.951 | 0.875 | 0.877 |
| Mean IoU of the 13 review fires | 0.878 | 0.868 | 0.695 | 0.673 |
| Pooled IoU | 0.897 | 0.888 | 0.735 | 0.775 |
| Pooled area error | +0.4% | +1.2% | +23.2% | +11.5% |
| Pooled IoU without `2020-W202034041` | 0.927 | 0.917 | 0.698 | 0.738 |

Source: `reports/phase_06/comparison.csv`. Wins use unrounded IoU. The interval resamples the 36 spatial groups of C8, not pixels. It does not cover the variation from training the models again.

- **All five losses are small.** The largest is 0.020 (`2020-W202015030`); the other four are below 0.004.
- **The pooled area error of +0.4% flatters the model**, because false positives and missed pixels cancel out. Per fire the error runs from -22.9% to +20.1%, with a median size of 2.1% (`fire_metrics.csv`).

### Investigation of the high scores

Eight fires outside the traced ones score above 0.95 and gain more than 0.05. The same checks were run on all 45 fires. Source: `reports/phase_06/high_iou_check.csv`.

| Question | Finding |
| --- | --- |
| Is it a counting error? | No sign of one. The features were computed again from the Phase 3 images with separate code and scored again. The largest IoU difference is 0.0003. |
| Does the held-out fold leak into the choice or the model? | No sign of it. Fold 4 was run again after the training and selection pixels of its own fires were replaced by noise with flipped labels. The candidates, thresholds and counts were identical. |
| Do the features carry the label? | No sign of it. The chosen settings trained only on the image **before** the fire reach a mean AUC of 0.586 (0.5 is guessing), against 0.990 with all features. |
| Are fires of different folds too close? | No. The smallest distance between image boxes of different folds is 8.4 km. |
| Does the grey zone help? | Yes, as in Phase 5. With it put back, the mean IoU falls to 0.893 (baseline: 0.790). |
| Does the prediction copy the polygon? | No. It follows the visible scar where the two disagree (see the error review). |

| Fire | Baseline IoU | Model IoU | False positives | Missed pixels | Best dNBR threshold | Best single feature | AUC, image before only |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `2024-W202415099` | 0.850 | 0.996 | 977 → 53 | 1,060 → 4 | 0.869 | 0.981 | 0.51 |
| `2020-W202014018` | 0.589 | 0.994 | 93,655 → 567 | 210 → 237 | 0.650 | 0.970 | 0.69 |
| `2020-W202014015` | 0.751 | 0.991 | 6,348 → 31 | 10 → 148 | 0.844 | 0.959 | 0.88 |
| `2020-W202014017` | 0.862 | 0.990 | 11,114 → 420 | 292 → 317 | 0.884 | 0.956 | 0.70 |
| `2017-W201722031` | 0.459 | 0.985 | 38 → 284 | 11,629 → 50 | 0.838 | 0.988 | 0.52 |
| `2019-W201944040` | 0.906 | 0.974 | 26,302 → 4,706 | 3,788 → 3,067 | 0.946 | 0.959 | 0.62 |
| `2024-W202422048` | 0.687 | 0.967 | 7,265 → 93 | 0 → 436 | 0.889 | 0.946 | 0.66 |
| `2020-W202022069` | 0.867 | 0.965 | 126 → 172 | 3,251 → 711 | 0.949 | 0.952 | 0.75 |

"Best dNBR threshold" and "best single feature" are IoUs of one threshold picked with the labels of that same fire. They are not scores, only a view of how separable the classes are. In all eight fires a single feature already reaches 0.94 or more, so a high score is plausible. All eight maps were inspected, and the scar is clear in each. The baseline lost its points in two ways: farmland outside the fire that dried between the images (most fires), and scars with little dNBR change (`2017-W201722031`, `2020-W202022069`).

`2020-W202014015` has the highest AUC from the image before the fire (0.88). *Guess:* the fire burnt forest surrounded by farmland, so the vegetation alone hints at the outline.

### Feature importance

Loss of per-fire IoU when a group of features is shuffled between the pixels of a held-out fire. Mean over 45 fires and 5 shuffles. Source: `reports/phase_06/feature_importance.csv`, figure `feature_importance.png`.

| By band or index | Loss | By image | Loss |
| --- | --- | --- | --- |
| NBR | 0.401 | Change | 0.569 |
| SWIR | 0.066 | After the fire | 0.186 |
| Red edge | 0.051 | Before the fire | 0.003 |
| NDMI | 0.026 | | |
| NDVI | 0.008 | | |
| Visible | 0.005 | | |
| NIR | 0.003 | | |

- The model still leans mostly on NBR, the index behind the baseline. The gain comes from combining it with the other bands.
- **A low value does not mean a band is useless.** NBR is computed from NIR and SWIR, and change from before and after. When one group is shuffled, the others still carry much of the same information.

### Error review

Maps: `reports/figures/phase_06/errors_<fire_id>.jpg`. Large fires are thinned for display. The three groups overlap, so there are 15 maps.

**The five lowest IoUs**

| Fire | IoU | Observed | Guess at the cause |
| --- | --- | --- | --- |
| `2018-NK-261d56637df7` | 0.678 | Missed paddocks inside the outline look the same before and after. Burnt-looking strips just outside it count as false positives. More false positives lie under cloud and shadow in the south-west. | Coarse outline, plus cloud the mask missed |
| `2018-W201834088` | 0.735 | Precision 0.973, recall 0.750. Missed pixels lie in the north and along the western edge, where dNBR is near zero and the forest looks green. | Light burning under the trees, or unburnt ground inside the outline |
| `2019-W201915122` | 0.784 | Recall rises from 0.609 to 0.967. New false positives fill whole paddocks in the north and patches in the east. One green paddock inside the outline is still missed. | Bare or ploughed soil looks like burnt stubble |
| `2018-W201844056` | 0.809 | Missed pixels form one large area in the north-east that is green after the fire. False positives lie on the slope to the east. | Light burning under the canopy; the images are 60 days apart |
| `2021-W202122016` | 0.856 | The errors match the baseline's almost exactly: the scar runs past the outline on both sides, and bare patches inside it are missed. | Label error, as noted in Phase 4 |

**The five largest losses against the baseline.** These are all of the losses.

| Fire | Change | Observed | Guess at the cause |
| --- | --- | --- | --- |
| `2020-W202015030` | -0.020 | The model removes the baseline's false positives but misses more paddocks inside the outline. Those paddocks look unburnt in the image after the fire. | Unburnt islands inside the outline: a label error, not a model error |
| `2017-W201722023` | -0.004 | A few more false positives in the strip next to the north-eastern edge | Burnt ground outside the outline |
| `2024-W202444010` | -0.003 | False positives in wetland in the north-west corner | Changing water level |
| `2018-W201813035` | -0.001 | Same errors as the baseline: the scar runs past the outline | Label error, as noted in Phase 4 |
| `2021-W202122049` | -0.0001 | One pixel more. This is a traced label | – |

**The six fires of the Phase 5 error review.** All improve.

| Fire | Baseline | Model | Observed |
| --- | --- | --- | --- |
| `2017-W201722025` | 0.342 | 0.925 | The false positives in dry paddocks are almost gone. The burnt strip outside the label is still called burnt. |
| `2022-W20222243` | 0.359 | 0.878 | Most of the scar is found. Green patches inside it are missed. |
| `2024-W202415104` | 0.415 | 0.918 | False positives fall from 661,881 to 28,744 pixels. The rest are mostly whole paddocks in the south. |
| `2017-W201722031` | 0.459 | 0.985 | The bright centre with dNBR near zero is found. |
| `2020-W202014018` | 0.589 | 0.994 | The false positives in farmland are gone. |
| `2019-W201915122` | 0.596 | 0.784 | See above. |

This confirms the Phase 5 expectation that the separate bands help where dNBR fails, both for drying farmland and for grass burnt to bright soil.

### Evidence for the U-Net decision

Information only. Nothing here changes the primary score.

**A 5x5 majority filter** on the held-out predictions raises the mean IoU from 0.933 to **0.951** and the pooled IoU from 0.897 to 0.924. All 45 fires improve, by 0.054 at most. Source: `reports/phase_06/majority_filter.csv`.

**Size of the connected error patches.** Source: `reports/phase_06/error_patches.csv`.

| Patch size | Share of all error pixels | Mean share per fire | Mean IoU if these errors were fixed |
| --- | --- | --- | --- |
| below 1 ha (scattered) | 26.0% | 46.7% | 0.951 |
| 1 to 10 ha | 27.7% | 34.0% | 0.956 |
| 10 to 100 ha | 31.7% | 17.8% | 0.954 |
| 100 ha and more | 14.5% | 1.6% | 0.936 |

- In a typical fire, almost half of the errors are scattered. The simple filter already gains as much as fixing all of them would (0.951).
- In total area, 46% of the error pixels sit in patches of 10 ha or more. Four fires hold 88% of those, and `2020-W202034041` alone holds 63%.
- In the maps, many large patches are places where label and image disagree, such as unburnt paddocks inside the outline and scars past it. Others are light burning under trees, or missed cloud. This is a visual judgement on 15 maps, not a count.

**Recommendation: no-go.** Reasons:

1. The targets are met by a wide margin without spatial context.
2. The cheap part of the spatial gain comes from a 5x5 filter, without training.
3. Many of the remaining large errors seem to be label errors. A U-Net cannot fix those, and could learn to repeat them.
4. 45 fires are few for a U-Net, and one fire dominates the area.
5. It adds deep-learning libraries, a GPU step and a second model to maintain.

**The case for go:** the large patches in `2020-W202034041` are the kind of error where context could help, the test area may contain similar fires, and a U-Net comparison has portfolio value.

### Frozen model for Phase 8

The same selection on all 45 fires chose `lgbm_large` with **burnt when the probability is above 0.60**, refitted on all 45 fires. It is saved as `models/phase_06_model.txt` (8.44 MB, so it is committed). A second fit from the config gave a file with the same hash. Its selection score of 0.935 is **not a validation score**.

SHA-256: `add292f0bbbc1694e080cc0468b453e1e63e6775c89c3f5a5e3912c785619b79`

## Artefacts produced

- `src/victoria_burnt/model.py` — sampling, models, nested selection, importance, checks, evidence and figures
- `scripts/run_phase_06.py` — runs this phase
- `tests/test_phase_06.py` — tests for this phase
- `configs/config.yaml` → `model` — every C10 parameter
- `models/phase_06_model.txt` — the frozen model
- `reports/phase_06/candidate_scores.csv` — inner score and best threshold per candidate and fold
- `reports/phase_06/inner_threshold_curves.csv` — inner mean IoU at every threshold
- `reports/phase_06/fold_selection.csv` — chosen candidate and threshold per fold, for all candidates and per family
- `reports/phase_06/fire_metrics.csv` — held-out scores and hectares per fire, next to the baseline
- `reports/phase_06/comparison.csv` — the comparison above
- `reports/phase_06/threshold_counts.csv` — held-out TP, FP, FN and TN per fire at every threshold
- `reports/phase_06/feature_importance.csv` — loss per feature group, also per fold
- `reports/phase_06/high_iou_check.csv` — the investigation, for all fires
- `reports/phase_06/majority_filter.csv`, `error_patches.csv` — evidence for the U-Net decision
- `reports/figures/phase_06/` — model against baseline, feature importance, 15 error maps
- `reports/metrics/phase_06.json` — all totals and the frozen model

## Metrics

Sources are keys in `reports/metrics/phase_06.json`.

| Metric | Value | Source |
| --- | --- | --- |
| Fires scored, each once | 45 | `n_fires` |
| Valid pixels | 13,867,536 | `n_valid_pixels` |
| **Mean per-fire IoU (primary score)** | **0.9330** | `validation.mean_iou` |
| Wins, ties, losses against the baseline | 40, 0, 5 | `validation.wins`, `ties`, `losses` |
| Mean IoU difference, 95% interval | +0.1103 (0.0729 to 0.1525) | `validation.mean_iou_difference`, `difference_low`, `difference_high` |
| Median and lowest IoU | 0.9508 and 0.6780 | `validation.median_iou`, `lowest_iou` |
| Mean F1, precision, recall | 0.9638, 0.9725, 0.9570 | `validation.mean_f1`, `mean_precision`, `mean_recall` |
| Mean IoU per fold, 1 to 5 | 0.9106, 0.9472, 0.9067, 0.9433, 0.9572 | `validation.mean_iou_by_fold` |
| Mean IoU without the 5 traced labels | 0.9249 | `validation.mean_iou_without_traced` |
| Mean IoU without the 13 review fires, and of those 13 | 0.9554, 0.8777 | `validation.mean_iou_without_review`, `mean_iou_review_only` |
| Pooled IoU, F1, precision, recall | 0.8973, 0.9458, 0.9437, 0.9480 | `validation.pooled_*` |
| Pooled IoU without `2020-W202034041` | 0.9272 | `validation.pooled_iou_without_dominant` |
| Label and predicted area | 208,587.6 ha and 209,521.9 ha (+934.3 ha, +0.4%) | `validation.pooled_*` |
| Median absolute area error per fire | 2.1% | `validation.median_abs_difference_pct` |
| Mean IoU, best random forest | 0.9266 | `comparison.best_random_forest.mean_iou` |
| Mean IoU with the 5x5 filter, **not the primary score** | 0.9506 | `unet_evidence.majority_filter.mean_iou` |
| Fold 4 repeated with scrambled held-out fires | same choices and counts | `repeat_check` |
| Frozen model rebuilt | same hash | `rebuild_check` |
| Tests | 193 passed, 0 failed, 0 skipped | `pytest` |

### Scores per fire

Held-out fold, lowest IoU first. Source: `reports/phase_06/fire_metrics.csv`.

| Fire ID | Fold | IoU | F1 | Precision | Recall | Label ha | Predicted ha | Difference ha | Difference % | Baseline IoU | Baseline difference ha | IoU gain |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `2018-NK-261d56637df7` | 3 | 0.678 | 0.808 | 0.809 | 0.808 | 3,165.5 | 3,162.0 | -3.5 | -0.1 | 0.646 | -248.1 | +0.0324 |
| `2018-W201834088` | 1 | 0.735 | 0.847 | 0.973 | 0.750 | 361.5 | 278.6 | -82.9 | -22.9 | 0.627 | -134.7 | +0.1078 |
| `2019-W201915122` | 5 | 0.784 | 0.879 | 0.805 | 0.967 | 1,457.5 | 1,749.9 | +292.4 | +20.1 | 0.596 | -538.3 | +0.1878 |
| `2018-W201844056` | 2 | 0.809 | 0.895 | 0.944 | 0.850 | 8,211.8 | 7,395.6 | -816.2 | -9.9 | 0.760 | -736.1 | +0.0498 |
| `2021-W202122016` | 4 | 0.856 | 0.922 | 0.908 | 0.937 | 617.7 | 637.0 | +19.4 | +3.1 | 0.853 | +19.4 | +0.0031 |
| `2020-W202034041` | 1 | 0.863 | 0.926 | 0.918 | 0.935 | 94,064.4 | 95,840.8 | +1,776.4 | +1.9 | 0.786 | +15,578.2 | +0.0765 |
| `2022-W20222243` | 4 | 0.878 | 0.935 | 0.986 | 0.890 | 428.0 | 386.3 | -41.7 | -9.7 | 0.359 | -254.0 | +0.5196 |
| `2020-W202015030` | 3 | 0.882 | 0.937 | 0.996 | 0.885 | 2,593.3 | 2,305.2 | -288.2 | -11.1 | 0.902 | -156.1 | -0.0202 |
| `2020-W202034020` | 1 | 0.884 | 0.938 | 0.994 | 0.888 | 545.5 | 487.2 | -58.3 | -10.7 | 0.868 | -52.6 | +0.0153 |
| `2020-NK-8ae643b0d1db` | 3 | 0.894 | 0.944 | 0.966 | 0.923 | 827.6 | 791.5 | -36.1 | -4.4 | 0.892 | +9.5 | +0.0019 |
| `2019-W201947126` | 1 | 0.896 | 0.945 | 0.975 | 0.917 | 1,697.7 | 1,597.7 | -100.0 | -5.9 | 0.781 | +204.0 | +0.1144 |
| `2019-W201953051` | 2 | 0.898 | 0.946 | 0.932 | 0.961 | 1,897.5 | 1,955.2 | +57.8 | +3.0 | 0.784 | -303.0 | +0.1136 |
| `2018-W201837050` | 1 | 0.915 | 0.955 | 0.994 | 0.920 | 600.4 | 555.6 | -44.8 | -7.5 | 0.752 | +190.9 | +0.1624 |
| `2023-W202338047` | 2 | 0.917 | 0.957 | 1.000 | 0.918 | 919.0 | 843.3 | -75.7 | -8.2 | 0.893 | -78.4 | +0.0248 |
| `2024-W202415104` | 3 | 0.918 | 0.957 | 0.945 | 0.970 | 20,204.9 | 20,746.1 | +541.2 | +2.7 | 0.415 | +25,657.7 | +0.5023 |
| `2024-W202413021` | 3 | 0.920 | 0.959 | 0.998 | 0.922 | 1,983.0 | 1,833.7 | -149.3 | -7.5 | 0.867 | +41.6 | +0.0531 |
| `2017-W201722025` | 4 | 0.925 | 0.961 | 0.950 | 0.972 | 1,030.7 | 1,054.7 | +24.0 | +2.3 | 0.342 | +1,961.6 | +0.5823 |
| `2021-W202113008` | 4 | 0.939 | 0.969 | 0.952 | 0.986 | 2,239.6 | 2,318.5 | +78.8 | +3.5 | 0.853 | +326.2 | +0.0858 |
| `2022-W20221315` | 1 | 0.940 | 0.969 | 0.993 | 0.946 | 6,388.4 | 6,082.9 | -305.5 | -4.8 | 0.771 | +1,641.8 | +0.1685 |
| `2020-W202015031` | 5 | 0.941 | 0.970 | 0.961 | 0.979 | 521.0 | 530.8 | +9.8 | +1.9 | 0.941 | +20.7 | +0.0003 |
| `2019-W201947086` | 5 | 0.944 | 0.971 | 0.983 | 0.959 | 5,504.0 | 5,372.0 | -131.9 | -2.4 | 0.899 | -245.4 | +0.0443 |
| `2019-W201944079` | 3 | 0.948 | 0.973 | 0.956 | 0.990 | 8,284.1 | 8,579.4 | +295.2 | +3.6 | 0.932 | +417.3 | +0.0156 |
| `2017-W201744035` | 4 | 0.951 | 0.975 | 0.978 | 0.971 | 2,337.8 | 2,321.2 | -16.6 | -0.7 | 0.909 | -196.7 | +0.0416 |
| `2018-W201813035` | 3 | 0.956 | 0.978 | 0.960 | 0.996 | 508.2 | 527.4 | +19.2 | +3.8 | 0.957 | +18.7 | -0.0006 |
| `2021-W202113009` | 4 | 0.965 | 0.982 | 0.997 | 0.968 | 1,855.3 | 1,800.5 | -54.8 | -3.0 | 0.925 | +63.9 | +0.0404 |
| `2020-W202022069` | 2 | 0.965 | 0.982 | 0.993 | 0.972 | 1,010.8 | 989.2 | -21.6 | -2.1 | 0.867 | -125.0 | +0.0983 |
| `2024-W202422048` | 2 | 0.967 | 0.983 | 0.994 | 0.973 | 637.9 | 624.2 | -13.7 | -2.2 | 0.687 | +290.6 | +0.2800 |
| `2019-W201944040` | 3 | 0.974 | 0.987 | 0.984 | 0.990 | 11,770.5 | 11,836.1 | +65.6 | +0.6 | 0.906 | +900.6 | +0.0679 |
| `2017-W201722023` | 5 | 0.980 | 0.990 | 0.980 | 0.999 | 340.4 | 347.1 | +6.7 | +2.0 | 0.983 | +4.4 | -0.0038 |
| `2024-W202444010` | 1 | 0.982 | 0.991 | 0.988 | 0.994 | 3,205.6 | 3,225.6 | +19.9 | +0.6 | 0.985 | +23.7 | -0.0029 |
| `2020-W202022070` | 2 | 0.984 | 0.992 | 0.994 | 0.990 | 460.5 | 458.8 | -1.7 | -0.4 | 0.976 | +3.5 | +0.0075 |
| `2017-W201722031` | 5 | 0.985 | 0.992 | 0.987 | 0.998 | 861.2 | 870.5 | +9.4 | +1.1 | 0.459 | -463.6 | +0.5257 |
| `2022-W20222249` | 4 | 0.986 | 0.993 | 1.000 | 0.986 | 667.5 | 657.9 | -9.6 | -1.4 | 0.984 | -10.9 | +0.0020 |
| `2024-W202413020` | 2 | 0.989 | 0.994 | 0.999 | 0.990 | 3,719.7 | 3,687.2 | -32.5 | -0.9 | 0.947 | +84.6 | +0.0414 |
| `2020-W202014017` | 5 | 0.990 | 0.995 | 0.994 | 0.996 | 2,858.3 | 2,862.4 | +4.1 | +0.1 | 0.862 | +432.9 | +0.1279 |
| `2018-W201834066` | 3 | 0.990 | 0.995 | 0.999 | 0.991 | 611.3 | 606.5 | -4.8 | -0.8 | 0.942 | +25.2 | +0.0486 |
| `2020-W202014015` | 1 | 0.991 | 0.995 | 0.998 | 0.992 | 767.9 | 763.2 | -4.7 | -0.6 | 0.751 | +253.5 | +0.2396 |
| `2024-W202422032` | 1 | 0.992 | 0.996 | 0.992 | 1.000 | 350.5 | 353.3 | +2.8 | +0.8 | 0.947 | +19.7 | +0.0451 |
| `2020-W202013018` | 5 | 0.993 | 0.997 | 0.999 | 0.994 | 1,309.0 | 1,303.4 | -5.6 | -0.4 | 0.984 | -18.0 | +0.0088 |
| `2020-W202014018` | 4 | 0.994 | 0.997 | 0.996 | 0.998 | 5,379.5 | 5,392.7 | +13.2 | +0.2 | 0.589 | +3,737.8 | +0.4055 |
| `2024-W202415099` | 4 | 0.996 | 0.998 | 0.996 | 1.000 | 503.8 | 505.8 | +2.0 | +0.4 | 0.850 | -3.3 | +0.1456 |
| `2018-W201822052` | 2 | 0.996 | 0.998 | 0.998 | 0.998 | 4,399.9 | 4,395.9 | -4.0 | -0.1 | 0.995 | -21.8 | +0.0009 |
| `2018-W201822037` | 5 | 1.000 | 1.000 | 1.000 | 1.000 | 514.2 | 514.0 | -0.2 | -0.0 | 0.999 | -0.3 | +0.0002 |
| `2019-W201922051` | 2 | 1.000 | 1.000 | 1.000 | 1.000 | 382.2 | 382.0 | -0.1 | -0.0 | 0.999 | -0.4 | +0.0008 |
| `2021-W202122049` | 5 | 1.000 | 1.000 | 1.000 | 1.000 | 592.8 | 593.0 | +0.1 | +0.0 | 1.000 | +0.1 | -0.0001 |

## Deviations from PRD

None. Where C10 leaves room, these readings were used:

1. **Inner selection** is a four-fold cross-validation over the other four Phase 4 folds, so spatial groups stay together there too.
2. **Ties** take the first candidate in the config, then the lowest threshold. No tie decided a primary choice. For the frozen model, 0.59 and 0.60 look equal in `inner_threshold_curves.csv`, which has six decimals. Unrounded, 0.60 is higher by 0.0000003, so the two are equivalent in practice.
3. **Pixels in the majority filter:** only valid pixels vote, and a draw keeps the pixel's own value.

Also changed: `scipy` and `joblib` are now named in `environment.yml`, because the code imports them directly. Both were already in the lock file at the same versions, so the environment is the same. `load_fires()` moved from `scripts/run_phase_05.py` to `dataset.py`. The Phase 5 script was run again and gave identical tables and figures.

Added beyond the task list: `inner_threshold_curves.csv`, `high_iou_check.csv`, `majority_filter.csv` and `error_patches.csv`.

## Open issues

- **For Philip to decide: U-Net go or no-go.** The recommendation is no-go.
- **For Philip to decide: the 5x5 filter.** If it should be part of the Phase 8 method, it has to be fixed in the PRD before the test set is opened. Phase 8 would then report both versions. It was tried once, at the size named in the task, and not tuned.
- **The strongest settings are the most flexible ones.** A larger model might score higher still. No candidate was added, as C10 requires.
- **The test may be harder.** `2020-W202034041` (0.863) is below the mean, and light burning under trees is a common miss.
- **Labels limit the score.** Several of the remaining errors look like label errors. Labels were not changed.
- **The causes in the error review are guesses.** No land cover data was used to test them.

## How to reproduce

The `run` step takes about an hour. It keeps every fit in `data/interim/phase_06`, so an interrupted run continues where it stopped. Run the steps in this order, because `run` writes a new `phase_06.json`.

```bash
conda activate victoria-burnt
python scripts/run_phase_06.py --step run
python scripts/run_phase_06.py --step evidence
python scripts/run_phase_06.py --step check
python scripts/run_phase_06.py --step repeat --fold 4
python scripts/run_phase_06.py --step rebuild
python -m pytest --junitxml=junit.xml
python scripts/run_phase_06.py --junit-xml junit.xml
rm junit.xml
```
