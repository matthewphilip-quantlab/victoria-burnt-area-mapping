"""Load configs/config.yaml into a typed, read-only object.

Every PRD parameter lives in configs/config.yaml. Code reads it with
``load_config()`` instead of hard-coding values. Paths are resolved from the
repo root and must stay inside it.
"""

from __future__ import annotations

import random
import re
from dataclasses import dataclass, fields, is_dataclass
from pathlib import Path
from typing import Any, get_type_hints

import numpy as np
import yaml

CONFIG_RELPATH = Path("configs") / "config.yaml"

# NFR-4: East Gippsland 2019-20 is used once, in Phase 8. This is a PRD rule,
# not a tunable parameter, so it is deliberately not read from config.yaml.
TEST_PHASE = 8
N_PHASES = 9

MODEL_FAMILIES = ("random_forest", "lightgbm")

_SEASON_RE = re.compile(r"^(\d{4})-(\d{2})$")


class ConfigError(ValueError):
    """config.yaml is missing a key, has an unknown key or a wrong type."""


class TestSetLockedError(RuntimeError):
    """Raised when code touches the locked test set before it is allowed."""

    __test__ = False  # not a pytest test class


def _check_season(value: str, where: str) -> None:
    match = _SEASON_RE.match(value)
    if not match or (int(match.group(1)) + 1) % 100 != int(match.group(2)):
        raise ConfigError(f"{where}: {value!r} is not a fire season like '2019-20'")


@dataclass(frozen=True)
class ImageryAnchors:
    pre: str
    post: str
    post_fallback: str


@dataclass(frozen=True)
class HotspotEndDate:
    buffer_m: int
    max_gap_days: int
    sensors: list
    early_detection_days: int


@dataclass(frozen=True)
class CorrectedDates:
    share_before_start_pct: int
    max_gap_days: int
    end_share_pct: int

    def __post_init__(self) -> None:
        for name in ("share_before_start_pct", "end_share_pct"):
            if not 0 < getattr(self, name) <= 100:
                raise ConfigError(f"corrected_dates.{name}: not a percentage above 0 and up to 100")


@dataclass(frozen=True)
class QualifyingImage:
    min_clear_polygon_pct: int
    min_clear_bbox_pct: int
    sensitivity_polygon_pct: list

    def __post_init__(self) -> None:
        for value in (self.min_clear_polygon_pct, self.min_clear_bbox_pct, *self.sensitivity_polygon_pct):
            if isinstance(value, bool) or not isinstance(value, int) or not 0 <= value <= 100:
                raise ConfigError(f"qualifying_image: {value!r} is not a percentage from 0 to 100")


@dataclass(frozen=True)
class ValidPixels:
    excluded_classes: list
    grown_classes: list
    grow_m: int
    pre_fire_excluded_classes: list

    def __post_init__(self) -> None:
        if not set(self.grown_classes) <= set(self.excluded_classes):
            raise ConfigError("valid_pixels: every grown class must also be excluded")


@dataclass(frozen=True)
class FeatureSpec:
    reflectance_scale: int
    indices: dict


@dataclass(frozen=True)
class FoldSpec:
    n_folds: int
    group_distance_m: int


@dataclass(frozen=True)
class BaselineSpec:
    threshold_min: float
    threshold_max: float
    threshold_step: float
    tie_tolerance: float
    reference_thresholds: list
    pooled_without: list
    n_lowest_iou: int
    suspicious_iou: float
    label_method_column: str
    traced_edge_m: int
    traced_edge_tolerance_m: float
    traced_min_share_pct: int

    def __post_init__(self) -> None:
        if not (self.threshold_min < self.threshold_max and self.threshold_step > 0):
            raise ConfigError("baseline: the threshold range must rise and the step must be positive")


@dataclass(frozen=True)
class ModelTargets:
    mean_iou_above: float
    min_wins: int
    pooled_iou_above: float


@dataclass(frozen=True)
class ModelSpec:
    sample_burnt_per_fire: int
    sample_unburnt_per_fire: int
    inner_score_pixels_per_fire: int
    threshold_min: float
    threshold_max: float
    threshold_step: float
    tie_tolerance: float
    max_candidates: int
    candidates: list
    lightgbm_fit_threads: int
    targets: ModelTargets
    suspicious_gain: float
    bootstrap_resamples: int
    bootstrap_interval_pct: int
    importance_pixels_per_fire: int
    importance_repeats: int
    importance_groups: dict
    n_error_fires: int
    majority_window: int
    patch_edges_ha: list
    max_committed_mb: int

    def __post_init__(self) -> None:
        if not (0 < self.threshold_min < self.threshold_max < 1 and self.threshold_step > 0):
            raise ConfigError("model: the threshold range must rise inside 0 to 1 and the step must be positive")
        if any(set(c) != {"name", "family", "params"} or c["family"] not in MODEL_FAMILIES for c in self.candidates):
            raise ConfigError(f"model.candidates: each needs a name, a family from {MODEL_FAMILIES} and params")
        names = [c["name"] for c in self.candidates]
        if len(set(names)) != len(names) or not 0 < len(names) <= self.max_candidates:
            raise ConfigError(f"model.candidates: 1 to {self.max_candidates} different names are needed, got {names}")
        if self.majority_window % 2 == 0 or self.importance_pixels_per_fire > self.inner_score_pixels_per_fire:
            raise ConfigError("model: the majority window must be odd, and importance pixels are part of the inner sample")


@dataclass(frozen=True)
class EvaluationSpec:
    scores_locked: bool
    model_file: str
    model_sha256: str
    model_threshold: float
    baseline_threshold: float
    reference_threshold: float
    area_error_target_pct: int
    edge_distance_classes_m: list
    near_cloud_m: int
    pre_ndvi_classes: list
    severity: dict
    rehearsal_fires: list
    rehearsal_supplementary: str

    def __post_init__(self) -> None:
        for name in ("edge_distance_classes_m", "pre_ndvi_classes"):
            edges = getattr(self, name)
            if len(edges) < 2 or sorted(set(edges)) != edges:
                raise ConfigError(f"evaluation.{name}: at least two rising class edges are needed")
        if self.rehearsal_supplementary not in self.rehearsal_fires:
            raise ConfigError("evaluation.rehearsal_supplementary: not one of the rehearsal fires")


@dataclass(frozen=True)
class AlignmentSpec:
    slit_width_m: int
    low_dnbr_difference: float
    figure_dnbr_max: float
    figure_max_pixels: int
    figure_detail_pixels: int


@dataclass(frozen=True)
class FireSeasons:
    first: str
    last: str

    def __post_init__(self) -> None:
        _check_season(self.first, "fire_seasons.first")
        _check_season(self.last, "fire_seasons.last")
        if self.first > self.last:
            raise ConfigError(f"fire_seasons: first {self.first} is after last {self.last}")


@dataclass(frozen=True)
class TestSpec:
    season: str
    lga: str
    polygon_rule: str
    aoi_buffer_m: int

    __test__ = False  # not a pytest test class

    def __post_init__(self) -> None:
        _check_season(self.season, "test.season")


@dataclass(frozen=True)
class SourceSpec:
    title: str
    catalogue_url: str
    layer: str
    folder: str
    licence: str
    licence_url: str
    custodian: str


@dataclass(frozen=True)
class Sources:
    wfs_url: str
    srs: str
    page_size: int
    workers: int
    timeout_s: int
    retries: int
    fire_history: SourceSpec
    lga: SourceSpec
    plm25: SourceSpec


@dataclass(frozen=True)
class BurnCubeSource:
    title: str
    status: str
    catalogue_url: str
    doi: str
    method_url: str
    code_url: str
    base_url: str
    product: str
    version: str
    period: str
    licence: str
    licence_url: str
    custodian: str
    resolution_m: int
    tile_size_m: int
    tile_origin_m: list
    layers: list
    count_layer: str
    min_observations: int
    burnt_layer: str
    second_layer: str
    burnt_above: int

    def __post_init__(self) -> None:
        unknown = {self.count_layer, self.burnt_layer, self.second_layer} - set(self.layers)
        if unknown:
            raise ConfigError(f"burncube: {sorted(unknown)} not in burncube.layers")
        if self.burnt_layer == self.second_layer:
            raise ConfigError("burncube: burnt_layer and second_layer must differ (PRD C11 reports both)")


@dataclass(frozen=True)
class SourceCheck:
    plm25_fire: str
    burncube_fire: str


@dataclass(frozen=True)
class HotspotSource:
    title: str
    catalogue_url: str
    wfs_url: str
    layer: str
    folder: str
    licence: str
    licence_url: str
    custodian: str
    source_timezone: str
    source_crs: str
    max_records: int
    fetch_step_days: int
    workers: int
    coverage_first: str
    coverage_last: str
    coverage_boxes: list
    coverage_wide_box: list
    coverage_min_days: int


@dataclass(frozen=True)
class ImagerySource:
    title: str
    catalogue_url: str
    stac_url: str
    scene_list: str
    bucket_url: str
    bucket_prefix: str
    band_types: dict
    aws_region: str
    licence: str
    licence_url: str
    custodian: str
    collections: list
    folder: str
    bands: dict
    reflectance_nodata: int
    mask_band: str
    mask_classes: dict
    not_clear_classes: list
    contiguity_band: str
    search_workers: int
    download_workers: int
    read_workers: int
    pilot_fires: list
    coverage_fires: list
    figure_true_colour: list
    figure_true_colour_max: int
    figure_false_colour: list
    figure_false_colour_max: int

    def __post_init__(self) -> None:
        if self.scene_list not in ("api", "bucket"):
            raise ConfigError(f"imagery.scene_list: {self.scene_list!r} is not 'api' or 'bucket'")
        unknown = set(self.not_clear_classes) - set(self.mask_classes)
        if unknown:
            raise ConfigError(f"imagery.not_clear_classes: {sorted(unknown)} not in mask_classes")
        shown = {*self.figure_true_colour, *self.figure_false_colour} - set(self.bands)
        if shown:
            raise ConfigError(f"imagery: figure bands {sorted(shown)} are not downloaded")


@dataclass(frozen=True)
class CloudOutlines:
    cloud_band: str
    shadow_band: str
    images: list
    sensitivity: dict


@dataclass(frozen=True)
class LabelColumns:
    record_id: str
    fire_key: str
    fire_no: str
    name: str
    fire_type: str
    season: str
    start_date: str
    severity: str
    area_ha: str
    under_control_date: str
    deeca_id: str
    cfa_id: str
    geometry: str


@dataclass(frozen=True)
class LabelSpec:
    workers: int
    columns: LabelColumns
    bushfire_type: str
    planned_burn_type: str
    season_first_month: int
    lga_name_column: str
    area_outlier_pct: int


@dataclass(frozen=True)
class Paths:
    raw: Path
    interim: Path
    processed: Path
    models: Path
    reports: Path
    metrics: Path
    figures: Path


@dataclass(frozen=True)
class Config:
    seed: int
    min_fire_area_ha: int
    min_share_in_victoria_pct: int
    imagery_window_days: int
    imagery_anchors: ImageryAnchors
    hotspot_end_date: HotspotEndDate
    corrected_dates: CorrectedDates
    local_timezone: str
    qualifying_image: QualifyingImage
    report_size_classes_ha: list
    grey_zone_m: int
    resolution_m: int
    valid_pixels: ValidPixels
    other_burnt_lookback_days: int
    features: FeatureSpec
    folds: FoldSpec
    baseline: BaselineSpec
    model: ModelSpec
    evaluation: EvaluationSpec
    alignment: AlignmentSpec
    area_crs: str
    fire_seasons: FireSeasons
    test: TestSpec
    test_lock: bool
    sources: Sources
    hotspots: HotspotSource
    imagery: ImagerySource
    burncube: BurnCubeSource
    source_check: SourceCheck
    cloud_outlines: CloudOutlines
    labels: LabelSpec
    paths: Paths
    repo_root: Path
    config_path: Path

    def __post_init__(self) -> None:
        edges = self.report_size_classes_ha
        if not edges or edges[0] != self.min_fire_area_ha or sorted(set(edges)) != edges:
            raise ConfigError(f"report_size_classes_ha: {edges} must rise and start at min_fire_area_ha")
        classes = {*self.valid_pixels.excluded_classes, *self.valid_pixels.pre_fire_excluded_classes}
        if not classes <= set(self.imagery.mask_classes):
            raise ConfigError(f"valid_pixels: {sorted(classes - set(self.imagery.mask_classes))} not in imagery.mask_classes")
        for name, pair in self.features.indices.items():
            if len(pair) != 2 or not set(pair) <= set(self.imagery.bands):
                raise ConfigError(f"features.indices.{name}: {pair} must be two bands from imagery.bands")


# Fields filled in by load_config() rather than read from the YAML file.
_INJECTED = {"repo_root", "config_path"}


def find_repo_root(start: Path | None = None) -> Path:
    """Walk up from ``start`` (default: this file) to the folder holding pyproject.toml and the config."""
    here = (start or Path(__file__)).resolve()
    for candidate in [here, *here.parents]:
        if (candidate / "pyproject.toml").is_file() and (candidate / CONFIG_RELPATH).is_file():
            return candidate
    raise FileNotFoundError(f"No repo root (pyproject.toml + {CONFIG_RELPATH}) above {here}")


def _resolve_path(value: str, root: Path, where: str) -> Path:
    path = (root / value).resolve()
    if not path.is_relative_to(root):
        raise ConfigError(f"{where}: {value!r} resolves outside the repo root {root}")
    return path


def _build(cls: type, data: Any, where: str, root: Path, extra: dict[str, Any] | None = None) -> Any:
    """Build dataclass ``cls`` from a YAML mapping, checking keys and types."""
    if not isinstance(data, dict):
        raise ConfigError(f"{where}: expected a mapping, got {type(data).__name__}")
    extra = extra or {}
    hints = get_type_hints(cls)
    names = [f.name for f in fields(cls) if f.name not in extra]
    missing = sorted(set(names) - data.keys())
    unknown = sorted(data.keys() - set(names))
    if missing or unknown:
        raise ConfigError(f"{where}: missing keys {missing}, unknown keys {unknown}")

    kwargs: dict[str, Any] = dict(extra)
    for name in names:
        value, expected, key = data[name], hints[name], f"{where}.{name}"
        if is_dataclass(expected):
            value = _build(expected, value, key, root)
        elif expected is Path:
            if not isinstance(value, str):
                raise ConfigError(f"{key}: expected a path string, got {value!r}")
            value = _resolve_path(value, root, key)
        elif expected is int:
            # bool is a subclass of int; reject it so `seed: true` is an error.
            if isinstance(value, bool) or not isinstance(value, int):
                raise ConfigError(f"{key}: expected int, got {value!r}")
        elif not isinstance(value, expected):
            raise ConfigError(f"{key}: expected {expected.__name__}, got {value!r}")
        kwargs[name] = value
    return cls(**kwargs)


def load_config(path: str | Path | None = None) -> Config:
    """Load and validate the project config (default: <repo root>/configs/config.yaml)."""
    root = find_repo_root()
    config_path = Path(path).resolve() if path else root / CONFIG_RELPATH
    with config_path.open(encoding="utf-8") as fh:
        data = yaml.safe_load(fh)
    return _build(Config, data, "config", root, extra={"repo_root": root, "config_path": config_path})


def set_seed(seed: int | None = None) -> np.random.Generator:
    """Seed python ``random`` and numpy's global RNG; return a seeded numpy Generator.

    With no argument the seed comes from config.yaml.
    """
    if seed is None:
        seed = load_config().seed
    random.seed(seed)
    np.random.seed(seed)
    return np.random.default_rng(seed)


def assert_test_unlocked(phase: int, config: Config | None = None) -> None:
    """Refuse access to the East Gippsland 2019-20 test set unless it is allowed.

    Passes only when ``test_lock`` is false in config.yaml AND ``phase >= 8``.
    Call this before reading, filtering or plotting any test-set data.
    """
    if isinstance(phase, bool) or not isinstance(phase, int) or not 1 <= phase <= N_PHASES:
        raise ValueError(f"phase must be an int from 1 to {N_PHASES}, got {phase!r}")
    config = config or load_config()
    test = f"{config.test.lga} {config.test.season}"
    if config.test_lock:
        raise TestSetLockedError(f"Test set ({test}) is locked: test_lock is true in config.yaml")
    if phase < TEST_PHASE:
        raise TestSetLockedError(
            f"Test set ({test}) may only be used from Phase {TEST_PHASE}; this is Phase {phase}"
        )


def assert_scores_unlocked(phase: int, config: Config | None = None) -> None:
    """Refuse to compute a score on the test set unless both locks are open (Phase 8, Part B)."""
    config = config or load_config()
    assert_test_unlocked(phase, config)
    if config.evaluation.scores_locked:
        raise TestSetLockedError("Scores on the test set are locked: evaluation.scores_locked is true in config.yaml")
