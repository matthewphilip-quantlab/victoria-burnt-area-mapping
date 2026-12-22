# Phase 2/9 — Label EDA

**DS purpose:** Understand the ground truth before touching imagery: what the Fire History labels contain, how reliable they are, and which fires qualify for training and validation. Lock the test set by ID so it cannot leak into later phases.

**Result:** 59 candidate fires of at least 500 ha, 378,585.8 ha in total (EPSG:3577), against a target of 10. The test set is locked by ID.

**Updated after the audit** ([phase_02_audit.md](../docs/audit/phase_02_audit.md)). The Victoria-only rule (PRD C5) was added and the phase was rerun on the same raw files. The first version had 63 candidates; the four in NSW are now dropped. The test IDs and the Test AOI did not change. Both decisions that were open are resolved in the PRD (see Resolved decisions).

## What was done

- **Pre-check.** The LGA boundary row is in `PRD.md` (commit `89e618b`), and git was clean at the start. `PRD.md` was not edited.
- **Download.** The full Fire History layer and the LGA layer (Aligned to Property) were downloaded from the DataVic WFS and saved as served. The "most recent fires" overlay was not used.
- **Schema check (full file).** One fire is stored as many records, mostly one per severity class or polygon part. `globalid` is a unique record ID, but there is no complete fire ID, so I defined one (below).
- **Test-fire identification.** `identify_test_fires()` applies C1 and returns only record IDs, the AOI box, and leakage IDs with reasons. `load_labels()` is the only entry point to the labels and always applies `exclude_test()`.
- **Audit, filter and EDA.** All of these ran on data after `exclude_test()`.
- **Audit follow-up.** Added the C5 step to `filter_candidates()`, and the C5 and C2 parameters to `configs/config.yaml`. No hotspot data was downloaded.

### Fire ID (event ID)

The rules apply in this order. They are deterministic and implemented in `labels.assign_event_ids()`.

1. `firekey` present: `<season>-<firekey>`. The season is included because a few planned-burn keys are reused in later seasons.
2. No `firekey`, but a `name` or `fire_no`: `<season>-NK-<hash>`, a hash of `season`, `firetype`, `fire_no`, `name` and `start_date`.
3. None of these: `<season>-REC-<globalid>`.

### Filter rules in plain English

| Step | Rule | Column and value |
| --- | --- | --- |
| 1. Test fires | 2019–20 bushfires that touch East Gippsland Shire | `firetype` = `Bushfire`, `season` = `2020`, polygon intersects LGA `lga_name` = `EAST GIPPSLAND` |
| 2. Leakage | Any other record of any type or season that touches the Test AOI (bounding box of the test polygons + 5 km), plus every other piece of the same fire | Same event ID, or same `dse_id` or `cfa_id` within one `season` |
| 3. Type | Keep bushfires only. Planned burns are never labels | `firetype` = `Bushfire` (dropped: `Burn`, `Other`, `Unknown`) |
| 4. Season | Keep 2016–17 to 2023–24 | `season` from `2017` to `2024` (the source stores the end year) |
| 5. Group | Merge the records of each fire into one polygon, counting overlaps once | event ID |
| 6. Victoria only (C5) | Keep fires with at least 50% of their area inside Victoria | Merged polygon against the union of all Vicmap LGA polygons, in EPSG:3577 |
| 7. Size | Keep fires of at least 500 ha | Area of the merged polygon in EPSG:3577, not the published `area_ha` |

## Artefacts produced

- `scripts/download_labels.py`, `src/victoria_burnt/download.py` — download, checksums and provenance
- `src/victoria_burnt/labels.py` — test identification, `exclude_test()`, `load_labels()`, filter pipeline
- `src/victoria_burnt/label_eda.py` — audit tables and figures
- `scripts/run_phase_02.py` — builds every table, figure and metric
- `tests/test_labels.py`
- `notebooks/02_label_eda.ipynb` — executed, outputs kept
- `reports/phase_02/candidate_fires.csv`, `dropped_fires.csv`, `test_fire_ids.csv`
- `reports/figures/phase_02/` — `fire_size_distribution.png`, `counts_by_season_and_type.png`, `planned_burn_share.png`, `area_vs_source.png`, `candidate_map.png`
- `reports/metrics/phase_02.json`
- Updated `configs/config.yaml`, `src/victoria_burnt/config.py`, `README.md` (attribution)
- Not committed: `data/raw/fire_history/`, `data/raw/lga/`, `data/interim/test_aoi.gpkg`, `data/interim/candidate_fires.gpkg`

## Metrics

All sources are keys in `reports/metrics/phase_02.json`. Hectares are in EPSG:3577.

### Filter waterfall (record level)

| Step | Records dropped | Records left |
| --- | --- | --- |
| All records | – | 716,655 |
| Remove test fires | 462 | 716,193 |
| Remove leakage exclusions | 340,504 | 375,689 |
| Bushfire type only | 63,503 | 312,186 |
| Seasons 2016–17 to 2023–24 | 268,683 | 43,503 |
| At least 50% inside Victoria (C5) | 14 | 43,489 |
| Area of at least 500 ha | 2,194 | 41,295 |

Source: `filter_waterfall.steps`. It reconciles: 716,655 = 462 test + 674,898 dropped + 41,295 in candidates (`filter_waterfall.reconciliation`).

**Grouping, shown separately** (`filter_waterfall.grouping`): the 43,503 in-scope records form 1,366 fires. 7 are dropped by C5, 1,300 are below 500 ha, and 59 are candidates.

### Fires dropped by the Victoria-only rule (C5)

Seven fires, 14 records, 433,835.5 ha (`victoria_only_rule`). Four are 500 ha or larger, 433,517.1 ha together (`victoria_only_rule.dropped_at_or_above_min_fire_area`):

| Fire ID | Name | Area (ha, EPSG:3577) | Inside Victoria |
| --- | --- | --- | --- |
| `2020-NK-c12d2827625f` | Dunns Rd (NSW) | 333,889.7 | 0% |
| `2020-NK-7ca394a59c61` | Adaminaby Complex (NSW) | 91,665.3 | 0% |
| `2019-W201936034` | Upper Murray 34 – Kosciuszko National Park – Possum Point | 6,589.6 | 0% |
| `2019-NK-6ed36a1a302b` | NSW – KNP5 | 1,372.6 | 0% |

The other three are below 500 ha, so they were never candidates: `2020-NK-abe389d30f5d` (0% inside), `2023-W2023001934861` (39.52%) and `2019-W201922007` (39.66%). All seven are in `dropped_fires.csv` with their share. The result does not depend on the exact 50% threshold: every candidate is at least 99.92% inside Victoria (`candidates.min_pct_in_victoria`).

### Test set and leakage

| Metric | Value | Source |
| --- | --- | --- |
| Test IDs (records) | 462 | `test_set.n_test_ids` |
| Test AOI bounds, EPSG:3577 (m) | 1345869.7, -4240394.4, 1606238.4, -4077621.6 | `test_set.aoi_bounds_epsg3577` |
| Leakage: touches the AOI | 138,255 | `test_set.leakage_records_by_reason` |
| Leakage: touches the AOI and is part of a test fire | 5,509 | same |
| Leakage: part of a test fire, outside the AOI | 19,179 | same |
| Leakage: part of another fire that touches the AOI | 177,561 | same |
| Closest candidate polygon to the AOI | 3.3 km | `candidate_bounding_boxes.min_polygon_distance_to_aoi_km` |
| Candidates whose bounding box reaches the AOI | 0 | `candidate_bounding_boxes.n_reaching_test_aoi` |

### Candidates

| Metric | Value | Source |
| --- | --- | --- |
| Candidate fires | 59 | `candidates.n` |
| Total / median / largest area | 378,585.8 / 1,573.6 / 105,360.8 ha | `candidates.total_area_ha`, `median_area_ha`, `largest_area_ha` |
| By season, 2016–17 to 2023–24 | 8, 11, 12, 13, 4, 3, 1, 7 | `candidates.by_season` |
| Median area of all in-scope bushfires in Victoria | 6.1 ha | `in_scope_bushfire_events.median_area_ha` |
| Share of that burnt area held by candidates | 91.1% | `in_scope_bushfire_events.share_of_area_in_candidates_pct` |

### Dates (C2)

| Records | Start date | End date (`uc_2_date`) | Start within season | Source |
| --- | --- | --- | --- | --- |
| All, after exclusion (375,689) | 98.66% | 0.68% | 99.86% | `c2_dates.all_records` |
| In-scope bushfires (43,503) | 99.98% | **0.0%** | 100.0% | `c2_dates.in_scope_bushfire_records` |
| Candidates (41,295) | 100.0% | **0.0%** | 100.0% | `c2_dates.candidate_records` |

- There is no end date column. `uc_2_date` is the closest one. The published metadata does not define it, and I read it as "under control".
- "End >= start" cannot be checked for in-scope fires. Of the 2,568 records that have both dates, 36 end before they start (`c2_dates.all_records`).
- Two candidates have more than one start date (`c2_dates.n_candidates_with_several_start_dates`). The earliest is used.

**What this means for C2.** A start-date anchor could image a large fire before it stopped growing, so unburnt land would be labelled as burnt. PRD C2 now estimates the end date from DEA Hotspots instead (see Resolved decisions).

### Other label checks

Record-level checks cover all 43,503 in-scope bushfire records, before the C5 step.

| Check | Finding | Source |
| --- | --- | --- |
| Published `area_ha` vs EPSG:3577 | Median difference -0.03%; 99.75% of records within 1% | `source_area_check` |
| Area outliers (over 5%) | 54 records, none larger than 0.000007 ha: slivers, no effect | `source_area_check.n_outliers`, `largest_outlier_ha` |
| Invalid geometries repaired | 0 | `after_exclusion.n_geometries_repaired` |
| Same-season fires that overlap a candidate (sign of a split fire) | 0 | `candidates.n_same_season_overlapping_pairs` |
| Candidates that mix several fire names (sign of a wrong merge) | 0 | `candidates.n_with_several_names` |
| Planned burns as a share of events, by season | 44.5% to 73.8% | `planned_burns.share_by_season` |
| Planned burns as a share of hectares, by season (C5 applied to bushfires only) | 14.2% to 86.6% | same |
| Candidates with a planned burn in the bounding box, started within 30 days of the fire | 1 (`2021-W202122049`, 0.2% of the box) | `planned_burns.candidates_with_burns` |
| Candidates with another bushfire in the bounding box, started within 30 days | 7; the largest share of the box is 0.14% (`2018-NK-261d56637df7`). Fires outside Victoria are included in this check | `candidate_bounding_boxes.with_other_bushfires` |

The full column audit (type, null %, examples) is in `after_exclusion.columns` and in section 1 of the notebook.

**Public vs private land.** There is no tenure field, so coverage by tenure cannot be reported.

- `lead_agency` is empty for every in-scope bushfire.
- `dse_id` and `cfa_id` show which agency database holds the fire. 435 fires have only a CFA ID and 744 have only a DEECA ID (`source_agency_proxy`). This shows who recorded the fire, not who owns the land.
- **Proposed tenure source:** [Public Land Management (PLM25)](https://discover.data.vic.gov.au/dataset/public-land-management-plm25), CC BY 4.0, on the same WFS. It has not been added; it needs a PRD Data sources row first.

### Downloads and tests

| Item | Fire History | LGA |
| --- | --- | --- |
| Records | 716,655 | 87 |
| Files / bytes | 144 / 2,509,903,397 | 1 / 26,637,257 |
| Downloaded (UTC) | 2026-12-22T11:04:11 | 2026-12-22T10:57:06 |
| Licence | CC BY 4.0 | CC BY 4.0 |
| SHA-256 | `7ba67d5932e17900be3959a4027efa37405e99077a5e62c4170795c14d0452a1` | `ab329de562532433260cca52bdaa7d2883d41f18454264ea00b61073ca9c7dda` |

Exact URLs are in `downloads`. Tests: 57 passed, 0 failed, 0 skipped (`pytest`).

## Deviations from PRD

No PRD rule was changed. Choices that go beyond the letter of the prompt:

1. **Whole fires are excluded for leakage, not just the pieces that touch the AOI.** The prompt lists records that intersect the AOI and siblings of test records. C1 excludes any *fire* that intersects the AOI, so siblings of those records are excluded too (177,561 records). Otherwise a fire could stay in training with part of its polygon missing.
2. **Fire pieces are also linked by `dse_id` or `cfa_id`** when applying the leakage rule, because a few fires have a small piece filed under a second key.
3. **`dropped_fires.csv` logs per fire where it can**, with the number of records each row stands for. Test records and pieces of test fires are logged by record ID only, so no test fire key appears.
4. **`test_fire_ids.csv` lists records, not fires.** The number of test *fires* is not reported. Column `n` is a running number, so its last value is the count.
5. **The raw download is a folder of CSV pages**, because the server returns at most 5,000 records per request. The SHA-256 covers all pages joined in name order. CSV was chosen because the server's GeoJSON rounds coordinates to 6 decimals.

## Resolved decisions

Philip approved these in `PRD.md` (commit `d603cdc`).

| Question | Decision | Where |
| --- | --- | --- |
| Four candidates were in NSW, with 53% of the candidate hectares | Fires with less than 50% of their area in Victoria are dropped | C5; `min_share_in_victoria_pct` |
| No in-scope bushfire has an end date | The end date is the last MODIS or VIIRS detection in DEA Hotspots within the polygon plus 1 km, stopping at the first gap of more than 14 days. With no detections, the start date is used and the fire is flagged | C2; `imagery_anchors`, `hotspot_end_date` |
| 5,509 records in the Test AOI are part of test fires but are not test IDs | In Phase 8, every 2019–20 bushfire record that intersects the AOI counts as burnt | C1 |

## Open issues

**For later phases**

- **Phase 3 fire end dates.** The C2 settings are in the config, but nothing uses them yet. Access to the DEA Hotspots archive still has to be verified.
- **Phase 4 negatives.** Mask planned burns and other bushfires inside each fire's bounding box. Few candidates are affected, but the pixels would be burnt land labelled as unburnt.
- **Season balance.** 2022–23 has one candidate, and 2018–19 and 2019–20 hold 25 of the 59. The largest fire (`2020-W202034041`) holds 28% of the candidate hectares. This matters for sampling and the grouped folds.
- **Generic fire keys.** A few keys (for example `W202321`) cover several small unrelated fires. None of them is a candidate.
- **Catalogue text is out of date.** It says the data runs to season 2022–23, but the file holds seasons up to 2024–25 (`schema_check_full_file.season_values`).
- **The source can change.** The WFS serves the current version only. A later download may give a different SHA-256 and different counts.

## How to reproduce

```bash
conda activate victoria-burnt
python scripts/download_labels.py
python scripts/run_phase_02.py
python -m pytest --junitxml=junit.xml
python scripts/run_phase_02.py --junit-xml junit.xml
JUPYTER_PATH="$CONDA_PREFIX/share/jupyter" python -m jupyter nbconvert --to notebook --execute --inplace notebooks/02_label_eda.ipynb
```

`JUPYTER_PATH` makes Jupyter use this environment's kernel. Without it, the base Anaconda kernel was picked up on this machine. Delete `junit.xml` afterwards.
