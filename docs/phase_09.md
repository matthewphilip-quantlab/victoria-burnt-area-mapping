# Phase 9/9 — Visualisation and documentation

Check that the last line of this file reads "END OF FILE". If it does not, stop and tell Philip.

**Goal (DS purpose):** Turn the finished work into something a recruiter understands in two minutes and another person can run, without changing or polishing any result.

**Read first:** PRD.md (FR-9, NFR-1 to NFR-7, success metrics, C11 to C13), CLAUDE.md, README.md, reports/phase_08.md (results part), scripts/run_phase_08.py (`score_all`), src/victoria_burnt/evaluation.py (`predict`, `burnt_maps`)

**Where we are:** HEAD is 4df28ef. The test set was scored once and the audit of Part B passed. The repo is local only and has no remote. By sending this file, Philip approves the PRD text C14 below and the MIT license for the code.

## STEP 0 - Audit and PRD (commit first)

1. Save the text between AUDIT START and AUDIT END as docs/audit/phase_08_part_B_audit.md. Copy this file to docs/phase_09.md if it is not there. Commit both.
2. Add the text between C14 START and C14 END to PRD.md after C13, and this row to the Decision log. Commit separately.

`| C14 Phase 9 display | Test predictions may be made again for the map only, if their counts equal the committed ones; no new score, no change to any result (2026-12-25) | Phase 9 |`

=== AUDIT START ===
# Audit — Phase 8/9, Part B — 2026-12-25

Verdict: PASS WITH NOTES. Phase 8 is closed.

## Checklist
- One scoring run — ✅ — `scoring_run.log`: one start, exit code 0, at commit `8a408c2`.
- Results committed before interpretation — ✅ — `a1a8f81` (19:55:13) comes before the report `4df28ef` (19:58:10).
- Frozen code unchanged — ✅ — all 14 code hashes in `frozen_rules_c13.json` recomputed by the auditor, all equal. In the config, only the score lock changed during Part B. The model file was not in the upload; its hash is checked by `assert_frozen`.
- Scores are right — ✅ — the auditor recomputed counts, mean and pooled IoU, precision, recall and area error for all 384 rows of both summary files from `counts.csv`: 0 differences.
- Official set is separate — ✅ — no `-C13` fire in the official counts. Valid pixels equal the dataset summary.
- Public and private land separated — ✅ — error analysis in `reports/phase_08.md`.
- Figures — ✅ — the six error maps and the official IoU chart were viewed. They support the text.
- Tests — ⚠️ — 252 passed as reported; not run by the auditor.

## Findings
- [major, limitation] The target is met on five fires with 41.7% of the evaluated hectares. On the largest fire, which is supplementary only, the frozen baseline beats the model (0.865 against 0.819). Both facts stay together wherever the headline is quoted.
- [major, limitation] The model is weak on private land (pooled IoU 0.387) and misses light burns under a living canopy on the Snowy Complex (recall 0.719, baseline 0.917).
- [minor] In the supplementary set, Tambo has 25,556 fewer unburnt pixels than in the official set. This is expected: with the Snowy Complex added, pixels in both grids can change owner (C12).
- [minor] BurnCube covers a whole financial year. Its extra burnt land outside the polygons is not proof of an error in BurnCube.

## Required fixes (if FAIL)
None.

## PRD changes proposed
C14, see docs/phase_09.md.

## Next
Phase 9.
=== AUDIT END ===

=== C14 START ===
### C14. Phase 9 display and reproducibility
- The probabilities of the scoring run were not saved. The frozen model may predict the scored fires again, for the interactive map only. The TP, FP, FN and TN of every map must equal the committed `counts.csv` (scope `grid`, reference `label`, subset `all`). If one count differs, the map is not made and the difference is reported.
- No new score, threshold, subset or method is computed on the test set, and no committed result changes. `evaluation.scores_locked` stays true.
- Reproducibility is shown in a clean clone: the environment is built from the lock file, the tests pass, the Phase 8 scores are recomputed from the committed counts, and the Phase 5 and Phase 6 metrics are produced again from the saved data. Downloading all imagery again is not required. What was not tested is stated in the README.
=== C14 END ===

## STEP 1 - Interactive map (FR-9)

3. Build `docs/map/index.html` with a script `scripts/run_phase_09.py`. It is a static page, opens without a server, and also works on GitHub Pages. Use Leaflet from a CDN with a pinned version and integrity hash. Do not add a package to the pinned environment.
4. Show six fires: the five official ones, and the Snowy Complex clearly marked "supplementary, corrected dates".
5. Layers: pre-fire image, post-fire image, label outline, model prediction, error map of the model, error map of the baseline. The user can switch layers and jump to a fire. A small panel shows name, dates, model IoU, baseline IoU and area error, read from the committed files.
6. Make the predictions as C14 says, and run the count check before any overlay is written. Save the check as reports/phase_09/map_count_check.csv.
7. Reduce the overlays for display (all of docs/map under 25 MB) and say on the page that they are reduced. Error classes use nearest neighbour or majority, never averaging. Check that the overlays line up with the label outline and the base map. Use colours that people with colour blindness can tell apart.
8. Look at the page in a browser at desktop and phone width. Save one screenshot for the README.

## STEP 2 - README and one-page summary

9. Rewrite README.md for a reader with two minutes. Order: what it is, the result, a picture, how it works, what went wrong, how to run it, data and licenses. Keep the commands that work today, but move long ones to docs/reproduce.md.
10. The headline contains all of this, close together: mean per-fire IoU 0.894 against 0.828; five fires; 41.7% of the evaluated hectares; on the Snowy Complex, the largest fire, the baseline wins 0.865 to 0.819.
11. One results table: official and supplementary in separate blocks, the 5x5 filter marked as secondary, the BurnCube layers marked as interim and not ground truth.
12. Limitations, in plain words: five test fires; two large fires outside the official score and why; private land (0.387); light burns under the canopy; label noise; the training fires lost to cloud are not a random sample; one training fire holds 45% of the area; five labels traced from satellite imagery; the order of events in Phase 8 Part A. No claim of statistical significance, and no claim that the map is fit for insurance or emergency use.
13. State how the work was done, following the PRD: Claude Code wrote the code, Claude chat planned and audited, Philip ran it and decided.
14. Fix outdated README sentences, such as the one saying the scores stay locked until Part B.
15. Write docs/summary.md: one page, for a recruiter. Problem, data, method, result, weaknesses, and what I would do next. Ideas for next steps are labelled as ideas, not as results.
16. Every number in the README, the summary and the map comes from a file in reports/. List the sources in reports/phase_09.md.

## STEP 3 - Can someone else run it?

17. Clone the repo into a temporary folder outside the project. Build a new conda environment there from the lock file, under a temporary name. Run the tests and `scripts/recheck_scores.py`. Tests that need local data may skip; list them.
18. In that clone, with a copy of or read-only access to the saved data, run Phase 5 and Phase 6 again and compare their metrics with the committed files. Never write to the real `data/`, `models/` or `reports/`. If a metric differs, report by how much and do not change the committed file.
19. Build `environment.yml` once under another temporary name and run the tests. If it fails, say so in the README and do not change pinned versions.
20. The DEA STAC catalogue is announced as offline until 2027-01-05. Do not test the full image download. State this in docs/reproduce.md.
21. Remove only the temporary clone and the two temporary environments that you made here.

## STEP 4 - Ready to publish (do not publish)

22. Scan every commit, not only HEAD: files over 50 MB, total size of the packed repo, secrets, email addresses, home folder paths, order IDs and names of private folders. Report findings with file and commit. **Do not rewrite the history.** If something is found, stop at that point and tell Philip.
23. Add LICENSE (MIT, copyright holder "Philip Matthew") for the code. State in the README that data and figures made from it stay under CC BY 4.0 with their attribution. Add the severity map to the attribution list: DataVic, CC BY 4.0, ordered through DataShare, about 85% accurate, not checked on the ground.
24. Check that `data/` is not tracked and that all relative links in README, docs and reports work.
25. Write the exact commands for creating the GitHub repo `victoria-burnt-area-mapping`, pushing, and turning on GitHub Pages for the map. Put them in your final answer, not in the repo. **Do not run them.**

## STEP 5 - Report

26. Write reports/phase_09.md with the CLAUDE.md template, and reports/metrics/phase_09.json. Commit.

**STOP HERE.** The auditor checks this phase before anything is published.

## Constraints

- No training for a new result, no tuning, no new test score. The rerun in point 18 is a check and is thrown away.
- No change to frozen files, data, labels, verdicts, or to any result committed in Phases 1 to 8. PRD.md changes only as in STEP 0.
- Do not push, create a remote or publish.
- Do not hide or soften a weak result.
- If the context nears 300K tokens, write progress to the report, commit, and stop.

## Done when

- The map opens, and its count check shows 0 differences.
- The clean clone builds, its tests pass, and the metrics of Phases 5, 6 and 8 match or the difference is reported.
- README, docs/summary.md and docs/reproduce.md are complete, and every number has a source.
- All tests pass with the lock closed, and git status is clean.

Finish with: the commit hashes; the map count check; the clean clone results as a table; the publish scan; the size of the repo; the commands of point 25; and anything unexpected or untested.

END OF FILE
