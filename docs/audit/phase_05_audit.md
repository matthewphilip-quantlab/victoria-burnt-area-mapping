# Audit — Phase 5/9 — 2026-12-24

Verdict: PASS WITH NOTES

## Checklist
- Test lock — ✅ — `config.yaml` has `test_lock: true`, `assert_test_unlocked` still requires Phase 8, and `run_phase_05.py` reads labels only through `load_labels()` and the Phase 4 datasets.
- Split by fire event — ✅ — 45 fires, 9 per fold, each scored once. `cross_validate()` tunes on `folds != fold` only. Equality with the Phase 4 folds is covered by a test, not recomputed by the auditor.
- Traceable numbers — ✅ with one correction — thresholds, held-out IoUs, mean, median, pooled scores and both dNBR references were recomputed from `threshold_counts.csv` and match. See the first finding.
- Parameters match the PRD — ✅ — search range, step, tie rule and primary score follow C9.
- Reproducible — ✅ — all parameters in the config. 164 tests passed as reported; the auditor read the Phase 5 tests but did not run them.
- Labels — ✅ — unchanged from Phase 4.
- Dropped fires — ✅ — none.
- Scores above 0.95 investigated — ✅ — a recount from the raw images matches on all 45 fires.
- Gate: baseline recorded before any ML training — ✅ — mean per-fire validation IoU 0.823, frozen threshold 0.07.
- Figures — ⚠️ — not reviewed by the auditor. The two error groups are supported by precision and recall in `fire_metrics.csv`; the visual descriptions are not verified.

## Findings
- [minor] The report says dNBR above 0.10 wins on 23 fires with one tie. On unrounded IoU it wins on 24 and there is no tie.
- [minor] The README image attribution does not cover `reports/figures/phase_05/`.
- [minor] Tuning gains only 0.005 in mean IoU over the untuned 0.10, which is better on pooled pixels (0.775 against 0.735). A small gain in the mean alone would prove little, hence the 30-of-45 condition.
- [minor] Five labels were traced from a 10 m raster. The mean without them is 0.802.
- [minor] Two fires hold 78% of all false positive pixels, so pooled scores mostly describe those two.
- [minor] The causes given in the error review are guesses, and the report says so.

## Required fixes (if FAIL)
None. The two corrections above are made when Phase 5 is closed.

## PRD changes proposed
Success metrics, an addition to C9, and C10.

## Next
Phase 6/9 — Per-pixel ML model.
