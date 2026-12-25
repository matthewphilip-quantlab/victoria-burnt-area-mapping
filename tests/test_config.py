"""Phase 1 checks: config matches the PRD, paths stay in the repo, both locks work."""

from __future__ import annotations

import random
from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest
import yaml

from victoria_burnt.config import (
    ConfigError,
    TestSetLockedError,
    assert_scores_unlocked,
    assert_test_unlocked,
    find_repo_root,
    load_config,
    set_seed,
)

REPO_ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture()
def cfg():
    return load_config()


# Values copied from PRD.md (Scope, Decision log, Clarifications C1-C5).
# They are written out here on purpose: the test fails if config.yaml drifts from the PRD.
def test_config_matches_prd(cfg):
    assert cfg.seed == 42
    assert cfg.min_fire_area_ha == 500
    assert cfg.min_share_in_victoria_pct == 50
    assert cfg.imagery_window_days == 30
    assert cfg.imagery_anchors.pre == "start_date"
    assert cfg.imagery_anchors.post == "hotspot_end_date"
    assert cfg.imagery_anchors.post_fallback == "start_date"
    assert cfg.hotspot_end_date.buffer_m == 1000
    assert cfg.hotspot_end_date.max_gap_days == 14
    assert cfg.report_size_classes_ha[0] == cfg.min_fire_area_ha
    assert cfg.grey_zone_m == 40
    assert cfg.resolution_m == 20
    assert cfg.grey_zone_m == 2 * cfg.resolution_m  # PRD: 40 m = 2 pixels
    assert cfg.area_crs == "EPSG:3577"
    assert cfg.fire_seasons.first == "2016-17"
    assert cfg.fire_seasons.last == "2023-24"
    assert cfg.test.season == "2019-20"
    assert cfg.test.lga == "East Gippsland"
    assert cfg.test.polygon_rule == "intersects"
    assert cfg.test.aoi_buffer_m == 5000


def test_paths_resolve_inside_repo(cfg):
    assert cfg.repo_root == REPO_ROOT == find_repo_root()
    expected = {
        "raw": "data/raw",
        "interim": "data/interim",
        "processed": "data/processed",
        "reports": "reports",
        "metrics": "reports/metrics",
        "figures": "reports/figures",
    }
    for name, rel in expected.items():
        path = getattr(cfg.paths, name)
        assert path.is_absolute()
        assert path.is_relative_to(REPO_ROOT), f"{name} escapes the repo: {path}"
        assert path == (REPO_ROOT / rel).resolve()
        assert path.is_dir(), f"{name} folder is missing: {path}"


def _write_config(tmp_path: Path, **overrides) -> Path:
    data = yaml.safe_load((REPO_ROOT / "configs" / "config.yaml").read_text())
    for key, value in overrides.items():
        section, _, sub = key.partition(".")
        if sub:
            data[section][sub] = value
        else:
            data[section] = value
    path = tmp_path / "config.yaml"
    path.write_text(yaml.safe_dump(data))
    return path


def test_path_outside_repo_is_rejected(tmp_path):
    with pytest.raises(ConfigError, match="outside the repo"):
        load_config(_write_config(tmp_path, **{"paths.raw": "../outside"}))


@pytest.mark.parametrize(
    "overrides",
    [
        {"seed": "42"},
        {"seed": True},
        {"test_lock": "false"},
        {"fire_seasons.first": "2016-2017"},
        {"min_share_in_victoria_pct": "50"},
        {"hotspot_end_date.buffer_m": 1000.5},
        {"hotspot_end_date.max_gap_days": True},
        {"unexpected_key": 1},
    ],
)
def test_invalid_config_is_rejected(tmp_path, overrides):
    with pytest.raises(ConfigError):
        load_config(_write_config(tmp_path, **overrides))


@pytest.mark.parametrize("phase", range(1, 8))
@pytest.mark.parametrize("test_lock", [True, False])
def test_test_set_locked_before_phase_8(cfg, phase, test_lock):
    with pytest.raises(TestSetLockedError):
        assert_test_unlocked(phase, replace(cfg, test_lock=test_lock))


@pytest.mark.parametrize("phase", [8, 9])
def test_test_set_locked_while_test_lock_true(cfg, phase):
    with pytest.raises(TestSetLockedError, match="test_lock is true"):
        assert_test_unlocked(phase, replace(cfg, test_lock=True))


def test_committed_config_opens_the_test_data_for_phase_8_only():
    # test_lock was set to false in Phase 8 Part A. Earlier phases are still refused.
    for phase in range(1, 8):
        with pytest.raises(TestSetLockedError):
            assert_test_unlocked(phase)
    assert_test_unlocked(8)


def test_committed_config_keeps_the_scores_locked(cfg):
    # Part A: the test data may be built, but no method may be scored on them.
    assert cfg.evaluation.scores_locked is True
    with pytest.raises(TestSetLockedError):
        assert_scores_unlocked(8, cfg)


@pytest.mark.parametrize("phase", [8, 9])
def test_test_set_opens_only_when_unlocked_in_phase_8_or_later(cfg, phase):
    assert_test_unlocked(phase, replace(cfg, test_lock=False))  # must not raise


@pytest.mark.parametrize("phase", [0, 10, "8", 8.0, True])
def test_invalid_phase_is_rejected(cfg, phase):
    with pytest.raises(ValueError):
        assert_test_unlocked(phase, replace(cfg, test_lock=False))


def test_set_seed_is_deterministic(cfg):
    rng_a = set_seed()
    legacy_a, py_a, gen_a = np.random.rand(5), random.random(), rng_a.random(5)
    rng_b = set_seed()
    legacy_b, py_b, gen_b = np.random.rand(5), random.random(), rng_b.random(5)
    np.testing.assert_array_equal(legacy_a, legacy_b)
    np.testing.assert_array_equal(gen_a, gen_b)
    assert py_a == py_b

    # Default seed comes from config.yaml.
    set_seed(cfg.seed)
    np.testing.assert_array_equal(np.random.rand(5), legacy_a)
