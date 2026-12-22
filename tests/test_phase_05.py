"""Phase 5 checks: metric formulas, the C9 protocol, and the committed baseline tables."""

from __future__ import annotations

import importlib.util
import json
from dataclasses import replace

import numpy as np
import pandas as pd
import pytest
import shapely

from victoria_burnt import baseline, dataset
from victoria_burnt.baseline import COUNTS, BaselineError
from victoria_burnt.config import ConfigError, load_config
from victoria_burnt.rasterise import BURNT, IGNORE, UNBURNT

CFG = load_config()
GRID = baseline.thresholds(CFG)


def test_parameters_match_c9():
    assert (CFG.baseline.threshold_min, CFG.baseline.threshold_max, CFG.baseline.threshold_step) == (-0.20, 0.80, 0.01)
    assert len(GRID) == 101 and (GRID[0], GRID[-1]) == (-0.2, 0.8)
    assert GRID.tolist() == [round(value, 2) for value in GRID.tolist()]
    assert CFG.baseline.reference_thresholds == [0.10, 0.27]
    with pytest.raises(ConfigError, match="baseline"):
        replace(CFG.baseline, threshold_min=0.9)


# --- counts and metrics -----------------------------------------------------------------------

LABEL = np.array([[BURNT, BURNT, BURNT, BURNT], [UNBURNT, UNBURNT, UNBURNT, IGNORE]], dtype="uint8")
DNBR = np.array([[0.50, 0.30, 0.20, -0.10], [0.40, 0.00, -0.30, 0.90]], dtype="float32")


def test_counts_and_metrics_by_hand():
    counts = baseline.confusion_counts(LABEL, DNBR, np.array([0.1, 0.25]))
    assert counts.tolist() == [[3, 1, 1, 2], [2, 1, 2, 2]]
    out = baseline.scores(counts)
    np.testing.assert_allclose(out["iou"], [3 / 5, 2 / 5])
    np.testing.assert_allclose(out["f1"], [6 / 8, 4 / 7])
    np.testing.assert_allclose(out["precision"], [3 / 4, 2 / 3])
    np.testing.assert_allclose(out["recall"], [3 / 4, 2 / 4])


def test_metrics_without_any_prediction():
    out = baseline.scores(np.array([0, 0, 5, 7]))
    assert (out["iou"], out["f1"], out["recall"]) == (0, 0, 0) and np.isnan(out["precision"])


def test_ignored_pixels_never_count():
    grid = np.array([0.1, 0.25])
    expected = baseline.confusion_counts(LABEL, DNBR, grid)
    for value in (-5, 5, np.nan, np.inf):
        changed = np.where(LABEL == IGNORE, np.float32(value), DNBR)
        assert (baseline.confusion_counts(LABEL, changed, grid) == expected).all()
    assert (expected.sum(axis=1) == (LABEL != IGNORE).sum()).all()
    with pytest.raises(BaselineError, match="no dNBR"):
        baseline.confusion_counts(LABEL, np.where(LABEL == BURNT, np.float32(np.nan), DNBR), grid)


def test_a_value_equal_to_the_threshold_is_not_burnt():
    dnbr = GRID.astype("float32")
    counts = baseline.confusion_counts(np.full(dnbr.shape, BURNT), dnbr, GRID)
    assert counts[:, 0].tolist() == list(range(len(GRID) - 1, -1, -1))


def test_counts_equal_a_direct_count_at_every_threshold():
    rng = np.random.default_rng(CFG.seed)
    label = rng.choice([BURNT, UNBURNT, IGNORE], (60, 70)).astype("uint8")
    dnbr = rng.normal(0.2, 0.3, label.shape).astype("float32")
    for t, row in zip(GRID, baseline.confusion_counts(label, dnbr, GRID), strict=True):
        above = dnbr > np.float32(t)
        assert row.tolist() == [(a & (label == v)).sum() for a, v in ((above, BURNT), (above, UNBURNT), (~above, BURNT), (~above, UNBURNT))]


def test_everything_burnt_and_hectares():
    counts = baseline.confusion_counts(LABEL, DNBR, np.array([0.25]))
    assert baseline.everything_burnt(counts).tolist() == [[4, 3, 0, 0]]
    row = baseline.fire_scores(["F"], counts, CFG).iloc[0]
    assert (row["label_ha"], row["predicted_ha"]) == pytest.approx((4 * 0.04, 3 * 0.04))
    assert (row["difference_ha"], row["difference_pct"]) == pytest.approx((-0.04, -25))


# --- C9 protocol ------------------------------------------------------------------------------


def iou_counts(curves) -> np.ndarray:
    """Counts of fires with 100 burnt pixels, no false positives and the given IoU, in percent, per threshold."""
    tp = np.asarray(curves)
    return np.stack([tp, np.zeros_like(tp), 100 - tp, np.full_like(tp, 100)], axis=-1)


def test_ties_take_the_lowest_threshold():
    grid = np.arange(6) / 10
    assert baseline.best_threshold(iou_counts([[0, 50, 80, 80, 80, 0]]), grid, CFG) == 2
    # The means of thresholds 1 to 3 are equal, but their sums are rounded differently.
    curves = np.array([[0, 10, 20, 70, 1, 0], [0, 20, 70, 10, 1, 0], [0, 70, 10, 20, 1, 0]])
    assert baseline.best_threshold(iou_counts(curves), grid, CFG) == 1


def test_the_mean_per_fire_decides_not_the_pooled_pixels():
    small = iou_counts([[0, 90, 40, 0], [0, 90, 40, 0]])
    large = 1000 * iou_counts([[0, 50, 90, 0]])
    assert baseline.best_threshold(np.concatenate([small, large]), np.arange(4) / 10, CFG) == 1


@pytest.mark.parametrize("curve", [[90, 50, 10], [10, 50, 90]])
def test_a_threshold_at_the_edge_of_the_range_stops_the_run(curve):
    with pytest.raises(BaselineError, match="edge of the search range"):
        baseline.best_threshold(iou_counts([curve]), np.arange(3) / 10, CFG)


def synthetic_fires() -> tuple[list[np.ndarray], list[np.ndarray], np.ndarray]:
    """Ten fires of 400 pixels, two per fold, with a dNBR signal that differs between fires."""
    rng = np.random.default_rng(CFG.seed)
    labels = [rng.choice([BURNT, UNBURNT, IGNORE], (20, 20), p=[0.4, 0.5, 0.1]).astype("uint8") for _ in range(10)]
    dnbr = [(rng.normal(0, 0.05, (20, 20)) + (label == BURNT) * (0.1 + 0.04 * i)).astype("float32") for i, label in enumerate(labels)]
    return labels, dnbr, np.repeat(np.arange(1, 6), 2)


def test_pixels_of_a_held_out_fire_never_change_its_threshold():
    labels, dnbr, folds = synthetic_fires()
    tune = lambda values: baseline.cross_validate(  # noqa: E731
        np.stack([baseline.confusion_counts(a, b, GRID) for a, b in zip(labels, values, strict=True)]), folds, GRID, CFG
    )
    before, others_changed = tune(dnbr), 0
    for i, fold in enumerate(folds):
        changed = [*dnbr[:i], 0.6 - dnbr[i], *dnbr[i + 1 :]]  # burnt and unburnt swap places
        after = tune(changed)
        assert after[fold] == before[fold]
        others_changed += any(after[other] != before[other] for other in before if other != fold)
    assert others_changed  # the change is strong enough to move the thresholds it is allowed to move


def test_every_fire_needs_one_known_fold():
    counts = np.repeat(iou_counts([[0, 90, 0]]), 5, axis=0)
    assert baseline.cross_validate(counts, np.arange(1, 6), np.arange(3) / 10, CFG) == dict.fromkeys(range(1, 6), 1)
    for folds in ([1, 2, 3, 4, 4], [1, 2, 3, 4, 6], [1, 2, 3, 4]):
        with pytest.raises(BaselineError, match="fold"):
            baseline.cross_validate(counts, np.array(folds), np.arange(3) / 10, CFG)


def test_error_classes_follow_the_counts():
    classes = baseline.error_classes(LABEL, DNBR, 0.25)
    assert classes.tolist() == [[1, 1, 3, 3], [2, 0, 0, 4]]


def test_traced_edges():
    stairs = shapely.Polygon([(0, 0), (30, 0), (30, 10), (20, 10), (20, 20), (0, 20)])
    assert baseline.traced_edge_share(stairs, CFG) == 100
    assert baseline.traced_edge_share(shapely.Point(0, 0).buffer(107), CFG) < 10


# --- real outputs -----------------------------------------------------------------------------

TABLES = CFG.paths.reports / "phase_05"
PHASE_4 = CFG.paths.reports / "phase_04"


@pytest.fixture(scope="module")
def tables():
    if not (TABLES / "high_iou_check.csv").exists():
        pytest.skip("Phase 5 tables are not built yet")
    return {path.stem: pd.read_csv(path) for path in TABLES.glob("*.csv")}


@pytest.fixture(scope="module")
def metrics():
    return json.loads((CFG.paths.metrics / "phase_05.json").read_text())


@pytest.fixture(scope="module")
def saved_counts(tables):
    """Fire IDs, folds and the committed counts as (fire, threshold, 4)."""
    folds = pd.read_csv(PHASE_4 / "folds.csv").set_index("fire_id")["fold"]
    table = tables["threshold_counts"]
    ids = table["fire_id"].unique()
    counts = table[COUNTS].to_numpy().reshape(len(ids), len(GRID), len(COUNTS))
    assert (table["fire_id"].to_numpy() == np.repeat(ids, len(GRID))).all() and (table["threshold"] == np.tile(GRID, len(ids))).all()
    return ids, folds[ids].to_numpy(), counts


def test_every_fire_has_exactly_one_held_out_score(tables):
    folds = pd.read_csv(PHASE_4 / "folds.csv").set_index("fire_id")["fold"]
    scored = tables["fire_metrics"]
    assert len(scored) == 45 and scored["fire_id"].is_unique and set(scored["fire_id"]) == set(folds.index)
    assert (scored["fold"].to_numpy() == folds[scored["fire_id"]].to_numpy()).all()
    assert scored[["iou", "f1", "precision", "recall"]].notna().all().all()
    by_fold = tables["fold_thresholds"].set_index("fold")["threshold"]
    assert (scored["threshold"].to_numpy() == by_fold[scored["fold"]].to_numpy()).all()


def test_counts_equal_the_valid_pixels_of_phase_4(tables, saved_counts):
    ids, _, counts = saved_counts
    summary = pd.read_csv(PHASE_4 / "dataset_summary.csv").set_index("fire_id")
    tp, fp, fn, tn = np.moveaxis(counts, -1, 0)
    assert ((tp + fn).T == summary.loc[ids, "burnt"].to_numpy()).all()
    assert ((fp + tn).T == summary.loc[ids, "unburnt"].to_numpy()).all()
    scored = tables["fire_metrics"].set_index("fire_id")
    assert (scored[COUNTS].sum(axis=1) == summary.loc[scored.index, ["burnt", "unburnt"]].sum(axis=1)).all()


def test_saved_thresholds_and_scores_follow_c9(tables, metrics, saved_counts):
    ids, folds, counts = saved_counts
    chosen = baseline.cross_validate(counts, folds, GRID, CFG)
    assert {fold: GRID[i] for fold, i in chosen.items()} == tables["fold_thresholds"].set_index("fold")["threshold"].to_dict()
    held_out = baseline.fire_scores(list(ids), counts[np.arange(len(ids)), [chosen[f] for f in folds]], CFG)
    scored = tables["fire_metrics"].set_index("fire_id").loc[ids]
    assert (held_out[COUNTS].to_numpy() == scored[COUNTS].to_numpy()).all()
    np.testing.assert_allclose(held_out["iou"], scored["iou"], atol=5.1e-5)
    assert metrics["validation"]["mean_iou"] == round(held_out["iou"].mean(), 4)
    final = baseline.best_threshold(counts, GRID, CFG)
    assert metrics["frozen_baseline_for_phase_8"]["threshold"] == GRID[final]
    for threshold in (*metrics["fold_thresholds"]["by_fold"].values(), GRID[final]):
        assert GRID[0] < threshold < GRID[-1]


def test_real_thresholds_ignore_the_held_out_fire(saved_counts):
    _, folds, counts = saved_counts
    before = baseline.cross_validate(counts, folds, GRID, CFG)
    for i, fold in enumerate(folds):
        changed = counts.copy()
        changed[i] = counts[i][:, [2, 3, 0, 1]]  # every prediction of this fire is reversed
        assert baseline.cross_validate(changed, folds, GRID, CFG)[fold] == before[fold]


def test_references_use_the_same_pixels(tables, saved_counts):
    ids, _, counts = saved_counts
    for name, rows in tables["reference_metrics"].groupby("reference"):
        rows = rows.set_index("fire_id").loc[ids]
        if name == baseline.EVERYTHING_BURNT:
            expected = baseline.everything_burnt(counts[:, 0])
        else:
            expected = counts[:, np.flatnonzero(GRID == float(name.removeprefix("dnbr_above_"))).item()]
        assert (rows[COUNTS].to_numpy() == expected).all(), name
    assert tables["reference_metrics"]["reference"].nunique() == 3


def test_every_high_score_was_investigated(tables, metrics):
    check = tables["high_iou_check"].set_index("fire_id")
    high = check.index[check["iou"] > CFG.baseline.suspicious_iou]
    assert set(high) == set(metrics["validation"]["fires_above_suspicious_iou"])
    assert ((check["iou"] - check["recount_iou"]).abs() < 1e-3).all()
    assert check["label_method"].notna().all()


def test_error_maps_exist(metrics):
    review = metrics["error_review"]
    assert len(review["lowest_iou"]) == CFG.baseline.n_lowest_iou and len(review["low_dnbr_difference"]) == 3
    folder = CFG.paths.figures / "phase_05"
    names = {f"errors_{fire_id}.jpg" for fire_id in {*review["lowest_iou"], *review["low_dnbr_difference"]}}
    assert {path.name for path in folder.iterdir()} == names | {"threshold_curve.png", "fire_iou.png"}


def test_saved_counts_come_from_the_saved_pixels(saved_counts):
    ids, _, counts = saved_counts
    if not all(dataset.dataset_paths(fire_id, CFG).features.exists() for fire_id in ids):
        pytest.skip("data/processed is not built; run scripts/run_phase_04.py --step build")
    for fire_id, expected in zip(ids, counts, strict=True):
        label, _ = dataset.read_labels(fire_id, CFG)
        assert (baseline.confusion_counts(label, dataset.read_features(fire_id, ["dnbr"], CFG)[0], GRID) == expected).all(), fire_id


def test_run_script_imports():
    spec = importlib.util.spec_from_file_location("run_phase_05", CFG.repo_root / "scripts" / "run_phase_05.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    assert callable(module.run)
