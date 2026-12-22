# Phase 1/9 — Repo and environment setup

**DS purpose:** Make the project reproducible from day one. Every later number must be rebuildable from a clean clone with the same pinned environment, the same config and the same seed, and the test set must be protected in code before any data exists.

## What was done

**Repo inspection (before any change)**

| Item | Found | Action |
| --- | --- | --- |
| PRD | Present, but named `PRD .md` (space before the extension) | Renamed to `PRD.md`. Content not touched: SHA-256 `edb5196bae729c20d9dbe9df6b8b8dbdbbe63dbcdc8a095fbaf0b839c35b3566` before and after |
| `CLAUDE.md` | Missing | Created: working rules taken from the PRD, plus the report template |
| Git repo | None | `git init -b main`, no remote |
| Anything else | Nothing | — |

**Setup**

- Created the folder structure (`src/victoria_burnt/`, `notebooks/`, `configs/`, `data/{raw,interim,processed}/`, `reports/{metrics,figures}/`, `docs/audit/`, `tests/`, `scripts/`), with `.gitkeep` files in the empty folders.
- Pinned the environment (conda-forge only, `nodefaults`). I solved the 19 requested libraries plus `pip` and `setuptools` once, then pinned the exact versions into `environment.yml`. The explicit lock file (exact build, URL and md5 for each of the 295 conda packages) comes from `conda list --explicit --md5`. No deep-learning libraries.
- `configs/config.yaml` holds every PRD parameter from Task 4. `victoria_burnt.config.load_config()` loads it into frozen dataclasses. It rejects missing or unknown keys and wrong types (a bool is not accepted as an int), checks the season format, and resolves paths from the repo root, refusing any path outside it.
- `set_seed()` seeds python `random` and numpy's global RNG and returns a seeded `np.random.Generator`. With no argument it uses `seed` from the config.
- `assert_test_unlocked(phase)` raises `TestSetLockedError` unless `test_lock` is false **and** `phase >= 8`. It also rejects phase values that are not ints from 1 to 9. No data was downloaded or loaded.
- Added `.gitignore`, a README Setup section, `tests/test_config.py` (33 test cases), `scripts/smoke_test.py`, and `scripts/write_phase_01_metrics.py`, which builds the metrics JSON from the run outputs.
- **Rebuild check.** I removed the env, made a fresh `git clone` of the commit, recreated the env from the lock file, installed the package, then ran pytest and the smoke test inside the clone. The rebuilt env matches the lock file exactly (`conda list --explicit --md5` diff is empty).

## Artefacts produced

- `environment.yml`: pinned conda-forge spec
- `conda-osx-arm64.lock`: explicit osx-arm64 lock, 295 packages with md5
- `pyproject.toml`: package `victoria-burnt` (src layout, no pip dependencies) and pytest settings
- `configs/config.yaml`: all PRD parameters and paths
- `src/victoria_burnt/__init__.py`, `src/victoria_burnt/config.py`
- `tests/test_config.py`
- `scripts/smoke_test.py`, `scripts/write_phase_01_metrics.py`
- `.gitignore`, `README.md` (Setup section), `CLAUDE.md`
- `reports/phase_01.md` (this file), `reports/metrics/phase_01.json`

## Metrics

| Metric | Value | Source |
| --- | --- | --- |
| Python version | 3.12.16 | `reports/metrics/phase_01.json` → `python_version` |
| Pinned packages (21) match the installed versions | true | → `pinned_packages`, `pinned_match_installed` |
| Packages in the rebuilt env | 296 (295 conda + editable `victoria-burnt`) | → `n_packages_installed`; the 295 conda packages are listed in `conda-osx-arm64.lock` |
| GDAL version | 3.13.4 | → `native_libraries.GDAL` |
| PROJ version | 9.9.1 | → `native_libraries.PROJ` |
| pytest passed / failed / skipped | 33 / 0 / 0 | → `pytest` |
| pytest time | 0.16 s | → `pytest.time_seconds` |
| Smoke test exit code | 0 | → `smoke_test_exit_code` |
| Rebuild time (lock → env + package install) | 21.4 s | → `rebuild_seconds` |
| Code commit the numbers come from | `cce99f6ae6a9cd080fda49cafb11f68ec54203b8` | → `git_commit` |

pytest summary line from the rebuild run: `33 passed in 0.16s` (→ `pytest.summary_line`).

The JSON lists only the 21 pinned packages. The full package list (all 295 conda packages with build, URL and md5) is in the lock file, `conda-osx-arm64.lock`.

## Deviations from PRD

The PRD text itself is unchanged. Deviations from the Phase 1 prompt:

1. **PRD filename.** The file arrived as `PRD .md`. I renamed it to `PRD.md` so that the PRD, CLAUDE.md and the audit checks point at a real file. The bytes are identical (same SHA-256), and the file entered git under its new name.
2. **CLAUDE.md created, not appended to.** It did not exist, so there was nothing to preserve. Please review the working-rules section; it paraphrases the PRD.
3. **Lock tool.** I used `conda list --explicit --md5` instead of `conda-lock` (not installed), so no extra tool is needed. An explicit lock does not record pip packages, so the editable install of the project is a separate, documented step.
4. **Extra pins.** I added `pip` and `setuptools` so that `pip install --no-build-isolation -e .` works from the lock file without reaching PyPI.
5. **Config shape.** The 30-day rule is stored as `imagery_window_days: 30` plus an `imagery_anchors` mapping (`pre: start_date`, `post: end_date`, `post_fallback: start_date`), so C2 is explicit in the config.
6. **The test-phase threshold is in code, not in the config.** `TEST_PHASE = 8` in `config.py` is deliberate: the guard must not be loosened by editing the config. Only `test_lock` is a config switch.
7. **Two commits.** The metrics JSON cannot contain the hash of its own commit. `git_commit` is therefore the code commit the checks ran against (`cce99f6`), and the report and metrics were first committed in the commit after it.
8. **Corrections after the audit** (`docs/audit/phase_01_audit.md`). The GDAL version, PROJ version and pytest time were in this report but not in `phase_01.json`. The metrics script now reads them from the smoke test and pytest output. The JSON was regenerated from the saved output of the same rebuild run (`cce99f6`), so no earlier number changed except `generated_utc`.

## Open issues

- **Rebuild time used a warm conda package cache.** The 21.4 s includes no downloads. On a new machine, a cold-cache rebuild will take longer.
- **The lock file covers osx-arm64 only, and `environment.yml` is untested as a full build on any platform.** Other platforms have to use `environment.yml`, but it was only solved as a dry run on osx-arm64. No environment has been built from it, and its `pip install -e .` step is untested. That step uses pip build isolation, so it is expected to fetch `setuptools` from PyPI. To be checked by Phase 9.
- **No remote yet.** The local folder is called `Victoria Burnt Mapping Satellite`. The PRD's repo name `victoria-burnt-area-mapping` applies when the GitHub repo is created; creating it and pushing is Philip's call.
- PRD open items are unchanged: the training and validation fire list (Phase 2) and the U-Net go/no-go (Phase 6).

## How to reproduce

The rebuild check as run (`<repo>` = the local repo path):

```bash
conda env remove -y -n victoria-burnt
git clone <repo> victoria-burnt-area-mapping && cd victoria-burnt-area-mapping
conda create -y -n victoria-burnt --file conda-osx-arm64.lock
conda run -n victoria-burnt python -m pip install --no-deps --no-build-isolation -e .
conda run -n victoria-burnt python -m pytest
conda run -n victoria-burnt python scripts/smoke_test.py
```

Check that the rebuilt env matches the lock, and that PRD.md is unchanged:

```bash
conda list -n victoria-burnt --explicit --md5 | diff - conda-osx-arm64.lock
shasum -a 256 PRD.md   # edb5196bae729c20d9dbe9df6b8b8dbdbbe63dbcdc8a095fbaf0b839c35b3566
git diff --stat cce99f6 -- PRD.md   # empty
```

Regenerate the metrics JSON (inputs come from the commands above):

```bash
conda list -n victoria-burnt --json > conda_list.json
conda run -n victoria-burnt python -m pytest --junitxml=junit.xml > pytest.txt
conda run -n victoria-burnt python scripts/smoke_test.py > smoke.txt; echo $?   # smoke exit code
conda run -n victoria-burnt python scripts/write_phase_01_metrics.py \
  --conda-list-json conda_list.json --junit-xml junit.xml \
  --pytest-output pytest.txt --smoke-output smoke.txt \
  --smoke-exit-code 0 --rebuild-seconds <seconds> --git-commit "$(git rev-parse HEAD)"
```
