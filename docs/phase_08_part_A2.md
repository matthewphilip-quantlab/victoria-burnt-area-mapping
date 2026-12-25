# Phase 8/9 — Final evaluation, Part A2: the Snowy Complex and the last freeze

Check that the last line of this file reads "END OF FILE". If it does not, stop and tell Philip.

**Goal (DS purpose):** Settle the images of the largest test fire with a rule that is written down before anyone sees its images, labels or scores. Then freeze everything for the single final run.

**Read first:** PRD.md (C2, C6, C7, C11, C12), CLAUDE.md, reports/phase_08.md, reports/phase_08/frozen_rules_note.md, scripts/run_phase_08.py

**Where we are:** HEAD is ba556b5. Five test fires are ready, Hotham is tier 3, and 2020-W202045016 (Snowy Complex) waits. Nothing has been scored. `evaluation.scores_locked` is true and stays true in this part.

**Philip's decisions (he approves them by sending this file):**
- Snowy Complex: C2 is not changed. A supplementary result with corrected dates is added next to the official one (C13 below).
- Hotham (2020-W202044043): the rejections of 2 and 7 February stand. The fire stays tier 3.
- Bindi (2020-W202041066): the image pair stays.

## STEP 0 - Audit and PRD (commit first)

a. Save the text between AUDIT START and AUDIT END as docs/audit/phase_08_part_A_audit.md. Commit this file as well.

b. Add to PRD.md after C12, and add a Decision log row dated 2026-12-25 for it. You may write these edits yourself, exactly as given.

### C13. Fires with a wrong recorded start date
- The official Phase 8 result follows C2, C6 and C12 as written for every test fire, including 2020-W202045016.
- Supplementary result: a test fire gets a second image pair when more than 10% of its detections lie before its recorded start date. The detections are those of C2 (MODIS and VIIRS, polygon plus 1 km), from the corrected start to the C2 end date.
- Corrected start: the first detection reached by counting back from the recorded start date and stopping at the first gap of more than 14 days. This mirrors the C2 rule for the end date.
- Corrected end: the first day by which at least 99% of the detections from the corrected start to the C2 end date have occurred.
- With these two dates as anchors, the windows of C2, the image rules of C6, the tiers of C12 and the masks of C7 and C12 apply unchanged.
- The supplementary result reports that fire alone, and the mean per-fire IoU, pooled IoU and area error of all scored fires with this version of the fire added, or put in place of its official version. It never replaces the official result and does not decide whether the test target is met, whichever is higher.
- Both results come from the same single run.
- An image is rejected by eye only for cloud, smoke, shadow or missing data. A burn scar that is already visible in a pre-fire image is reported, not rejected.
- Known when this rule was written: the weekly detection counts from the recorded start, the number of detections before it, and the cloud cover of the C2 dates. Not known: any image, label or score of this fire.

=== AUDIT START ===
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
=== AUDIT END ===

## STEP 1 - Code for C13, rehearse, freeze, commit

1. Put the C13 parameters (10%, 14 days, 99%) in the config. Reuse the functions of C2 and C12.
2. Extend the hotspot search backwards until the 14-day rule stops. Do not look at images of this fire yet.
3. Give the supplementary version its own ID, folders and pixel ownership, so that it can never enter the official scores. The official summary must be computed without it.
4. The scoring step writes both results in one run, in clearly named files. The verdict uses the official result only.
5. Tests: the backward chain stops at a gap of more than 14 days; the 99% date is right on a small example; the 10% limit works on both sides; the official counts are identical with and without a supplementary fire.
6. Rehearse the supplementary path on one training fire with the limit forced. The earlier rehearsal checks must still equal Phases 4 to 6. Do not report rehearsal scores.
7. Freeze again in a new file and add `imagery.py`, `hotspots.py` and `run_phase_08.py` to the frozen files. Keep the older files and extend the note. Commit code and freeze **before** STEP 2.

## STEP 2 - Data for the Snowy Complex

8. Report for all seven fires: share of detections before the recorded start, and whether C13 applies. For the Snowy Complex also give the corrected start and end, detections per week from the corrected start, and the number of detections up to the day of each pre-fire image used.
9. Official version: remove the hold and apply C2, C6 and C12 as written. If the composite fails C6, the fire is tier 3 in the official result. That is an acceptable outcome.
10. Supplementary version: select images with the corrected dates. If they fail C6 in every tier, log it and stop there for this fire.
11. Check every image by eye before building labels, and write the verdicts before computing the composite.
12. Build features, labels and layers for the versions that pass, and make alignment figures. Work in blocks if memory is tight. If the downloads would exceed 60 GB or the free disk space, stop and tell Philip.
13. Pixel ownership in the official set may change if the official version is added, because boxes overlap. Labels and features of the five ready fires must stay identical. Show that with hashes.
14. Run the independent pixel check on the new data.
15. If `data/raw/severity/` holds the severity map, write it onto the grids and check its classes and coverage only. If it is missing, say so. Scoring keeps waiting for it.

**STOP HERE.** Do not run the model, the baseline or any scoring on test data, and compute no dNBR statistics by class for the test fires.

## Constraints

- No change to the frozen model, its threshold, the filter, the baseline, the BurnCube rules, C2 or C12.
- If a rule turns out to be impossible, stop and tell Philip instead of adapting it.
- Do not edit PRD.md beyond STEP 0. Do not push or create a remote.
- If the context nears 300K tokens, write progress to the report, commit, and stop.

## Done when

- The new freeze is committed before any image of the Snowy Complex was opened.
- The Snowy Complex has a status in the official and in the supplementary result, each with a reason.
- reports/phase_08.md and reports/metrics/phase_08_data.json are updated, with the share of hectares for both results.
- All tests pass and git status is clean.

Finish with the commit hashes, the table from point 8, the status of the Snowy Complex in both results, the share of hectares for both, the severity map status, and any open questions.

END OF FILE
