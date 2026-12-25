# Phase 8/9 — Final evaluation

**DS purpose:** Measure once how well the frozen model maps burnt land in a region it has never seen, and report the outcome honestly, whatever it is.

**The test target is met on the official set: mean per-fire IoU 0.894 for the model against 0.828 for the frozen baseline.** This covers five fires and only **41.7%** of the evaluated hectares.

**The largest fire tells a different story.** The Snowy Complex is not in the official score, because no image pair passed the rules. In the supplementary result with corrected dates, the baseline beats the model there: 0.865 against 0.819.

The test set was scored once, on 2026-12-25 from 08:46:31 to 08:55:07 UTC, with the rules frozen at 03:51:55 UTC ([log](phase_08/scoring_run.log)). The results were committed (`a1a8f81`) before this text was written.

## Official result

Five fires, all tier 1. Mean per-fire IoU is the official score. The other columns count each pixel once over all five fires.

| Method | Mean per-fire IoU | Pooled IoU | Precision | Recall | F1 | Area error | Hectares covered |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| **Model (official)** | 0.894 | 0.872 | 0.948 | 0.916 | 0.932 | -3.4% | 41.7% |
| Model, 5x5 filter (secondary) | 0.913 | 0.891 | 0.963 | 0.923 | 0.942 | -4.2% | 41.7% |
| dNBR baseline 0.07 | 0.828 | 0.785 | 0.824 | 0.944 | 0.880 | +14.7% | 41.7% |
| dNBR above 0.10 (untuned) | 0.835 | 0.820 | 0.878 | 0.926 | 0.901 | +5.5% | 41.7% |

| Success criterion (PRD) | Result | Met? |
| --- | --- | --- |
| Mean per-fire IoU above the frozen baseline (the test target) | 0.894 against 0.828 | **Met** |
| Area error within ±15% | -3.4% | **Met** |

- **The mean and the pooled scores agree:** the model wins on both, against the baseline and against dNBR above 0.10.
- The model has the higher IoU on 5 of 5 fires. Five fires are too few to claim statistical significance.
- **The baseline finds more of the burnt land** (recall 0.944 against 0.916). The model wins because it marks far less unburnt land as burnt (precision 0.948 against 0.824).
- The area error of -3.4% is partly a cancellation: 555,871 false positives against 933,406 missed pixels. Per fire it runs from -12.5% to -1.7%.
- The 5x5 filter scores higher (0.913). It is secondary and does not replace the official result (C11).
- All five fires are tier 1, so "tier 1 alone" gives the same numbers.

## Per fire

| Fire | Method | IoU | Precision | Recall | F1 | Label ha | Mapped ha | Area error |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 2020-W202034022 Glen Valley | Model | 0.926 | 0.980 | 0.944 | 0.961 | 508.5 | 489.9 | -3.7% |
| 2020-W202034022 Glen Valley | Model, 5x5 filter | 0.959 | 0.995 | 0.964 | 0.979 | 508.5 | 492.6 | -3.1% |
| 2020-W202034022 Glen Valley | dNBR baseline 0.07 | 0.882 | 0.987 | 0.893 | 0.937 | 508.5 | 459.8 | -9.6% |
| 2020-W202034022 Glen Valley | dNBR above 0.10 | 0.789 | 0.992 | 0.794 | 0.882 | 508.5 | 407.0 | -20.0% |
| 2020-W202036026 Walwa | Model | 0.945 | 0.992 | 0.952 | 0.972 | 107,352.3 | 103,074.8 | -4.0% |
| 2020-W202036026 Walwa | Model, 5x5 filter | 0.956 | 0.994 | 0.961 | 0.977 | 107,352.3 | 103,856.8 | -3.3% |
| 2020-W202036026 Walwa | dNBR baseline 0.07 | 0.869 | 0.887 | 0.977 | 0.930 | 107,352.3 | 118,138.5 | +10.0% |
| 2020-W202036026 Walwa | dNBR above 0.10 | 0.922 | 0.953 | 0.965 | 0.959 | 107,352.3 | 108,685.1 | +1.2% |
| 2020-W202041035 Tambo Complex | Model | 0.847 | 0.925 | 0.909 | 0.917 | 292,827.0 | 287,715.4 | -1.7% |
| 2020-W202041035 Tambo Complex | Model, 5x5 filter | 0.870 | 0.946 | 0.916 | 0.931 | 292,827.0 | 283,468.4 | -3.2% |
| 2020-W202041035 Tambo Complex | dNBR baseline 0.07 | 0.746 | 0.783 | 0.940 | 0.855 | 292,827.0 | 351,331.9 | +20.0% |
| 2020-W202041035 Tambo Complex | dNBR above 0.10 | 0.780 | 0.837 | 0.919 | 0.876 | 292,827.0 | 321,365.0 | +9.7% |
| 2020-W202041060 Shannonvale | Model | 0.852 | 0.986 | 0.863 | 0.920 | 38,773.1 | 33,915.5 | -12.5% |
| 2020-W202041060 Shannonvale | Model, 5x5 filter | 0.859 | 0.992 | 0.865 | 0.924 | 38,773.1 | 33,817.4 | -12.8% |
| 2020-W202041060 Shannonvale | dNBR baseline 0.07 | 0.812 | 0.902 | 0.891 | 0.896 | 38,773.1 | 38,276.9 | -1.3% |
| 2020-W202041060 Shannonvale | dNBR above 0.10 | 0.821 | 0.937 | 0.870 | 0.902 | 38,773.1 | 36,008.6 | -7.1% |
| 2020-W202041066 Bindi | Model | 0.902 | 0.979 | 0.920 | 0.949 | 3,312.5 | 3,115.3 | -6.0% |
| 2020-W202041066 Bindi | Model, 5x5 filter | 0.919 | 0.987 | 0.930 | 0.958 | 3,312.5 | 3,123.6 | -5.7% |
| 2020-W202041066 Bindi | dNBR baseline 0.07 | 0.830 | 0.876 | 0.941 | 0.907 | 3,312.5 | 3,557.5 | +7.4% |
| 2020-W202041066 Bindi | dNBR above 0.10 | 0.862 | 0.930 | 0.923 | 0.926 | 3,312.5 | 3,286.7 | -0.8% |

![IoU per fire](figures/phase_08/test/official/iou_per_fire.png)

## Supplementary result (C13): the Snowy Complex with corrected dates

**This result does not decide whether the test target is met.** It never replaces the official one.

The Snowy Complex alone (`2020-W202045016-C13`, 559,697.8 ha of valid burnt label):

| Method | Mean per-fire IoU | Pooled IoU | Precision | Recall | F1 | Area error |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Model | 0.819 | 0.819 | 0.980 | 0.833 | 0.900 | -15.0% |
| Model, 5x5 filter | 0.834 | 0.834 | 0.982 | 0.846 | 0.909 | -13.8% |
| dNBR baseline 0.07 | 0.865 | 0.865 | 0.943 | 0.912 | 0.927 | -3.3% |
| dNBR above 0.10 | 0.842 | 0.842 | 0.953 | 0.878 | 0.914 | -7.9% |

All six fires together, 98.8% of the evaluated hectares:

| Method | Mean per-fire IoU | Pooled IoU | Precision | Recall | F1 | Area error |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Model | 0.882 | 0.844 | 0.966 | 0.869 | 0.915 | -10.0% |
| Model, 5x5 filter | 0.899 | 0.860 | 0.974 | 0.880 | 0.925 | -9.7% |
| dNBR baseline 0.07 | 0.834 | 0.830 | 0.889 | 0.926 | 0.907 | +4.3% |
| dNBR above 0.10 | 0.836 | 0.834 | 0.920 | 0.899 | 0.909 | -2.3% |

- **On the Snowy Complex the baseline beats the model**, also after the 5x5 filter. dNBR above 0.10 beats the model too.
- The model misses 16.7% of the burnt pixels there. Its area error is -15.05%, just outside ±15%.
- With all six fires the model still leads, on the mean (0.882 against 0.834) and on the pooled IoU. **The pooled lead is small: 0.844 against 0.830**, because this one fire holds more than half of the burnt pixels.
- The area error of the six fires is -10.0% for the model and +4.3% for the baseline.

## Comparison with BurnCube

BurnCube is an **interim** product. It covers the **whole financial year** (1 July 2019 to 30 June 2020), so it can include burns outside the dates of our images. It is **not ground truth**. Every valid pixel has BurnCube data, so all methods are scored on the same pixels.

The five official fires, against the label:

| Method | Mean per-fire IoU | Pooled IoU | Precision | Recall | F1 | Area error |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Model | 0.894 | 0.872 | 0.948 | 0.916 | 0.932 | -3.4% |
| dNBR baseline 0.07 | 0.828 | 0.785 | 0.824 | 0.944 | 0.880 | +14.7% |
| BurnCube `wofsmoderate` | 0.650 | 0.681 | 0.699 | 0.964 | 0.810 | +37.9% |
| BurnCube `wofssevere` | 0.814 | 0.796 | 0.860 | 0.914 | 0.886 | +6.3% |

The Snowy Complex alone (supplementary), against the label:

| Method | Mean per-fire IoU | Pooled IoU | Precision | Recall | F1 | Area error |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Model | 0.819 | 0.819 | 0.980 | 0.833 | 0.900 | -15.0% |
| dNBR baseline 0.07 | 0.865 | 0.865 | 0.943 | 0.912 | 0.927 | -3.3% |
| BurnCube `wofsmoderate` | 0.854 | 0.854 | 0.871 | 0.979 | 0.921 | +12.4% |
| BurnCube `wofssevere` | 0.876 | 0.876 | 0.943 | 0.925 | 0.934 | -1.9% |

- On the official fires the model agrees better with the label than both BurnCube layers.
- On the Snowy Complex both BurnCube layers score higher than the model. With all six fires, `wofssevere` and the model are nearly equal on pooled IoU (0.845 and 0.844).
- With BurnCube as the reference on the five fires, the mean IoU of the model is 0.626 (`wofsmoderate`) and 0.828 (`wofssevere`). The baseline gets 0.615 and 0.766.

## Validation against test

| | Validation, 45 fires | Test, 5 fires (41.7% of the hectares) | Change |
| --- | ---: | ---: | ---: |
| Model, mean per-fire IoU | 0.933 | 0.894 | -0.039 |
| Baseline, mean per-fire IoU | 0.823 | 0.828 | +0.005 |
| Lead of the model | 0.110 | 0.067 | -0.044 |
| Model, pooled IoU | 0.897 | 0.872 | -0.025 |
| Baseline, pooled IoU | 0.735 | 0.785 | +0.050 |

The model loses some accuracy in the new region and the baseline does not. These are **possible causes, not proven ones**:

- **The labels.** The large polygons contain farmland and unburnt patches. In the official fires 86% of the missed pixels lie in the severity classes "non-woody" and "unburnt".
- **Long gaps between the images.** The Tambo pair spans 16 November to 27 February and the Snowy pair 1 November to 20 March. Vegetation can recover before the second image, and lightly burnt land may then look unburnt.
- **Light burns under a living canopy.** On the Snowy Complex the model finds 72% of the class "low canopy scorch", the baseline 92%. The training fires may hold too few such cases.
- **Few fires.** With five fires, one or two difficult ones move the mean a lot.

## Error analysis (C12)

IoU, precision and recall are pooled here. "Fires" is the number of official fires with burnt label pixels in the class. The Snowy columns are supplementary.

| Class | Valid pixels | Fires | Model IoU | Baseline IoU | Model precision | Model recall | Snowy: pixels | Snowy: model IoU | Snowy: baseline IoU |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Public land | 17,348,078 | 5 | 0.926 | 0.889 | 0.964 | 0.959 | 16,520,161 | 0.831 | 0.893 |
| Private land | 4,661,101 | 4 | 0.387 | 0.283 | 0.694 | 0.467 | 2,048,784 | 0.573 | 0.488 |
| Edge distance 40 to 100 m | 593,643 | 5 | 0.594 | 0.607 | 0.801 | 0.696 | 367,782 | 0.495 | 0.563 |
| Edge distance 100 to 500 m | 3,041,034 | 5 | 0.775 | 0.754 | 0.936 | 0.818 | 1,870,858 | 0.638 | 0.711 |
| Edge distance 500 m or more | 18,374,502 | 5 | 0.901 | 0.798 | 0.955 | 0.942 | 16,330,305 | 0.845 | 0.888 |
| Masked cloud within 500 m | 2,921,208 | 4 | 0.875 | 0.842 | 0.969 | 0.900 | 3,896,318 | 0.773 | 0.883 |
| Masked cloud beyond 500 m | 19,087,971 | 5 | 0.871 | 0.778 | 0.945 | 0.918 | 14,672,627 | 0.833 | 0.859 |
| NDVI before the fire below 0.3 | 76,151 | 4 | 0.161 | 0.164 | 0.404 | 0.210 | 101,689 | 0.386 | 0.354 |
| NDVI before the fire 0.3 to 0.6 | 7,099,262 | 5 | 0.803 | 0.643 | 0.941 | 0.846 | 1,841,687 | 0.687 | 0.654 |
| NDVI before the fire 0.6 or more | 14,833,766 | 5 | 0.893 | 0.836 | 0.950 | 0.937 | 16,625,569 | 0.827 | 0.878 |

- **Private land is the weakest large class:** IoU 0.387 against 0.926 on public land. The baseline is lower still (0.283). Land tenure is as of 2026.
- **The baseline is slightly ahead of the model in two official classes:** 40 to 100 m from the edge (0.607 against 0.594) and NDVI below 0.3 (0.164 against 0.161). The second class is small.
- Nearness to masked cloud makes little difference in the official fires. On the Snowy Complex the model's IoU drops to 0.773 near cloud.

**Recall by fire severity class.** Only recall is reported, because the classes exist inside the label only. The label includes unburnt patches inside the polygon, so low recall in "unburnt" is expected.

| Class in the severity map | Burnt label pixels | Fires | Model recall | Baseline recall | Missed by the model (share of all misses) | Snowy: pixels | Snowy: model recall | Snowy: baseline recall | Snowy: missed by the model |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| No data in the map (not a severity class) | 169,343 | 5 | 0.913 | 0.933 | 14,719 (2%) | 458,802 | 0.974 | 0.989 | 11,746 (1%) |
| non-woody | 569,884 | 3 | 0.190 | 0.488 | 461,592 (49%) | 168,036 | 0.138 | 0.626 | 144,914 (6%) |
| Unburnt (low recall expected) | 812,719 | 3 | 0.575 | 0.652 | 345,767 (37%) | 960,406 | 0.059 | 0.156 | 903,323 (39%) |
| low canopy scorch | 3,374,596 | 3 | 0.968 | 0.991 | 109,317 (12%) | 4,170,755 | 0.719 | 0.917 | 1,170,378 (50%) |
| medium canopy scorch | 790,456 | 3 | 0.998 | 1.000 | 1,611 (0%) | 1,751,828 | 0.945 | 0.999 | 96,526 (4%) |
| high canopy scorch | 3,691,124 | 3 | 1.000 | 1.000 | 388 (0%) | 4,831,631 | 0.997 | 1.000 | 13,452 (1%) |
| canopy burnt | 1,661,214 | 3 | 1.000 | 1.000 | 12 (0%) | 1,650,987 | 1.000 | 1.000 | 601 (0%) |

- Where the canopy was scorched at a medium level or more, the model finds more than 99.7% in the official fires.
- **On the Snowy Complex half of the misses are "low canopy scorch".** The map calls this land burnt, so these look like real model errors rather than label noise.
- Glen Valley and Bindi are not covered by the map. All their burnt pixels are in the "no data" row.

## What the error maps show

- **Green farmland and clearings inside the polygons** are missed in Tambo and Shannonvale. The baseline and BurnCube leave parts of the same patches out, and the images show no scar there.
- **The older scar in Bindi** is missed as one block by the model and the baseline. It was already visible before the fire, so nothing changed between the images.
- **Scattered false positives in the north of the Tambo grid.** Tambo holds 94% of the model's false positives, counted on each fire's own grid. The baseline marks much more there, farmland included.
- **The Snowy Complex** has speckled misses across the north and centre, often near cloud. Two larger patches, in the north-west and the south, are also missed by the baseline.
- **BurnCube `wofsmoderate`** marks wide areas outside the polygons on all five fires. One such block in Tambo looks like an old scar in our pre-fire image.

Figures: [Glen Valley](figures/phase_08/test/official/errors_2020-W202034022.jpg), [Walwa](figures/phase_08/test/official/errors_2020-W202036026.jpg), [Tambo](figures/phase_08/test/official/errors_2020-W202041035.jpg), [Shannonvale](figures/phase_08/test/official/errors_2020-W202041060.jpg), [Bindi](figures/phase_08/test/official/errors_2020-W202041066.jpg), [Snowy Complex](figures/phase_08/test/supplementary/2020-W202045016-C13/errors_2020-W202045016-C13.jpg), [IoU per fire with the Snowy Complex](figures/phase_08/test/supplementary/2020-W202045016-C13/iou_per_fire.png).

## Limitations

- **Five fires.** No statistical significance is claimed. Tambo alone holds 66% of the burnt pixels in the pooled scores.
- **Two large fires are not in the official score.** The Snowy Complex (665,370.2 ha): smoke before its recorded start and winter images after its end leave both composites below the 90% of C6. Hotham Heights (14,069.9 ha): two hazy images were rejected by eye, and the composite covers 86.0%.
- **The official set may flatter the model.** It scores lower on the Snowy Complex than on any official fire.
- **Label noise.** Polygons include farmland and unburnt patches, and the Bindi label counts an older scar as burnt.
- **Unmasked cloud and shadow:** about 2% of the land in the Snowy post-fire image, and about 2% of the box in Glen Valley. Both are estimates by eye.
- **Only valid pixels count.** Hectares leave out the 40 m grey zone, cloud and water, so they are not the full burnt area.
- **Order of events in Part A.** The test lock was opened before the code was committed, and rules were corrected after fire outlines, hotspot dates and cloud cover had been read. No test label or prediction existed then. C13 was written after the problem with the Snowy dates was known. At that time the five ready fires had labels, but the Snowy Complex had no image or label, and no prediction existed for any test fire.

## What was done

- The audit of Part A2 was saved, and all checks before the run passed: tests, frozen rules, both data audits, memory and disk.
- The score lock was opened in its own commit (`8a408c2`), the run finished without an error, and the lock was closed again.
- **The scores were computed again from `counts.csv`** by a separate script that uses none of the frozen functions. It compared 4,882 values and found 0 differences. Valid pixels per fire equal the dataset summaries, and no `-C13` fire is in the official counts.
- Nothing was retrained, tuned or changed.

## Artefacts produced

- `reports/metrics/phase_08.json` — headline scores and verdict
- `reports/phase_08/test/official/`, `reports/phase_08/test/supplementary/2020-W202045016-C13/` — `counts.csv` and `summary.csv`
- `reports/phase_08/scoring_run.log` — log of the single run
- `scripts/recheck_scores.py`, `reports/phase_08/recheck_{per_fire,scores}.csv` — the separate recomputation
- `reports/figures/phase_08/test/` — IoU per fire and error maps
- `docs/audit/phase_08_part_A2_audit.md` — audit of Part A2

## Metrics

| Metric | Value | Source |
| --- | --- | --- |
| Mean per-fire IoU, model and baseline | 0.8945, 0.8278 | `reports/metrics/phase_08.json` → `test.official.all` |
| Pooled IoU, model and baseline | 0.8719, 0.7855 | same |
| Area error, model | -3.41% | same → `test.verdict.area_error_pct` |
| Test target met | true | same → `test.verdict.test_target_met` |
| Fires better than the baseline | 5 of 5 | same → `test.verdict.fires_better_than_baseline` |
| Snowy Complex alone, and all six fires | tables above | same → `test.supplementary` |
| Precision, recall, F1, error classes, BurnCube | tables above | `summary.csv` in `reports/phase_08/test/official/` and `.../supplementary/2020-W202045016-C13/` |
| Scores per fire | table above | `reports/phase_08/recheck_per_fire.csv` |
| Validation scores | 0.933, 0.823 | `reports/metrics/phase_06.json` → `validation`, `comparison` |
| Share of the evaluated hectares, official and with the supplementary fire | 41.7%, 98.8% | `reports/metrics/phase_08_data.json` → `test_data`, `test_data_supplementary` |
| Tests passed with the lock closed | 252 of 252 | same → `pytest` |

## Deviations from PRD

- None in Part B. The process deviation of Part A is listed under Limitations.

## Open issues

1. The model misses lightly burnt forest on the Snowy Complex. Nothing may be changed for it in this phase.
2. The README has no test results yet. That is Phase 9.

## How to reproduce

The test set is scored once. The scoring step refuses to run while `reports/phase_08/test` exists or the lock is closed. The recomputation can be repeated at any time:

```bash
conda activate victoria-burnt
python scripts/recheck_scores.py
pytest
```

The single run was `python scripts/run_phase_08.py --step score --final-run` at commit `8a408c2`.

---

## History: Part A and Part A2 — rules, rehearsal and test data

*Written before the scoring run and kept unchanged. Sentences such as "no result exists" describe the state at that time.*

**DS purpose:** Fix every evaluation rule and test the scoring code on training-side fires first, so that the test set can be scored once, without choices made after seeing a result. This part then builds the East Gippsland test data.

**No model, baseline or BurnCube result exists for the test set.** `evaluation.scores_locked` is still true.

### What was done

- The scoring code was compared with PRD C12, corrected, rehearsed on four fires outside the Test AOI and frozen.
- 24 test fires were identified. Seven have 500 ha or more in the AOI and Victoria and are evaluated.
- **Official: five fires are ready (tier 1), two fail (tier 3).** The five hold 485,586.7 ha, which is **41.7%** of the evaluated hectares. The Snowy Complex, `2020-W202045016`, is one of the two that fail.
- **Supplementary (C13):** the Snowy Complex with corrected dates is tier 1. See "Part A2, STEP 2".
- Every image was checked by eye. 27 dates were rejected for smoke or cloud, 23 of them for the official Snowy Complex.
- With the supplementary version, the set covers 1,150,956.9 ha, which is **98.8%** of the evaluated hectares.
- Labels and features were rebuilt at 75,071 random pixels of the official set and 19,998 of the supplementary version by a second route: 0 differences in label, ignore reason and pixel owner.

#### C12 against the code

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

#### Order of events

This is stated plainly because it is a weakness of the process:

- **The test lock was opened before the code was committed.** The first freeze was at 01:47:13 UTC on 2026-12-25 and the lock was opened at 01:47:32. The commits came later.
- Philip approved C12 before the lock was opened, but the text did not reach the coder until afterwards.
- The rules were therefore corrected **after** fire outlines, hotspot dates and cloud cover had been read, and before any test label or prediction existed.
- A second correction came after the first test images had been looked at. It fixed a bug (next section) and changed no rule.

Evidence: file times and SHA-256 hashes in [first_freeze_file_times.csv](phase_08/first_freeze_file_times.csv), and the freeze files with a [note](phase_08/frozen_rules_note.md). Files changed after the first freeze, before the C12 correction: `configs/config.yaml` (lock and comment), `src/victoria_burnt/imagery.py`, `scripts/check_test_data.py` (new), `README.md`, `tests/test_config.py`, `tests/test_benchmark.py`, `tests/test_phase_03.py`. The frozen modules kept their hashes until then.

#### A bug found in the test images

On 2020-01-28 two scenes per tile overlap. The first scene's "no data" flag hid the data of the second, and the log called 0% of `2020-W202044043` clear. The true value is 83.5%.

- Fixed in `8584d73`, with a test. A pixel now has data when any scene of the date has.
- All scene statistics of the seven test fires were computed again. Apart from 2020-01-28, no value moved by more than 0.14 points.
- Phase 3 has nine dates with doubled scenes. All nine keep the same values.
- Of the 334 Phase 3 dates that span several tiles, only those among the nine were computed again. None of the 334 lies within 0.5 points below a C6 limit, so an effect of the size seen here could not change a selection.

#### Rehearsal

| Fire | Tier | Why chosen | Result |
| --- | --- | --- | --- |
| 2019-W201915122 | 1 | Plain fire | Labels equal Phase 4, baseline counts equal Phase 5, held-out model counts equal Phase 6 |
| 2020-W202014018 | 1 | Neighbouring fires in its box | The same, 0 differing label pixels |
| 2018-W201812048 | 2 | No qualifying post-fire date | Composite of ten dates; every sampled pixel has the right date and value |
| 2019-W201952027 | 3 | Composite fails C6 (88.5%) | Logged as tier 3 |

The first version differed from Phase 4 in 367 label pixels of `2020-W202014018`, because it counted the neighbours as burnt. With C12 the difference is gone. The rehearsal scores are not reported: the model was trained on these fires.

#### Test fires of 500 ha or more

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

#### `2020-W202045016`: how the end date comes about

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

#### Images rejected by eye

The state of Part A. The 23 rejected dates of the Snowy Complex are in [visual_check.csv](phase_08/visual_check.csv).

| Fire | Date | Reason |
| --- | --- | --- |
| 2020-W202041060 | pre 2019-12-24 | Dense smoke over the north-east and south-east; replaced by 2019-12-09 |
| 2020-W202044043 | post 2020-02-02 | Wide thin cloud and shadow that the mask misses |
| 2020-W202044043 | post 2020-02-07 | Haze veil over the whole image; Phase 3 rejected the same date for a neighbouring fire |
| 2020-W202044043 | post 2020-02-12 | Cloud over almost the whole image |

**The two verdicts on 2 and 7 February decide the tier of `2020-W202044043`.** With both rejected, its composite covers 86.0% of the polygon, below the 90% of C6. With them it passed. The verdicts were written before the new composite was computed and were not changed afterwards. The pass for 2020-01-18 is borderline (haze, ground visible).

#### Data sources

- **Scene lists.** The DEA STAC service was offline from 23 December 2026. The lists were read from the STAC records in DEA's public bucket. Check: for 59 fires and 1,281 scenes of Phase 3, both ways give the same scenes and data types.
- **BurnCube:** downloaded for the five ready fires; no pixel without an observation. The product has interim status and covers 1 July 2019 to 30 June 2020. Only files, grid and coverage were checked, not the values against the labels.
- **PLM25:** 90,536 records, CC BY 4.0. It shows land tenure as of 2026, not 2020.
- **Severity map:** ordered by Philip through [DataShare](https://datashare.maps.vic.gov.au/search?md=7b4e8b68-7803-5844-8b12-4edda539cb4d), on disk since 2026-12-25. See "Part A2, STEP 2".

#### Part A2, STEP 1: code for PRD C13

STEP 1 of [phase_08_part_A2.md](../docs/phase_08_part_A2.md) is finished. The rules were frozen at 03:51:55 UTC on 2026-12-25 in [frozen_rules_c13.json](phase_08/frozen_rules_c13.json) and committed in `c80b259`. No image of `2020-W202045016` had been opened or downloaded at that time. Everything above this section is the state of Part A, except the status of this fire.

- The C13 parameters (10%, 14 days, 99%) are in the config. The hotspot search now also goes backwards until a gap of more than 14 days is seen.
- A supplementary version has its own fire ID (`2020-W202045016-C13`), folders, tables and pixel ownership.
- The scoring step writes `test/official/` and `test/supplementary/<fire ID>/` in one run. Each fire is predicted once. The verdict uses the official counts only.
- A composite is made only after every date that could enter it has a written verdict. This holds for fires named with `--inspect-first` and for every supplementary version.
- **Rehearsal.** The earlier checks still equal Phases 4 to 6. The supplementary path ran on `2020-W202014018` with the 10% limit forced. Its corrected dates equal its recorded dates, and both versions gave the same counts, as they should.
- **Dry run.** `select`, `build` and `audit` also ran for both versions on the rehearsal fires, with a supplementary composite (`2018-W201812048`). Its tables went to a temporary folder and are not kept.
- **Not rehearsed on a real fire:** corrected dates that differ from the recorded ones. No rehearsal fire has them, so only unit tests cover this.

#### Part A2, STEP 2: the Snowy Complex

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

#### Handover for STEP 2 (written before it, now done)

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

### Artefacts produced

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

### Metrics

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

### Deviations from PRD

- None in the rules. The process deviation (lock opened before the commit) is described under "Order of events".
- The first build wrote the test datasets into `data/processed`, next to the training fires. A Phase 4 test caught it. They were built again in their own folder, with the same labels, and the test was not loosened. No training step ran in between.
- Edge distance classes come from a drawn buffer, so pixels within 0.64 m of a limit can fall in the neighbouring class. This touches the error analysis only.

### Open issues

1. **Part B, the single scoring run**, has not started. `evaluation.scores_locked` is still true.
2. **The official result covers 41.7% of the evaluated hectares.** This needs to stand next to every official score.
3. `2020-W202041066`: the pre-fire image already shows an older scar in the north-east of the polygon. The label counts this patch as burnt. Philip decided to keep the pair.
4. The severity map has no data for `2020-W202034022` and `2020-W202041066`. Recall by severity class leaves them out.
5. `2020-W202034022`: one cloud shadow and a few small clouds, about 2% of the box, are not masked.

### How to reproduce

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
