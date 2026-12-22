# CLAUDE.md

Guidance for Claude Code in this repo. Read `PRD.md` and this file at the start of every session.

## Working rules (from PRD.md)

- One prompt covers one phase (9 phases). A phase starts only after the previous one passes its audit gate.
- Every parameter lives in `configs/config.yaml`; code reads it via `victoria_burnt.config.load_config()`. No magic numbers in code.
- Scope changes go into `PRD.md` first (by Philip), then into code. Do not edit `PRD.md` from a phase prompt.
- The test set (East Gippsland 2019–20) is locked until Phase 8. Call `assert_test_unlocked(phase)` before touching any of its data.
- Split by fire event, never by pixel. Fires whose polygons intersect the test AOI are excluded from training and listed.
- Every hectare figure is computed in EPSG:3577.
- Raw and derived data are never committed.
- Logic goes in `src/victoria_burnt/`, exploration in `notebooks/`. Every phase leaves auditable artefacts (code, metrics JSON in `reports/metrics/`, figures in `reports/figures/`).
- English for code, comments, README and reports.
- Environment: conda env `victoria-burnt`, conda-forge only, pinned in `environment.yml` and `conda-osx-arm64.lock`. Do not add deep-learning libraries before the U-Net go/no-go (end of Phase 6).
- Planned burns are never used as positive labels.
- Every dropped fire is logged with its ID and reason in the phase report.
- Every phase report opens with "Phase x/9" and a 1–2 sentence DS purpose.
- Test-fire identification (from Phase 2): one dedicated function in src/victoria_burnt/labels.py may read the 2019–20 East Gippsland polygons, only to apply PRD C1. It returns only the test fire IDs, the Test AOI geometry (bounding box + 5 km buffer) and the IDs of fires excluded by the leakage rule, with reasons. It never returns, logs or saves test polygons or their attributes. A count of test IDs is allowed. No other statistics, plots or features of test fires before Phase 8. Dataset statistics, including null rates, are computed after test fires are removed.
- Ignore-mask exception (PRD C7): one dedicated function may read leakage-excluded records outside the Test AOI, and returns only a boolean ignore mask on a candidate fire's grid.

## Report template

Each phase writes `reports/phase_XX.md` with this structure, plus `reports/metrics/phase_XX.json`. Bug-fix-only reports skip the Phase header.

````markdown
# Phase x/9 — <name>

**DS purpose:** <1–2 sentences on what this DS step is for>

## What was done
- ...

## Artefacts produced
- `path/to/file` — what it is

## Metrics
| Metric | Value | Source |
| --- | --- | --- |
| ... | ... | `reports/metrics/phase_XX.json` → `key` |

Every number points to a file in `reports/`.

## Deviations from PRD
- None / what changed and why

## Open issues
- ...

## How to reproduce
```bash
<exact commands>
```
````
