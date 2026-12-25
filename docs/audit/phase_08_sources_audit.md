# Audit — Phase 8/9, source check — 2026-12-25

Verdict: PASS WITH NOTES

## Checklist
- Test lock — ✅ — `test_lock: true`. `read_public_land` and `read_burncube` refuse any area that touches the Test AOI, before a request is sent, and tests cover this.
- BurnCube rule fixed beforehand — ✅ with a note — `wofsmoderate` was committed in `810d2ef`, before any pixel was read. `wofssevere` was added after the test on a training fire and before the test set was opened. Both are always reported.
- Traceable numbers — ✅ — the numbers in `docs/phase_08_sources.md` match `phase_08_sources.json`.
- Area CRS — ✅ — EPSG:3577.
- Decisions recorded — ✅ — C11, both sources and the Decision log.
- Tests — ⚠️ — 204 passed as reported; read by the auditor, not run.

## Findings
- [major, fixed by C12] The Test AOI is a bounding box that also covers NSW and the sea. Burnt land there is not fully recorded, so unburnt labels would be wrong.
- [major, fixed by C12] C1 counted every 2019–20 bushfire in the AOI as burnt, whatever its date relative to the images.
- [major, fixed by C12] No rule existed for large test fires without a single clear date.
- [minor] The PRD said that no severity data exists for Gippsland 2019–20. A DataVic map exists.
- [minor] `wofsmoderate` marks 45.6% of the unburnt pixels of the training fire as burnt. Beating it alone proves little, which is why `wofssevere` is reported too.
- [minor] PLM25 shows land status in 2026.
- [minor] One paragraph with GA accuracy figures for Eastern Victoria was read before the rule was written. It was disclosed, and it does not affect the model or the baseline.

## Required fixes (if FAIL)
None.

## PRD changes proposed
C12, the change to C1, and the severity map as a source.

## Next
Phase 8 Part A.
