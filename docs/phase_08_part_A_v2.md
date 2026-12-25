# Phase 8/9 — Final evaluation, Part A (version 2, complete text)

This file replaces the first Part A message, of which only the title and goal arrived, and the later five-point message.
Check that the last line of this file reads "END OF FILE". If it does not, stop and tell Philip.

**Goal (DS purpose):** Fix every evaluation rule, test all scoring code on training fires, and build the East Gippsland test data. No model, baseline or BurnCube result is computed on the test set in this part.

**Read first:** PRD.md (C1, C2, C4-C7, C9-C11, metrics), CLAUDE.md, docs/phase_08_sources.md, reports/phase_03.md, reports/phase_04.md

**Where we are:** the first version of the code was written from C1-C11 without C12, and test_lock is already open. The fire outlines and the cloud cover of the images were read. No test label grid was built and nothing was scored. The background download may keep running: its images stay valid, because C12 does not change the tier 1 dates.

## STEP 0 - Audit and PRD (commit first)

a. Save the text between AUDIT START and AUDIT END as docs/audit/phase_08_sources_audit.md.

b. Make these PRD.md edits. Philip approves them by sending this file. Add Decision log rows dated 2026-12-25 for C12 and the severity map.

Add after C11:

### C12. Phase 8 test protocol
- Test fires: fire events (Phase 2 event ID) with at least one C1 test record. The polygon is the union of the event's 2019–20 bushfire records, clipped to the Test AOI and to Victoria (union of the LGA polygons). Fires of at least 500 ha after clipping are evaluated. Smaller ones are listed with their hectares, not scored.
- Each test fire has its own grid (bounding box of its polygon), its own image pair (C2, C6) and the C7 masks, exactly like a training fire. Land outside Victoria and outside the Test AOI is ignored.
- Every other 2019–20 bushfire record inside a grid is ignored there, whatever its date. This replaces the C1 rule that counts them as burnt: such a fire may have burnt before or after this grid's images. Each evaluated fire counts as burnt in its own grid.
- Images, tier 1: one date per image, as in C6. Tier 2, only for an image without a qualifying date: a composite inside the same 30-day window. Each pixel takes the clear date closest to the anchor (latest for pre-fire, earliest for post-fire), where clear means usable under C7, including the 100 m growth. The composite must meet the C6 percentages. Dates rejected by eye are left out. Tier 3: no image, so the fire is not scored; it is logged with its hectares.
- Official test score: the mean per-fire IoU of the frozen model against the frozen baseline, the same score as in validation. Each fire is scored on all valid pixels of its own grid. The test target is met when the model's mean is higher.
- Pooled scores and the area error (target within ±15%) use each pixel once: a pixel in several grids belongs to the fire whose polygon contains it, otherwise to the fire with the nearest polygon, and ties take the first fire ID. If the pooled result and the mean per-fire result disagree on who wins, the report says so plainly.
- Always reported: per-fire scores, tier 1 fires alone, and the share of the test fires' hectares that was scored.
- BurnCube comparisons use only the pixels where BurnCube has data. Model and baseline are scored again on those same pixels.
- Error analysis: public and private land; distance to the polygon edge (40-100, 100-500, over 500 m); within 500 m of masked cloud or shadow, or not; pre-fire NDVI (below 0.3, 0.3-0.6, above 0.6) as a stand-in for vegetation type; and recall by class of the DataVic 2019–20 fire severity map. Steep terrain is not analysed, because the project has no elevation source.
- All choices about fires, dates and masks are made before any prediction exists. Scoring then runs once. A bug found afterwards is fixed only if it breaks a written rule, and both results are reported.

Other PRD edits:
- C1, end the "Evaluation labels" bullet with: "Changed by C12: other fires inside a test fire's grid are ignored instead of counted as burnt."
- Decision log, row "C1 Evaluation labels": add "Changed by C12 (2026-12-25): each test fire is burnt in its own grid; other fires in that grid are ignored."
- C7, last bullet: replace "except that inside the Test AOI all 2019–20 bushfires are labelled burnt (C1)" with "with the changes in C12".
- Metrics and analysis, error analysis bullet: replace "steep terrain, vegetation type" with "pre-fire NDVI, fire severity class (C12)".
- Data sources, add: | [Fire severity map of the major fires in Gippsland and north east Victoria in 2019/20](https://discover.data.vic.gov.au/dataset/089eb4d7-9a41-4c46-aba1-d0da98863c7c) (DataVic, CC BY 4.0) | Severity classes modelled from Sentinel-2, about 85% accurate, not checked on the ground | Phase 8 error analysis only, never as a label |
- Key notes: replace the Gippsland severity bullet with: "A modelled severity map exists for the 2019–20 Gippsland fires. It comes from the same satellite, so it is not independent ground truth."
- Non-goals: change the reason for having no severity model for East Gippsland to "out of scope".

=== AUDIT START ===
# Audit — Phase 8/9, source check — 2026-12-25

Verdict: PASS WITH NOTES

## Checklist
- Test lock — ✅ — `test_lock: true`. `read_public_land` and `read_burncube` refuse any area that touches the Test AOI, before a request is sent, and tests cover this.
- BurnCube rule fixed beforehand — ✅ with a note — `wofsmoderate` was committed in `810d2ef`, before any pixel was read. `wofssevere` was added after the test on a training fire and before the test set was opened. Both are always reported.
- Traceable numbers — ✅ — the numbers in `docs/phase_08_sources.md` match `phase_08_sources.json`.
- Area CRS — ✅ — EPSG:3577.
- Decisions recorded — ✅ — C11, both sources and the Decision log.
- Tests — ⚠️ — 204 passed as reported; read by the auditor, not run.

## Findings
- [major, fixed by C12] The Test AOI is a bounding box that also covers NSW and the sea. Burnt land there is not fully recorded, so unburnt labels would be wrong.
- [major, fixed by C12] C1 counted every 2019–20 bushfire in the AOI as burnt, whatever its date relative to the images.
- [major, fixed by C12] No rule existed for large test fires without a single clear date.
- [minor] The PRD said that no severity data exists for Gippsland 2019–20. A DataVic map exists.
- [minor] `wofsmoderate` marks 45.6% of the unburnt pixels of the training fire as burnt. Beating it alone proves little, which is why `wofssevere` is reported too.
- [minor] PLM25 shows land status in 2026.
- [minor] One paragraph with GA accuracy figures for Eastern Victoria was read before the rule was written. It was disclosed, and it does not affect the model or the baseline.

## Required fixes (if FAIL)
None.

## PRD changes proposed
C12, the change to C1, and the severity map as a source.

## Next
Phase 8 Part A.
=== AUDIT END ===

## STEP 1 - Bring the code in line with C12, rehearse, commit

1. Compare the current code, config and frozen_rules.json with every bullet of C12. Give a table: rule, what the code does, match or not.
2. Put every C12 parameter in the config and fix every mismatch. Known ones: other fires must be ignored, not burnt; per-fire IoU uses the fire's whole grid, and the one-owner rule applies only to pooled scores and the area error; add an explicit AOI mask; build tier 2.
3. The code must cover both parts: test fires, tier 2 composites, masks, scoring of the model, 5x5 filter, baseline 0.07 and dNBR above 0.10, pooling, area error, BurnCube, the C12 error analysis, tables and figures. Reuse the Phase 3-6 functions; do not copy their logic.
4. Guards for earlier phases stay as strict as they are. Test data is reached only through functions that call assert_test_unlocked(8) first. The scoring step refuses to run without --final-run, and refuses a second run once its results exist.
5. Rehearse the whole path, scoring included, on training fires: 2019-W201915122, one with a neighbouring fire in its box, and one tier 2 composite. The rehearsal must reproduce the frozen baseline's Phase 5 counts at 0.07 and the Phase 4 labels. Explain every label pixel that differs. The model was trained on these fires, so do not report rehearsal scores as results.
6. Tests: a pixel in two grids is pooled once; per-fire scores use the whole grid; other fires are ignored; land outside Victoria and outside the AOI is ignored; a composite takes the clear date closest to the anchor; the lock and the single-run rule work; the model file has its recorded SHA-256.
7. Write a new frozen_rules file. Keep the old one, with a note on what changed and why.
8. Commit in separate commits: STEP 0; code and rehearsal; the test_lock change; the download changes.
9. In reports/phase_08.md, state plainly: the lock was opened before the code was committed; C12 was approved before the lock was opened but did not reach you until afterwards; the rules were corrected after the fire outlines and cloud cover were read, and before any test label or prediction existed. Give the file times and hashes as evidence, and list the files changed after the first freeze.

## STEP 2 - Test data

10. List the test fires: ID, name, start date, hotspot end date, hectares, and whether evaluated. If an event looks like unrelated fires merged under one key, report it and do not change the rule.
11. **Stop point for 2020-W202045016 (892,659 ha).** Its best post-fire date is in July 2020, although the severity map describes these fires as burning from November 2019 to March 2020. Later detections, for example from planned burns in autumn, may have pushed the C2 end date back. Before you build its composite, report: start date, C2 end date, detections per week, the longest gaps, and where the detections after 31 March 2020 lie. Give the same start and end dates for the other seven fires. Do not change C2 and do not look for a better date yourself. Philip decides. Continue with the other fires.
12. Finish the image pairs under C2, C6 and C12. Log every date considered. Check every image by eye as in Phase 3. Accept or reject an image only for cloud, smoke, shadow or missing data, with a written reason, never because of how well the scar matches the label.
13. Build features and labels for the fires that are ready. Make alignment figures.
14. Check that PLM25, BurnCube and the severity map can be downloaded for the test area. You may check files, grids and coverage. Do not compare their values with our labels.
15. Record that the DEA STAC service is offline and that the public bucket was used instead, with the check against the 1,281 saved scenes.
16. Work in blocks if memory is tight. If the downloads would exceed 60 GB or the free disk space, stop and tell Philip.

**STOP HERE.** Do not run the model, the baseline or any scoring on test data. Do not compute dNBR statistics by class for the test fires. Showing dNBR in the alignment figures is allowed.

## Constraints

- Do not change the frozen model, its threshold, the filter, the baseline, the BurnCube rules or C12.
- If a rule turns out to be impossible, stop and tell Philip instead of adapting it.
- Do not edit PRD.md beyond STEP 0. Do not push or create a remote.
- If the context nears 300K tokens, write progress to the report, commit, and stop.

## Deliverables

- Code, tests and scripts/run_phase_08.py with separate steps for rehearsal, data and scoring
- reports/phase_08/: test_fires.csv, image_pairs.csv, scene_log.csv, visual_check.csv, dataset_summary.csv
- reports/figures/phase_08/: image and alignment figures per test fire
- reports/phase_08.md (Part A) and reports/metrics/phase_08_data.json

## Done when

- Every C12 rule matches the code, and the rehearsal reproduces the Phase 4 and Phase 5 numbers.
- Every test fire is ready with its tier, logged with a reason and its hectares, or waiting for Philip (point 11).
- The report gives the share of the test fires' hectares that can be scored.
- All tests pass, everything is committed, and git status is clean.

Finish with the commit hashes, the C12 table, the dates from point 11, the number of fires per tier, the share of hectares that can be scored, and any open questions.

END OF FILE
