# Phase 9/9 — Close-out before publishing

Check that the last line of this file reads "END OF FILE". If it does not, stop and tell Philip.

The auditor checked the files of commit f39859a. Phase 9 passes. Three small steps are left. Do not push.

1. Save the text between AUDIT START and AUDIT END as docs/audit/phase_09_audit.md. Copy this file to docs/phase_09_close.md if it is not there.
2. README and summary: on GitHub, a link to `docs/map/index.html` shows HTML code instead of the map. Link the map to `https://matthewphilip-quantlab.github.io/victoria-burnt-area-mapping/` in both files, near the top of the README too. Keep one sentence on opening the local file. If a test expects the old link, adapt only that link.
3. reports/phase_09.md: in "Fixes after the audit", say that the first review was made from the coder's report only, and that the audit of the files is docs/audit/phase_09_audit.md. Update open issue 1: the README links to the public address, which works once GitHub Pages is on.

Then commit, and run on that commit: all tests with the data present, `python scripts/recheck_scores.py`, and the relative link check. The public map address gives a 404 until Philip publishes; that is expected. If a check rewrites a file with only a new timestamp, restore the file. The working tree must be clean at the end.

Do not change any model, metric, result or frozen file. Do not push, create a remote or publish.

Finish with: the commit hash; tests passed, skipped and failed; the recheck result; broken relative links; git status.

=== AUDIT START ===
# Audit — Phase 9/9 — 2026-12-25

Verdict: PASS WITH NOTES. The repo may be published after the close-out commit.

Audited: the files of commit `f39859a`, without `reports/figures`, plus the log and the code diff since `4df28ef`.

## Checklist
- No result changed — ✅ — the 14 frozen code hashes and the model hash recomputed by the auditor, all equal. `configs/config.yaml` is unchanged and the score lock is closed. All 384 rows of the Phase 8 summaries recomputed from the counts: 0 differences.
- C14 count check — ✅ — `map_count_check.csv` has 48 rows and 0 differences. In the code, the check comes before any overlay is written.
- Map numbers — ✅ — IoU and area error of all six fires, model and baseline, equal the values recomputed from `counts.csv`. The class shares in the 12 error overlays differ from the counts by at most 0.12 percentage points.
- Map opens — ✅ — rendered by the auditor in headless Chrome, wide and narrow, with the default fire. The Leaflet integrity hashes match the published package. The base map could not be loaded in the auditor's environment.
- Limitations explained — ✅ — the README states the five fires, the 41.7%, the loss on the Snowy Complex, private land, light burns, label noise and the process flaw of Phase 8 Part A.
- Runs for someone else — ⚠️ — clean clone built and Phases 5, 6 and 8 reproduced, as reported; not run by the auditor. Only one Mac was tested. The downloads and the Phase 4 build were not tested again.
- Private information — ✅ — no old author name, home folder path, private email address, order number or key in the files. The history scan is as reported.
- License — ✅ — MIT for the code, CC BY 4.0 with attribution for the data and figures.
- Tests — ⚠️ — 265 passed on `4e3d6d1` as reported; not run by the auditor. They run again on the close-out commit.

## Findings
- [minor] The README linked the map to an HTML file, which GitHub shows as code. Fixed in the close-out.
- [minor] The first review of this phase was made from the coder's report, not from the files. This audit replaces it.
- [minor] The image download should be tried once from an empty folder when the DEA STAC catalogue is back.

## Required fixes (if FAIL)
None.

## PRD changes proposed
None.

## Next
Philip publishes the repo and turns on GitHub Pages. The project is then complete.
=== AUDIT END ===

END OF FILE
