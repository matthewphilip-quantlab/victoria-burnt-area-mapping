# Phase 9/9 — Visualisation and documentation

**DS purpose:** Turn the finished work into something a recruiter understands in two minutes and another person can run, without changing or polishing any result.

**Result:** the interactive map is built and shows exactly the committed result: 48 of 48 pixel counts are equal. A clean clone builds, its tests pass, and the metrics of Phases 5, 6 and 8 come out the same, with a maximum difference of 0. Nothing was published.

## What was done

- **Audit and PRD.** The audit of Phase 8 Part B was saved, and C14 was added to the PRD as approved.
- **Interactive map** (FR-9). `docs/map/index.html` shows the five official fires and the Snowy Complex, marked "supplementary, corrected dates". It opens without a server.
- **README** rewritten for a reader with two minutes. Long commands moved to `docs/reproduce.md`. One-page summary in `docs/summary.md`.
- **Clean clone.** Two new environments, the tests, the score recheck, and Phases 5 and 6 again from the saved data.
- **License and publish scan.** MIT license for the code. Every commit was scanned.

## The map

**Count check (C14).** The probabilities of the scoring run were not saved, so the frozen model predicted the six fires again. TP, FP, FN and TN of the model and of the baseline were compared with the committed `counts.csv` before any overlay was written: **48 values, 0 differences**.

**Display.** One display pixel covers 22 to 55 m, and the page says so. The error classes use nearest neighbour. A majority would remove scattered errors and make the maps look better than they are. The share of any class changes by at most 0.08 percentage points.

**Position.** The finished files were read back at the corners the page uses. 100% of the scored pixels lie on the right side of the drawn outline. That check cannot see a shift below 40 m, because the grey zone hides it. A second test therefore uses the grey zone itself: on every fire it fits the outline best without any shift, and one display pixel to any side fits clearly worse. By eye, the overlays follow the coast and the state border on the base map.

**Colours.** The report colours were kept (blue, orange, green). A colour-blindness test of every pair passed: the smallest difference is 12.6 for deutan and 10.8 for tritan vision (OKLab x 100; the target is 8).

**In a browser.** All 36 combinations of fire and layer loaded without an error. The page was checked at 1280 x 800 and at 375 x 812 pixels, and opened straight from the file in headless Chrome. It needs an internet connection for Leaflet and the base map. No other browser was tested.

## Can someone else run it?

| Check in the clean clone | Result |
| --- | --- |
| Environment from `conda-osx-arm64.lock` | Built; all 296 packages equal the lock file |
| Environment from `environment.yml` | Built; the pinned packages are the same, some of their dependencies are newer |
| Tests without data, both environments | 258 passed, 7 skipped, 0 failed |
| Tests with the data present, project folder | 265 passed, 0 skipped, 0 failed |
| Phase 8: `recheck_scores.py` | 4,882 values compared, 0 differences |
| Phase 5: `baseline` and `check` again | All 6 tables identical byte for byte, maximum difference 0 |
| Phase 6: `run`, `evidence` and `check` again | All 10 tables identical byte for byte, maximum difference 0 |
| Phase 6: the final model | Same SHA-256 as the frozen model |
| Phase 6: held-out predictions | 13,867,536 values on 45 fires, maximum difference 0 |

- Phases 5 and 6 ran on copies of the saved data. The saved fits of Phase 6 were left out, so every model was fitted again. The project folder was not written to.
- In the metrics files only times differ, and entries that these steps do not write: the test counts, and `rebuild_check` and `repeat_check` of Phase 6. The steps `rebuild` and `repeat` were not run again.
- This shows the same result on the same computer. Another processor may give small differences.

**A test failed in the first clean clone.** `test_features_equal_a_second_computation_from_the_images` loaded the fires before it checked that the data exist, so it failed where it should have been skipped. The order was corrected. The comparison in the test is unchanged.

**Tests that skip without local data (7):**

| Test file | Needs | Number |
| --- | --- | ---: |
| `tests/test_labels.py` | `data/interim` | 1 |
| `tests/test_phase_04.py` | `data/interim` | 3 |
| `tests/test_phase_05.py` | `data/processed` | 1 |
| `tests/test_phase_06.py` | `data/processed` | 2 |

**Not tested:** the image download (the DEA STAC catalogue is announced as offline until 2027-01-05), the label download, the dataset build of Phase 4 in the clone, and any system other than macOS on Apple Silicon. The packages came partly from the local conda cache.

## Publish scan

Every file version and message of every commit was scanned, not only the latest state.

| Looked for | Found |
| --- | --- |
| Files over 50 MB | None. The largest is `models/phase_06_model.txt`, 8.4 MB |
| Passwords, keys, tokens | None |
| E-mail addresses in files | None, except the no-reply address quoted in this table |
| E-mail addresses in commits | Only GitHub's no-reply address of the author and `noreply@anthropic.com` |
| Home folder paths, private folder names | None |
| Order numbers | None. The name of the severity file, in one commit (`7bdd109`), is the public dataset number |
| Files in `data/` | Only the three `.gitkeep` placeholders |

The packed repo is 53 MiB. Nothing had to be removed, and the history was not changed.

## Fixes after the audit

The first review of this phase was made from the coder's report only, not from the files. The audit of the files is [docs/audit/phase_09_audit.md](../docs/audit/phase_09_audit.md). These points were fixed before publishing. No model, metric or frozen file changed.

- **Author name.** `PRD.md` and this report now say Philip Matthew. The README has an Author section.
- **Area error of the Snowy Complex.** The README table and the map showed -15.0%, which looks like the ±15% target was met. The value is -15.05%. The README table now says so, and the map shows every area error with two decimals. The screenshot was taken again.
- **Wording.** "By a hair" was removed from the README.
- **Limits of the test.** The README and `docs/reproduce.md` now say that the downloads and the dataset build of Phase 4 were not tested again in a fresh clone, and that only one Mac was tested.
- **Start page.** `docs/index.html` sends visitors of the site to the map, with a visible link in case that fails. The link is relative, because GitHub Pages serves the repo from a subfolder.
- **Map links.** The README and the summary linked to `docs/map/index.html`, which GitHub shows as code. They now link to the public address.

## Artefacts produced

- `docs/map/index.html`, `docs/map/overlays/` — the interactive map
- `docs/index.html` — start page that opens the map
- `reports/phase_09/map_count_check.csv` — the count check
- `reports/phase_09/map_overlay_check.csv` — size, class shares and position of every overlay
- `reports/figures/phase_09/map.jpg` — screenshot for the README
- `scripts/run_phase_09.py`, `scripts/map_template.html`, `src/victoria_burnt/webmap.py`, `configs/map.yaml`, `tests/test_phase_09.py` — code of the map
- `README.md`, `docs/summary.md`, `docs/reproduce.md`, `LICENSE`
- `docs/audit/phase_08_part_B_audit.md` — audit of Phase 8 Part B

## Metrics

| Metric | Value | Source |
| --- | --- | --- |
| Map counts compared, differences | 48, 0 | `reports/metrics/phase_09.json` → `map_count_check` |
| Map size | 6.9 MB | same → `map.size_mb` |
| Largest change of a class share by the reduction | 0.08 points | same → `map.largest_class_share_change_points` |
| Scored pixels on the right side of the outline | 100% | same → `map.min_scored_pixels_on_the_right_side_of_the_outline_pct` |
| Clean clone: tests and reruns | see above | same → `clean_clone` |
| Publish scan | see above | same → `publish_scan` |
| Tests passed with the lock closed | 265 of 265 | same → `pytest` |

### Where the numbers of the README, the summary and the map come from

| Number | Source |
| --- | --- |
| Mean per-fire and pooled IoU, area error of the model, filter, baseline and dNBR above 0.10; five fires; -15.05% | `reports/phase_08/recheck_scores.csv` |
| BurnCube rows of the results table | `summary.csv` in `reports/phase_08/test/official/` and `reports/phase_08/test/supplementary/2020-W202045016-C13/`, subset `burncube_data` |
| 41.7% of the evaluated hectares | `reports/metrics/phase_08_data.json` → `test_data.ready_share_pct` |
| Model ahead on five of five fires | `reports/metrics/phase_08.json` → `test.verdict.fires_better_than_baseline` |
| Private land 0.387 and 0.283, public land 0.926; "low canopy scorch" 72% and 92% | the same two `summary.csv` files, `pooled_iou` and `pooled_recall` |
| Per-fire IoU and area error on the map, scored hectares | `reports/phase_08/recheck_per_fire.csv` |
| Dates and hectares on the map; 665,370 ha | `reports/phase_08/image_pairs.csv`, `supplementary_image_pairs.csv`, `test_fires.csv` |
| Hotham Heights 14,070 ha | `reports/phase_08/test_fires.csv` |
| Most of the burning before the recorded start (66.1% of the detections) | `reports/phase_08/corrected_dates.csv` |
| 45 training fires, 232,952 ha; 14 of 59 lost, 38.5% of the area | `reports/phase_03/image_pairs.csv`, `area_lost.csv`, `reports/phase_03.md` |
| One fire holds 45% of the area | `reports/phase_03/image_pairs.csv` |
| Validation 0.933 and 0.823; 0.925 and 0.802 without the traced labels | `reports/metrics/phase_06.json` → `validation`, `comparison.dnbr_baseline` |
| Five traced labels | `reports/metrics/phase_05.json` → `high_iou_check.traced_ids` |
| Thresholds 0.07 and 0.10, 39 features, six candidates | `configs/config.yaml`, `reports/metrics/phase_06.json` |

The 85% accuracy of the severity map is a statement of its publisher, not a result of this project.

## Deviations from PRD

- **`configs/map.yaml` instead of `configs/config.yaml`.** CLAUDE.md asks for every parameter in `config.yaml`. The frozen rules of Phase 8 hold a hash of that whole file, so a new section would have broken the freeze. The new file holds display settings only.
- The rest follows C14.

## Open issues

1. The README and the summary link to the public address of the map, https://matthewphilip-quantlab.github.io/victoria-burnt-area-mapping/. It works once GitHub Pages is turned on.
2. The image download should be tried once from an empty folder after 2027-01-05.
3. Older versions of `PRD.md` in the history show another form of the author's name. The history was not changed.

## How to reproduce

```bash
conda activate victoria-burnt
python scripts/run_phase_09.py --step check
python scripts/run_phase_09.py --step map
python scripts/recheck_scores.py
python -m pytest
```

The commands for the clean clone are in [docs/reproduce.md](../docs/reproduce.md), steps 1, 5 and 6.
