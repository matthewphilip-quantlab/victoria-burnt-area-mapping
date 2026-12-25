# Audit — Phase 6/9 — 2026-12-25

Verdict: PASS WITH NOTES

## Checklist
- Test lock — ✅ — `test_lock: true` in `config.yaml`; `run_phase_06.py` loads only the Phase 4 training fires.
- Split by fire event — ✅ — 45 fires, 9 per fold, and no C8 group spans two folds. Selection for a fold uses fits that exclude both that fold and the inner fold (`selection_curves`).
- Leakage test — ✅ — a test scrambles each held-out fire and checks that candidate, threshold and predictions stay the same. The repeat of fold 4 is recorded in `phase_06.json`. The auditor read the tests but did not run them.
- Candidates fixed before scores — ✅ — committed in `1fd8f55`, before the model code (`d185e38`) and the results (`e727bd1`). The current config holds the same six.
- Traceable numbers — ✅ — choices were recomputed from `inner_threshold_curves.csv`, and scores from `threshold_counts.csv`: mean, median, wins, pooled scores, area error and the scores without traced or review fires all match. An independent bootstrap gives 0.073 to 0.152.
- Parameters match the PRD — ✅ — C10 values in the config.
- Reproducible — ✅ — fixed seed; the rebuilt model has the same hash, as reported. 193 tests passed, as reported.
- Labels and dropped fires — ✅ — unchanged; none dropped.
- Scores above 0.95 investigated — ✅ — eight fires, with a recount from the images, a before-image-only model and the distance between folds.
- Gate: beats the baseline on validation — ✅ — mean IoU 0.933 against 0.823, better on 40 of 45 fires.
- Gate: U-Net decided — ✅ — no-go (Philip, 2026-12-25).
- Figures — ⚠️ — not reviewed by the auditor. Visual statements in the error review are not verified.

## Findings
- [major, for Phase 8] The DEA burnt area product named in the PRD covers July 2021 to August 2023, so it cannot be compared with the 2019–20 test. A replacement is needed before Phase 8.
- [minor] 33 of the 40 wins exceed 0.005 IoU; seven are near-ties. The 30-of-45 target holds either way.
- [minor] Without the five traced labels the mean is 0.925.
- [minor] `2020-W202034041`, the largest fire, scores 0.863 and holds 63% of the error pixels in patches of 10 ha or more. Large fires in the test area may score below the mean.
- [minor] The pooled area error of +0.4% hides errors that cancel out. Per fire it runs from -22.9% to +20.1%.
- [minor] In `phase_06.json`, `majority_filter.largest_loss` (0.0001) is the smallest gain; no fire got worse.

## Required fixes (if FAIL)
None.

## PRD changes proposed
C11, PLM25 as a data source, and a replacement for the DEA benchmark.

## Next
Source check for Phase 8, then the Phase 8 prompt.
