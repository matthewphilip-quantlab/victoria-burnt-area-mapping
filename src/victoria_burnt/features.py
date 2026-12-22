"""Per-pixel features of an image pair (PRD FR-3): reflectance, spectral indices and pre minus post differences.

Values are plain physical quantities. Nothing is imputed, clipped or normalised with dataset
statistics, so a feature of one fire never depends on another fire. Undefined values are NaN.
"""

from __future__ import annotations

import numpy as np

from victoria_burnt.config import Config
from victoria_burnt.imagery import POST, PRE


def feature_names(cfg: Config) -> list[str]:
    """Order of the feature bands: reflectance, indices, index differences, band differences."""
    bands, indices = list(cfg.imagery.bands), list(cfg.features.indices)
    return [
        *(f"{role}_{band}" for role in (PRE, POST) for band in bands),
        *(f"{role}_{index}" for role in (PRE, POST) for index in indices),
        *(f"d{index}" for index in indices),
        *(f"d_{band}" for band in bands),
    ]


def scale_reflectance(raw: np.ndarray, cfg: Config) -> np.ndarray:
    """DEA integers to reflectance from 0 to 1; missing values become NaN."""
    out = raw.astype("float32") / cfg.features.reflectance_scale
    out[raw == cfg.imagery.reflectance_nodata] = np.nan
    return out


def normalised_difference(first: np.ndarray, second: np.ndarray) -> np.ndarray:
    """(first - second) / (first + second). NaN where an input is missing or the sum is zero or negative."""
    total = first + second
    return np.divide(first - second, total, out=np.full_like(total, np.nan), where=total > 0)


def compute_features(pre_raw: np.ndarray, post_raw: np.ndarray, cfg: Config) -> np.ndarray:
    """All features as (feature, y, x) float32, in the order of ``feature_names``."""
    names = list(cfg.imagery.bands)
    images = {PRE: scale_reflectance(pre_raw, cfg), POST: scale_reflectance(post_raw, cfg)}
    indices = {
        role: np.stack([normalised_difference(*(image[names.index(b)] for b in pair)) for pair in cfg.features.indices.values()])
        for role, image in images.items()
    }
    return np.concatenate(
        [images[PRE], images[POST], indices[PRE], indices[POST], indices[PRE] - indices[POST], images[PRE] - images[POST]]
    )
