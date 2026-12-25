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
