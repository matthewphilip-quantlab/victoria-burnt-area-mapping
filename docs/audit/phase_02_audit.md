# Audit — Phase 2/9 — 2026-12-22

Verdict: PASS WITH NOTES

## Checklist
- Test lock — ✅ — identify_test_fires() returns only record IDs, the AOI box and leakage IDs; load_labels() always applies exclude_test() (labels.py); covered by tests
- Split by fire event — ✅ — leakage applied to whole fires; no candidate ID in dropped_fires.csv; nearest candidate 3.3 km from the AOI. Folds are not assigned yet
- Traceable numbers — ✅ — waterfall, candidate count and areas checked against phase_02.json and the CSVs
- Parameters match the PRD — ✅ — 500 ha, EPSG:3577, seasons 2016-17..2023-24, 5 km buffer
- Reproducible — ✅ — config-driven, source SHA-256 recorded, deterministic pipeline test
- Labels — ✅ — only firetype "Bushfire" can become a candidate
- Dropped fires logged — ✅ — all 675,349 removed records, including test records, are accounted for with reasons

## Findings
- [major] Four of 63 candidates were in NSW (53% of candidate area), against the Victoria-only scope. Resolved by C5.
- [major] No in-scope bushfire has an end date. A start-date anchor could image a fire before it stopped growing. Resolved in the PRD by the C2 hotspot rule; archive access is to be verified in Phase 3.
- [major] 5,509 records in the Test AOI belong to test fires but are not test IDs. Phase 8 must count them as burnt. Resolved in the PRD by the C1 evaluation label rule.
- [note] Leakage removes 340,504 records: 307,366 from seasons outside the study period, 24,688 pieces of test fires, and 8,450 others from in-scope seasons. One 2006-07 fire accounts for 204,988. This is not caused by generic fire keys.
- [minor] No tenure field exists, so the public/private statistic is missing. A tenure source must be added to the PRD before Phase 8.
- [minor] Fire sizes and seasons are uneven: one fire holds about 28% of the Victorian candidate area, and 2022-23 has one candidate. Handle in sampling and folds.
- [note] Development logs mention early checks on partial 2019-20 data. The committed code and outputs expose no test-fire attributes; the exploratory session itself cannot be verified.

## Required fixes (if FAIL)
None. Follow-up fixes are applied with this audit.

## PRD changes proposed
C1 evaluation labels, C2 fire end estimate, C5 Victoria-only rule, DEA Hotspots data source. Approved by Philip.

## Next
Confirm the follow-up fixes, then Phase 3/9 — Imagery access and areas.
