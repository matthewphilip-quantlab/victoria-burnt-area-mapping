# Phase 8/9 — Final evaluation, Part B: the single scoring run

Check that the last line of this file reads "END OF FILE". If it does not, stop and tell Philip.

**Goal (DS purpose):** Measure once how well the frozen model maps burnt land in a region it has never seen, and report the outcome honestly, whatever it is.

**Read first:** PRD.md (C9, C11, C12, C13, success metrics), CLAUDE.md, reports/phase_08.md, reports/phase_08/frozen_rules_note.md, scripts/run_phase_08.py (`score`, `score_all`), src/victoria_burnt/evaluation.py

**Where we are:** HEAD is 7bdd109. The rules are frozen in frozen_rules_c13.json. Official set: five fires, 41.7% of the evaluated hectares. Supplementary: the Snowy Complex with corrected dates, 98.8% together. Nothing has been scored. By sending this file, Philip approves the single scoring run.

## STEP 0 - Audit (commit first)

Save the text between AUDIT START and AUDIT END as docs/audit/phase_08_part_A2_audit.md. Commit it together with this file.

=== AUDIT START ===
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
=== AUDIT END ===

## STEP 1 - Checks before the run

1. git status is clean, all tests pass, and `assert_frozen` passes. Use the same conda environment as the freeze.
2. Run the audit step for the official and for the supplementary data. Both must pass. If they only change timestamps, restore the file.
3. Check free memory and disk. The Snowy Complex needs about 5 GB for its features alone. If memory is tight, ask Philip to close other apps before you go on.
4. Confirm that reports/phase_08/test does not exist.
5. If any check fails, stop and tell Philip. Do not start the run.

## STEP 2 - The run

6. Set `evaluation.scores_locked: false` and commit only that change. The test that expects the lock to be closed fails while it is open. Do not change that test.
7. Run once, with the output saved to a log file:
   `python scripts/run_phase_08.py --step score --final-run`
8. **If it crashes:** do not open any result file and do not change any code. Tell Philip the error message and the step it happened in, and stop. A technical restart is allowed only after Philip agrees. It uses the same frozen code, keeps the partial output in a separate folder, and is reported. The official counts must then be identical wherever both exist.
9. When it finishes, set `scores_locked: true` again. Commit the results, figures, log and lock together before you interpret anything.

## STEP 3 - Check the results

10. Recompute from counts.csv with a short separate script, without the frozen summary functions: per-fire IoU, mean per-fire IoU, pooled IoU, precision, recall, F1 and area error for every method, for both results. They must equal summary.csv and phase_08.json.
11. Check that the valid pixels per fire equal dataset_summary.csv, and that the official counts contain no fire with the suffix -C13.
12. If you find a bug, do not fix it. Describe which written rule it breaks and its likely effect, and stop. C12 says when a fix is allowed.

## STEP 4 - Report

Rewrite the top of reports/phase_08.md so that the results come first. Keep the history of Part A below.

13. **Official result:** the five fires, with 41.7% of the hectares stated in the same table. Model, 5x5 filter (secondary), baseline 0.07 and dNBR above 0.10: mean per-fire IoU, pooled IoU, precision, recall, F1, area error. Then one line for each success criterion: met or not met.
14. **Per fire:** one row per fire and method.
15. **Supplementary result:** in its own section, with the sentence that it does not decide the target. The Snowy Complex alone, and all six fires together.
16. **BurnCube:** `wofsmoderate` and `wofssevere` side by side, model and baseline on the same pixels. State that BurnCube is interim, covers a whole financial year, and is not ground truth.
17. **Validation against test:** 0.933 against 0.823 in validation, next to the test values. Explain the gap in plain words, as possible causes and not as proven ones.
18. **Error analysis:** the C12 classes, each with its number of pixels and fires. Report severity classes as recall only. Show class 0 as "no data in the map", never as a severity class. The label includes unburnt patches inside the polygon, so low recall in the class "unburnt" is expected.
19. **If the mean and the pooled scores disagree on who wins, say so plainly.** If the target is not met, say that in the first sentence.
20. **Limitations:** five fires, the two large fires that are not in the official score and why, label noise (farmland and unburnt patches inside polygons, the older scar in Bindi), unmasked cloud and shadow, and the order of events in Part A. Do not claim statistical significance for five fires.
21. Figures: IoU per fire, and the error maps. Look at every figure and describe the main error patterns in at most five bullets.

**STOP HERE.** Do not retrain, tune, change a threshold or try another model. Do not update the README with results; that is Phase 9.

## Constraints

- One run. No change to frozen files, PRD.md, data, labels or verdicts.
- Do not leave out a result because it looks bad, and do not add an analysis that the PRD does not list.
- Do not push or create a remote.
- If the context nears 300K tokens, write progress to the report, commit, and stop.

## Done when

- The results were committed before the interpretation was written.
- The separate recomputation matches.
- All tests pass with the lock closed, and git status is clean.

Finish with: the commit hashes; the official table with 41.7% next to it; met or not met for each criterion; the per-fire IoU of the model and the baseline; the supplementary table; the BurnCube table; the recomputation check; and anything unexpected.

END OF FILE
