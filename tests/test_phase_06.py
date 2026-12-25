"""Phase 6 checks: sampling, the nested selection of C10, leakage, and the committed model tables."""

from __future__ import annotations

import hashlib
import importlib.util
import json
from dataclasses import replace

import numpy as np
import pandas as pd
import pytest

from victoria_burnt import baseline, dataset, model
from victoria_burnt.baseline import COUNTS
from victoria_burnt.config import ConfigError, load_config
from victoria_burnt.features import feature_names
from victoria_burnt.model import ModelError
from victoria_burnt.rasterise import BURNT, IGNORE, UNBURNT

CFG = load_config()
GRID = model.thresholds(CFG)


def load_script():
    spec = importlib.util.spec_from_file_location("run_phase_06", CFG.repo_root / "scripts" / "run_phase_06.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


SCRIPT = load_script()


def test_parameters_match_c10():
    spec = CFG.model
    assert (spec.sample_burnt_per_fire, spec.sample_unburnt_per_fire) == (5000, 5000)
    assert spec.inner_score_pixels_per_fire <= 20000
    assert len(GRID) == 91 and (GRID[0], GRID[-1]) == (0.05, 0.95)
    assert len(spec.candidates) <= 6 and {c["family"] for c in spec.candidates} == {model.FOREST, model.BOOSTING}
    assert (spec.targets.mean_iou_above, spec.targets.min_wins, spec.targets.pooled_iou_above) == (0.823, 30, 0.775)
    with pytest.raises(ConfigError, match="candidates"):
        replace(spec, candidates=[*spec.candidates, *spec.candidates])
    with pytest.raises(ConfigError, match="candidates"):
        replace(spec, candidates=[{"name": "u", "family": "unet", "params": {}}])


def test_no_forbidden_feature():
    names = feature_names(CFG)
    assert len(names) == len(set(names)) == 39
    allowed = {*CFG.imagery.bands, *CFG.features.indices}
    for name in names:
        plain = next(name.removeprefix(p) for p in ("pre_", "post_", "d_", "d") if name.startswith(p) and name.removeprefix(p) in allowed)
        assert plain in allowed
        assert not any(word in name for word in ("fire", "fold", "date", "season", "lon", "lat", "row", "col", "_x", "_y", "lga", "area"))


# --- sampling ---------------------------------------------------------------------------------


def random_label(shape=(200, 300), p=(0.2, 0.6, 0.2), seed=0):
    return np.random.default_rng(seed).choice([BURNT, UNBURNT, IGNORE], shape, p=p).astype("uint8").ravel()


def test_every_fire_gives_the_same_number_of_pixels_and_none_is_ignored():
    for i, p in enumerate([(0.1, 0.8, 0.1), (0.8, 0.1, 0.1), (0.3, 0.3, 0.4)]):
        label = random_label(p=p, seed=i)
        chosen = model.draw_training(label, f"F{i}", CFG)
        assert len(chosen) == len(set(chosen)) == 10000
        assert [(label[chosen] == v).sum() for v in (BURNT, UNBURNT, IGNORE)] == [5000, 5000, 0]
        inner = model.draw_inner(label, f"F{i}", CFG)
        assert len(inner) == len(set(inner)) == 20000 and (label[inner] != IGNORE).all()
        assert (label[inner] == BURNT).mean() == pytest.approx(p[0] / (p[0] + p[1]), abs=0.02)


def test_the_sample_depends_only_on_the_seed_and_the_fire():
    label = random_label()
    first = model.draw_training(label, "A", CFG)
    assert (first == model.draw_training(label, "A", CFG)).all()
    assert (first != model.draw_training(label, "B", CFG)).any()
    assert (first != model.draw_training(label, "A", replace(CFG, seed=1))).any()


def test_a_fire_with_too_few_pixels_stops_the_run():
    with pytest.raises(ModelError, match="5000 needed"):
        model.draw_training(random_label(shape=(100, 100)), "A", CFG)


def test_missing_features_stop_the_run():
    features = np.zeros((3, 2, 2), dtype="float32")
    features[1, 0, 1] = np.nan
    assert model.take(features, np.array([0, 2, 3])).shape == (3, 3)
    with pytest.raises(ModelError, match="missing"):
        model.take(features, np.array([1]))


# --- nested selection and leakage -------------------------------------------------------------

TINY = replace(
    CFG,
    model=replace(
        CFG.model,
        candidates=[
            {"name": "rf_a", "family": model.FOREST, "params": {"n_estimators": 8, "min_samples_leaf": 3}},
            {"name": "rf_b", "family": model.FOREST, "params": {"n_estimators": 8, "min_samples_leaf": 60}},
            {"name": "gb_a", "family": model.BOOSTING, "params": {"n_estimators": 10, "num_leaves": 4, "min_child_samples": 10}},
            {"name": "gb_b", "family": model.BOOSTING, "params": {"n_estimators": 25, "num_leaves": 15, "min_child_samples": 5}},
        ],
    ),
)


def synthetic_samples() -> list[model.Sample]:
    """Ten fires, two per fold. The strength and the direction of the signal differ between fires."""
    rng, out = np.random.default_rng(CFG.seed), []
    for i, fold in enumerate(np.repeat(np.arange(1, 6), 2)):
        parts = []
        for n in (120, 200):
            y = np.tile([BURNT, UNBURNT], n // 2).astype("uint8")
            x = rng.normal(size=(n, 39)).astype("float32")
            x[:, :6] += (y[:, None] == BURNT) * (0.4 + 0.15 * i) + 0.1 * i
            parts += [x, y]
        out.append(model.Sample(f"F{i}", int(fold), *parts))
    return out


def scramble(sample: model.Sample) -> model.Sample:
    return replace(sample, train_x=-3 * sample.train_x + 1, train_y=1 - sample.train_y, inner_x=5 - sample.inner_x, inner_y=1 - sample.inner_y)


def outcome(samples, fold, probe):
    """Chosen candidates and thresholds of an outer fold, and what the refitted models predict for ``probe``."""
    fits = SCRIPT.Fits(samples, TINY, save=False)
    _, chosen = SCRIPT.choose(fits, fold, TINY)
    fitted = {c.candidate: fits.fit(c.candidate, frozenset({fold})) for c in chosen.values()}
    return {k: (c.candidate, c.threshold, c.mean_iou) for k, c in chosen.items()}, {c: model.probability(m, probe) for c, m in fitted.items()}


def test_a_held_out_fire_never_changes_its_candidate_threshold_or_model():
    samples = synthetic_samples()
    probe = np.random.default_rng(1).normal(size=(500, 39)).astype("float32")
    before, others_changed = {fold: outcome(samples, fold, probe) for fold in range(1, 6)}, 0
    for i, sample in enumerate(samples):
        changed = [*samples[:i], scramble(sample), *samples[i + 1 :]]
        choice, predicted = outcome(changed, sample.fold, probe)
        assert choice == before[sample.fold][0]
        assert predicted.keys() == before[sample.fold][1].keys()
        assert all((values == before[sample.fold][1][c]).all() for c, values in predicted.items())
        others_changed += outcome(changed, sample.fold % 5 + 1, probe)[0] != before[sample.fold % 5 + 1][0]
    assert others_changed  # the change is strong enough to be noticed where it is allowed


def test_each_inner_score_comes_from_a_fit_without_that_fold_and_the_outer_fold():
    samples, asked = synthetic_samples(), []

    def counts_of(candidate, left_out, fold):
        asked.append((candidate, left_out, fold))
        return {s.fire_id: np.tile([5, 1, 1, 5], (len(GRID), 1)) for s in samples if s.fold == fold}

    curves = model.selection_curves(samples, 2, counts_of, TINY)
    assert curves.shape == (4, len(GRID)) and np.allclose(curves, 5 / 7)
    assert set(asked) == {(c, frozenset({2, j}), j) for c in range(4) for j in (1, 3, 4, 5)}
    asked.clear()
    model.selection_curves(samples, None, counts_of, TINY)
    assert set(asked) == {(c, frozenset({j}), j) for c in range(4) for j in range(1, 6)}


def test_a_fit_uses_no_pixel_of_a_left_out_fold_and_no_ignored_pixel():
    samples = synthetic_samples()
    broken = [replace(s, train_y=np.full_like(s.train_y, IGNORE)) if s.fold == 3 else s for s in samples]
    for candidate in TINY.model.candidates:
        model.fit(candidate, broken, frozenset({3}), TINY)
        with pytest.raises(ModelError, match="ignored"):
            model.fit(candidate, broken, frozenset({2}), TINY)


def test_the_same_fold_twice_gives_identical_counts():
    first, second = (SCRIPT.Fits(synthetic_samples(), TINY, save=False) for _ in range(2))
    for candidate in range(4):
        a, b = (fits.counts_of(candidate, frozenset({1, 4}), 4) for fits in (first, second))
        assert a.keys() == b.keys() and all((a[k] == b[k]).all() for k in a)


def test_ties_take_the_first_candidate_then_the_lowest_threshold():
    curves = np.array([[0.1, 0.5, 0.5, 0.2], [0.5, 0.5, 0.1, 0.1], [0.1, 0.2, 0.6, 0.6]])
    for allowed, expected in (([0, 1], (0, 1)), ([1], (1, 0)), ([0, 1, 2], (2, 2))):
        choice = model.select(curves, allowed, CFG)
        assert (choice.candidate, choice.threshold) == expected
    assert model.selections(TINY) == {"all": [0, 1, 2, 3], model.FOREST: [0, 1], model.BOOSTING: [2, 3]}


def test_saved_models_predict_the_same(tmp_path):
    samples, probe = synthetic_samples(), np.random.default_rng(2).normal(size=(300, 39)).astype("float32")
    for candidate, suffix in ((TINY.model.candidates[0], ".joblib"), (TINY.model.candidates[3], ".txt")):
        paths = []
        for name in ("a", "b"):
            fitted = model.fit(candidate, samples, frozenset(), TINY)
            paths.append(model.save_model(fitted, tmp_path / name))
            assert paths[-1].suffix == suffix
            assert (model.probability(model.load_model(paths[-1]), probe) == model.probability(fitted, probe)).all()
        assert paths[0].read_bytes() == paths[1].read_bytes()


# --- comparison, importance and evidence ------------------------------------------------------


def test_the_bootstrap_resamples_groups():
    assert model.bootstrap_mean(np.full(6, 0.25), np.array(list("aabbcc")), CFG) == pytest.approx((0.25, 0.25))
    difference = np.array([1.0] * 10 + [0.0] * 10)
    whole = model.bootstrap_mean(difference, np.repeat(["a", "b"], 10), CFG)
    assert whole == (0, 1)  # two groups: a resample can hold only one of them
    single = model.bootstrap_mean(difference, np.arange(20).astype(str), CFG)
    assert 0.2 < single[0] < 0.5 < single[1] < 0.8


def test_importance_groups_cover_every_feature_once():
    names, groups = feature_names(CFG), model.importance_groups(CFG)
    assert {k: len(v) for k, v in groups["band"].items()} == {"visible": 9, "red_edge": 9, "nir": 6, "swir": 6, "nbr": 3, "ndvi": 3, "ndmi": 3}
    assert {k: len(v) for k, v in groups["image"].items()} == {"pre": 13, "post": 13, "change": 13}
    assert [names[i] for i in groups["band"]["nbr"]] == ["pre_nbr", "post_nbr", "dnbr"]
    assert "d_nbart_blue" in [names[i] for i in groups["image"]["change"]]


def test_shuffling_a_useless_group_costs_nothing():
    samples = synthetic_samples()
    fitted = model.fit(TINY.model.candidates[3], samples, frozenset({5}), TINY)
    rows = pd.DataFrame(model.permutation_importance(fitted, 0.5, samples[-1], TINY)).set_index("group")["iou_loss"]
    assert rows["pre"] > 0.05  # features 0 to 5 carry the signal and are bands of the image before the fire
    assert abs(rows["ndvi"]) < 0.05


def test_majority_filter_equals_a_direct_count():
    rng = np.random.default_rng(3)
    burnt, valid = rng.random((23, 31)) < 0.5, rng.random((23, 31)) < 0.8
    out = model.majority_filter(burnt, valid, 5)
    for y, x in np.ndindex(burnt.shape):
        window = (slice(max(0, y - 2), y + 3), slice(max(0, x - 2), x + 3))
        votes, n = (burnt & valid)[window].sum(), valid[window].sum()
        expected = valid[y, x] and (burnt[y, x] if 2 * votes == n else 2 * votes > n)
        assert out[y, x] == expected


def test_error_patches_by_hand():
    label = np.full((60, 60), UNBURNT, dtype="uint8")
    label[:20] = BURNT  # 1,200 pixels
    burnt = label == BURNT
    burnt[0, 0] = False  # one missed pixel: 0.04 ha
    burnt[30:40, 0:10] = True  # 100 false positives: 4 ha
    burnt[40, 10] = True  # touches the patch at a corner
    rows = model.error_patches(label, burnt, CFG)
    assert [(r["fp_pixels"], r["fn_pixels"], r["fp_patches"], r["fn_patches"]) for r in rows] == [(0, 1, 0, 1), (101, 0, 1, 0), (0, 0, 0, 0), (0, 0, 0, 0)]
    assert rows[0]["iou_if_fixed"] == pytest.approx(1200 / 1301) and rows[1]["iou_if_fixed"] == pytest.approx(1199 / 1200)
    assert model.grid_counts(label, burnt).tolist() == [1199, 101, 1, 2299]


def test_best_single_threshold_equals_a_direct_search():
    rng = np.random.default_rng(4)
    y = rng.choice([BURNT, UNBURNT], 200).astype("uint8")
    x = np.stack([rng.integers(0, 8, 200), rng.integers(0, 8, 200) - 3 * (y == BURNT)], axis=1).astype("float32")
    burnt, direct = y == BURNT, 0
    for values in x.T:
        for cut in np.unique(values):
            for called in (values <= cut, values >= cut):
                direct = max(direct, (called & burnt).sum() / (called | burnt).sum())
    name, iou = model.best_single_threshold(x, y, ["a", "b"])
    assert name == "b below" and iou == pytest.approx(direct)


# --- real outputs -----------------------------------------------------------------------------

TABLES = CFG.paths.reports / "phase_06"
PHASE_5 = CFG.paths.reports / "phase_05"


@pytest.fixture(scope="module")
def tables():
    if not (TABLES / "fire_metrics.csv").exists():
        pytest.skip("Phase 6 tables are not built yet")
    return {path.stem: pd.read_csv(path) for path in TABLES.glob("*.csv")}


@pytest.fixture(scope="module")
def metrics(tables):
    return json.loads((CFG.paths.metrics / "phase_06.json").read_text())


@pytest.fixture(scope="module")
def phase_5():
    return pd.read_csv(PHASE_5 / "fire_metrics.csv").set_index("fire_id")


def exact_iou(table):
    return table["tp"] / (table["tp"] + table["fp"] + table["fn"])


def test_every_fire_has_one_held_out_score_over_the_phase_5_pixels(tables, phase_5):
    scored = tables["fire_metrics"].set_index("fire_id")
    assert len(scored) == 45 and scored.index.is_unique and set(scored.index) == set(phase_5.index)
    other = phase_5.loc[scored.index]
    assert (scored["fold"] == other["fold"]).all()
    assert (scored["tp"] + scored["fn"] == other["tp"] + other["fn"]).all() and (scored["fp"] + scored["tn"] == other["fp"] + other["tn"]).all()
    assert scored[["iou", "f1", "precision", "recall"]].notna().all().all()
    np.testing.assert_allclose(scored["baseline_iou"], other["iou"], atol=1e-9)
    counts = tables["threshold_counts"]
    assert (counts.groupby(["selection", "fire_id"]).size() == len(GRID)).all() and len(counts) == 3 * 45 * len(GRID)
    assert (counts[COUNTS].sum(axis=1).to_numpy() == other[COUNTS].sum(axis=1).loc[counts["fire_id"]].to_numpy()).all()


def test_saved_choices_follow_from_the_inner_curves(tables, metrics):
    curves, names = tables["inner_threshold_curves"], [c["name"] for c in CFG.model.candidates]
    chosen = tables["fold_selection"].astype({"selection_for": str}).set_index(["selection_for", "selection"])
    for label, rows in curves.astype({"selection_for": str}).groupby("selection_for"):
        array = rows["inner_mean_iou"].to_numpy().reshape(len(names), len(GRID))
        assert rows["candidate"].to_numpy()[:: len(GRID)].tolist() == names
        for selection, allowed in model.selections(CFG).items():
            row = chosen.loc[(label, selection)]
            position = (names.index(row["candidate"]), int(np.flatnonzero(GRID == row["threshold"]).item()))
            assert position[0] in allowed and array[position] >= array[allowed].max() - 1.1e-6  # the file has six decimals
    final = chosen.loc[("final", "all")]
    assert (metrics["frozen_model_for_phase_8"]["candidate"], metrics["frozen_model_for_phase_8"]["threshold"]) == (final["candidate"], final["threshold"])


def test_saved_scores_follow_from_the_counts_and_choices(tables, metrics, phase_5):
    counts = tables["threshold_counts"].set_index(["selection", "fire_id", "threshold"])
    chosen = tables["fold_selection"].set_index(["selection_for", "selection"])
    scored = tables["fire_metrics"].set_index("fire_id")
    base = exact_iou(phase_5.loc[scored.index])
    for selection, method in (("all", "model"), (model.FOREST, "best_random_forest"), (model.BOOSTING, "best_lightgbm")):
        rows = pd.DataFrame([counts.loc[(selection, f, chosen.loc[(str(fold), selection), "threshold"])] for f, fold in scored["fold"].items()], index=scored.index)
        iou = exact_iou(rows)
        if selection == "all":
            assert (rows[COUNTS].astype(int) == scored[COUNTS]).all().all()
        row = tables["comparison"].set_index("method").loc[method]
        assert (row["wins"], row["ties"], row["losses"]) == ((iou > base).sum(), (iou == base).sum(), (iou < base).sum())
        assert row["mean_iou"] == pytest.approx(iou.mean(), abs=5.1e-5)
    assert metrics["validation"]["mean_iou"] == round(exact_iou(scored).mean(), 4)
    target = metrics["success_targets"]
    assert target["primary_target_met"] == (exact_iou(scored).mean() > 0.823 and (exact_iou(scored) > base).sum() >= 30)


def test_the_baseline_was_not_changed(tables):
    base = tables["comparison"].set_index("method").loc["dnbr_baseline"]
    expected = json.loads((CFG.paths.metrics / "phase_05.json").read_text())
    assert base["mean_iou"] == expected["validation"]["mean_iou"] and base["pooled_iou"] == expected["validation"]["pooled"]["iou"]
    assert base["mean_iou_without_traced"] == expected["high_iou_check"]["mean_iou_without_traced_fires"]
    assert base["mean_iou_without_review"] == expected["validation"]["mean_iou_without_review_fires"]
    assert expected["frozen_baseline_for_phase_8"]["threshold"] == 0.07


def test_the_candidates_are_the_ones_in_the_config(metrics):
    assert metrics["candidates"] == CFG.model.candidates


def test_one_fold_was_repeated_with_scrambled_held_out_fires(metrics):
    check = metrics["repeat_check"]
    assert check["same_candidates_and_thresholds"] and check["same_counts_at_every_threshold"]


def test_error_maps_exist(metrics):
    review = metrics["error_review"]
    assert [len(v) for v in review.values()] == [5, 5, 6]
    names = {f"errors_{fire_id}.jpg" for members in review.values() for fire_id in members}
    assert {p.name for p in (CFG.paths.figures / "phase_06").iterdir()} == names | {"model_against_baseline.png", "feature_importance.png"}


def test_the_frozen_model_file_is_the_recorded_one(metrics):
    frozen = metrics["frozen_model_for_phase_8"]
    path = CFG.repo_root / frozen["file"]
    if not path.exists():
        pytest.skip("the model file is not here; run scripts/run_phase_06.py --step run")
    assert hashlib.sha256(path.read_bytes()).hexdigest() == frozen["sha256"]
    assert frozen["features"] == feature_names(CFG)
    assert metrics["rebuild_check"]["same_sha256"]
    assert model.probability(model.load_model(path), np.zeros((2, 39), dtype="float32")).shape == (2,)


def test_the_training_sample_of_a_real_fire(tables):
    fire_id = tables["fire_metrics"].sort_values("label_ha")["fire_id"].iloc[0]
    if not dataset.dataset_paths(fire_id, CFG).features.exists():
        pytest.skip("data/processed is not built; run scripts/run_phase_04.py --step build")
    sample = model.load_sample(fire_id, 1, CFG)
    assert sample.train_x.shape == (10000, 39) and np.bincount(sample.train_y).tolist() == [5000, 5000]
    label, features = model.read_pixels(fire_id, CFG)
    index = model.draw_training(label.ravel(), fire_id, CFG)
    assert (features[feature_names(CFG).index("dnbr")].ravel()[index] == sample.train_x[:, feature_names(CFG).index("dnbr")]).all()
    assert baseline.scores(baseline.confusion_counts(sample.inner_y, sample.inner_x[:, 0], GRID))["recall"].shape == (91,)


def test_every_high_score_was_investigated(tables, metrics):
    check, scored = tables["high_iou_check"].set_index("fire_id"), tables["fire_metrics"].set_index("fire_id")
    iou, base = exact_iou(scored), scored["baseline_iou"]
    high = ~scored["traced"] & (iou > CFG.baseline.suspicious_iou) & (scored["iou_gain"] > CFG.model.suspicious_gain)
    assert set(scored.index[high]) == set(metrics["suspicious_fires"]) == set(check.index[check["investigate"]])
    assert ((check["iou"] - check["recount_iou"]).abs() < 1e-3).all() and len(check) == 45
    np.testing.assert_allclose(scored["iou_gain"], iou - base, atol=1e-4)
    assert metrics["high_iou_check"]["smallest_distance_between_folds_km"] > CFG.folds.group_distance_m / 1000


def test_features_equal_a_second_computation_from_the_images(tables):
    fire_id = tables["fire_metrics"].sort_values("label_ha")["fire_id"].iloc[0]
    if not dataset.dataset_paths(fire_id, CFG).features.exists():
        pytest.skip("data/processed is not built; run scripts/run_phase_04.py --step build")
    fires = dataset.load_training_fires(CFG).set_index("fire_id", drop=False)
    label, features = model.read_pixels(fire_id, CFG)
    index = np.flatnonzero(label.ravel() != IGNORE)
    fire = next(fires.loc[[fire_id]].itertuples(index=False))
    np.testing.assert_allclose(model.features_from_images(fire, index, CFG), model.take(features, index), atol=1e-6)
