# Audit — Phase 8/9, Part A — 2026-12-25

Verdict: PASS WITH NOTES for the rules, the code and the five ready fires. Part A stays open until 2020-W202045016 is settled under C13 and the rules are frozen again.

## Checklist
- No test score exists — ✅ — `scores_locked: true`, the scoring step needs a second lock and `--final-run`, and no score file is in the commits.
- Code follows C12 — ✅ — `testset.py`, `evaluation.py`, `composite.py` and `run_phase_08.py` read by the auditor against each bullet of C12.
- Frozen state — ✅ — the six frozen code files supplied to the auditor have the hashes in `frozen_rules_c12_v2.json`.
- Image selection — ✅ — all accepted dates recomputed from `scene_log.csv` and `visual_check.csv`, no mismatch.
- Images and labels — ✅ — the alignment figures of all five fires and the image pairs of four of them viewed. Labels line up with the scars.
- Hotham — ✅ — the rejected images of 2 and 7 February viewed. Both rejections are justified.
- Area CRS — ✅ — EPSG:3577.
- Tests — ⚠️ — 228 passed as reported; not run by the auditor.

## Findings
- [major, process] The test lock was opened before the code was committed, and the rules were corrected after outlines, hotspot dates and cloud cover had been read. The report says so plainly. No label or prediction existed.
- [major, open] 2020-W202045016 has 37,600 detections before its recorded start date, back to the first day searched. The pre-fire image of 2019-12-26 may therefore already show burnt land. The first report discussed the end date only.
- [major, open] Under C2 the post-fire image of that fire comes from June or July. Every nearly complete date in that window lacks data for 10.7 to 12.1% of the polygon, probably because of the low winter sun, so a composite may not reach the 90% of C6.
- [minor] `imagery.py`, `hotspots.py` and `run_phase_08.py` also influence which pixels are scored but are not in the frozen state.
- [minor] Bindi: an older scar in the north-east of the polygon is visible before the fire and counts as burnt in the label. It is kept and reported.
- [minor] Some polygons include farmland that shows no scar in the images. This is label noise and is mentioned with the results.

## Required fixes (if FAIL)
None. C13 settles the open findings.

## PRD changes proposed
C13.

## Next
Phase 8 Part A2, then Part B.
