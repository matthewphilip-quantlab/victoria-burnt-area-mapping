# Audit — Phase 4/9 — 2026-12-23

Verdict: PASS WITH NOTES

## Checklist
- Test lock — ✅ — `labels.py`, `other_burnt_masks()`: test record IDs are removed before anything is drawn, every grid is asserted to lie outside the Test AOI, and only boolean masks are returned. `dataset.py`, `build()` repeats the AOI assertion.
- Split by fire event — ✅ — `folds.py` links bounding boxes within 5 km, with chaining. Checked in `folds.csv`: 45 fires, 36 groups, each group in one fold, 9 fires per fold.
- Traceable numbers — ✅ — pixel counts, ignore reasons, hectares and fold areas were recomputed from the CSVs and match `phase_04.json`.
- Parameters match the PRD — ✅ — 20 m grid, 40 m grey zone on both sides of every edge including holes, 100 m cloud and shadow growth. All are read from the config object.
- Reproducible — ✅ — config seed, and a signature per dataset built from input hashes and parameters. 140 tests passed as reported; the test file was not reviewed.
- Labels — ✅ — planned burns are only used in the ignore mask, never as positives.
- Dropped fires — ✅ — none dropped in this phase.
- Correct bands — ✅ — features are pre minus post, undefined values stay NaN, and nothing is normalised with dataset statistics.
- Labels overlay imagery — ✅ with notes — 7 figures reviewed by the auditor, all from review fires. Outlines agree with the scars apart from the findings below.

## Findings
- [minor] Three scars run past the label (`2017-W201722025`, `2018-W201813035`, `2021-W202122016`), so some burnt ground is labelled unburnt. Accepted: official labels are not edited by hand.
- [minor] `2022-W20222243` has missed cloud in 6.79% of burnt and 9.05% of unburnt valid pixels, and a weak dNBR signal. Kept as a hard case.
- [minor] Three fires have a median dNBR difference below 0.1. A dNBR threshold is expected to do poorly on them.
- [minor] `2020-W202034041` holds 45% of the burnt pixels. Scores must be averaged per fire, and its weight capped in ML sampling.
- [minor] Slits in two labels cost burnt pixels (31.5% in `2018-W201834088`, 9.3% in `2020-W202014018`). Accepted, C7 unchanged.
- [minor] Image boxes are tight around the fires, so 37.6% of valid pixels are burnt. IoU must be read against an "everything burnt" reference.

## Required fixes (if FAIL)
None.

## PRD changes proposed
C9, baseline and validation protocol.

## Next
Phase 5/9 — dNBR baseline.
