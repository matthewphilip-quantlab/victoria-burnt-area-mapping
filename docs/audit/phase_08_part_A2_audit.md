# Audit — Phase 8/9, Part A2 — 2026-12-25

Verdict: PASS WITH NOTES. Part B may start.

## Checklist
- No test score exists — ✅ — `scores_locked: true`, and no score file is in the commits.
- Freeze before images — ✅ — `c80b259` was committed at 14:51. The freeze file records 0 saved images of the Snowy Complex, and the first image commit is `b331c32` at 16:56.
- Frozen files unchanged — ✅ — all 14 code hashes in `frozen_rules_c13.json` recomputed by the auditor at `7bdd109`, all equal.
- Code follows C13 — ✅ — `supplement.py`, `hotspots.py`, `evaluation.py` and `run_phase_08.py` read. The official summary and verdict are made before, and without, the supplementary fire.
- Image selection — ✅ — the supplementary dates are the closest qualifying dates in the log. The image pair and the alignment figure were viewed: the pre-fire image is clear, and the labels follow the scar.
- Five ready fires — ✅ — the hash files before and after are equal.
- Tests — ⚠️ — 252 passed as reported; not run by the auditor.

## Findings
- [major, limitation] The official result covers 41.7% of the evaluated hectares and only five fires. This stands next to every official score.
- [minor] The official pre-fire verdicts of the Snowy Complex were written after its post-fire composite had failed. They could not have made the fire pass.
- [minor] The frozen code uses two definitions of missing data. The report states both. No tier depends on it.
- [minor] The severity map has no data for Glen Valley and Bindi. The coverage column in the dataset summaries reads 100% because it counts class 0. `severity_check.csv` has the right values.
- [minor] The supplementary post-fire image has unmasked cloud edges and shadows, roughly 2% of the land.

## Required fixes (if FAIL)
None.

## PRD changes proposed
None.

## Next
Phase 8 Part B.
