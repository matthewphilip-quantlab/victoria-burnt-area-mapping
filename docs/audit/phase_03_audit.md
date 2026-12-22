# Audit — Phase 3/9 — 2026-12-23

Verdict: PASS WITH NOTES

## Checklist
- Test lock — ✅ — hotspot and image requests call assert_outside_test_aoi(); detections inside the Test AOI are removed first (hotspots.py, imagery.py); nearest image box is 3.31 km away
- Split by fire event — ✅ — one image pair per fire; folds are set in Phase 4
- Traceable numbers — ✅ — report, phase_03.json and CSVs agree; 45 kept + 14 dropped = 59
- Parameters match the PRD — ✅ — windows, C6 thresholds and closest-date choice recomputed from scene_log.csv for all 45 pairs with no mismatch; 20 m, EPSG:3577
- Reproducible — ✅ — config-driven, checksums recorded, outline measurements scripted. Visual verdicts are manual and stored in visual_log.csv
- Labels — ✅ — candidate list unchanged from Phase 2, bushfires only
- Dropped fires logged — ✅ — 14 fires with reasons and hectares

## Gate
Imagery checked visually (119 images); consistent CRS; dropped fires logged. Three figures were reviewed independently by the auditor: 2022-W20221315, 2020-W202034041 and 2021-W202113009. Scars match the labels in all three.

## Findings
- [major] The DEA mask misses cloud edges, thin cloud and shadow. Addressed by the C7 100 m buffer; small missed clouds can remain.
- [minor] Cloud verdicts near the 10% limit are partly subjective. Thresholds and sensitivity are documented.
- [minor] Losses are not random: 38.5% of candidate area is dropped, and 78.6% in 2018–19. State this in the README limitations.
- [minor] 2020-W202034041 holds 45% of the kept area. Cap its weight when sampling in later phases.
- [minor] Labels include some unburnt patches and rough edges, for example 2021-W202122016 and 2018-W201813035.
- [note] For 12 of 59 fires the end date falls back to the start date. The five that were kept show complete scars.

## Required fixes (if FAIL)
None.

## PRD changes proposed
C7 valid pixels, C8 validation folds, final fire list. Approved by Philip.

## Next
Phase 4/9 — Features and label rasterisation.
