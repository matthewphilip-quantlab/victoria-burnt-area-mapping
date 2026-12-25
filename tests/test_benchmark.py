"""Source check for Phase 8: the Test AOI is never requested, and the BurnCube rule does what the config says."""

from __future__ import annotations

from dataclasses import replace

import geopandas as gpd
import numpy as np
import pytest
import rasterio
import shapely
from odc.geo.geobox import GeoBox

from victoria_burnt import benchmark
from victoria_burnt.config import ConfigError, TestSetLockedError, load_config
from victoria_burnt.download import DownloadError

AOI = shapely.box(1_400_000, -4_200_000, 1_500_000, -4_100_000)
AREA = shapely.box(1_000_010, -4_100_000, 1_001_000, -4_099_000)


@pytest.fixture()
def cfg():
    return load_config()


@pytest.fixture()
def no_network(monkeypatch):
    def refuse(*args, **kwargs):
        raise AssertionError("a request was sent")

    monkeypatch.setattr(benchmark, "_get", refuse)
    monkeypatch.setattr(benchmark.rasterio, "open", refuse)


def test_requests_that_touch_the_test_aoi_are_refused(cfg, no_network):
    touching = shapely.box(1_399_000, -4_150_000, 1_400_000, -4_149_000)
    with pytest.raises(TestSetLockedError):
        benchmark.read_public_land(touching, AOI, cfg)
    with pytest.raises(TestSetLockedError):
        benchmark.read_burncube(touching.bounds, "count", AOI, cfg)


def test_burncube_window_is_checked_after_snapping_to_its_pixels(cfg, no_network):
    # The box ends 5 m before the AOI, but the 30 m pixel that holds its edge does not.
    aoi = shapely.box(1_000_000, -4_200_000, 1_100_000, -4_100_000)
    with pytest.raises(TestSetLockedError):
        benchmark.read_burncube((999_000, -4_150_000, 999_995, -4_149_000), "count", aoi, cfg)


def test_plm25_polygons_that_also_reach_the_test_aoi_stop_the_download(cfg, monkeypatch):
    sent = []

    def answer(url, _cfg):
        sent.append(url)
        return b'<x numberMatched="1"/>'

    monkeypatch.setattr(benchmark, "_get", answer)
    with pytest.raises(DownloadError, match="reach the Test AOI"):
        benchmark.read_public_land(AREA, AOI, cfg)
    assert len(sent) == 1 and "resultType=hits" in sent[0]


def test_plm25_answer_is_cut_to_the_box_and_checked_against_the_test_aoi(cfg, monkeypatch):
    def wkt(*bounds):
        return gpd.GeoSeries([shapely.box(*bounds)], crs=cfg.area_crs).to_crs(cfg.sources.srs).iloc[0].wkt

    near, beside = wkt(1_000_100, -4_099_900, 1_000_200, -4_099_800), wkt(1_002_000, -4_099_900, 1_002_100, -4_099_800)
    in_aoi = wkt(1_450_000, -4_150_000, 1_450_100, -4_149_900)

    def server(shapes):
        def answer(url, _cfg):
            if "resultType=hits" in url:
                return b'<x numberMatched="%d"/>' % (0 if "AND" in url else len(shapes))
            return ("FID,mmtgen,geom\n" + "".join(f'{i},a,"{s}"\n' for i, s in enumerate(shapes))).encode()

        return answer

    monkeypatch.setattr(benchmark, "_get", server([near, beside]))
    land, request = benchmark.read_public_land(AREA, AOI, cfg)
    assert list(land["FID"]) == ["0"]
    assert (request["n_polygons_received"], request["n_polygons_in_box"]) == (2, 1)
    monkeypatch.setattr(benchmark, "_get", server([near, in_aoi]))
    with pytest.raises(TestSetLockedError):
        benchmark.read_public_land(AREA, AOI, cfg)


def test_public_share_counts_overlaps_once(cfg):
    area = shapely.box(0, 0, 100, 100)
    land = gpd.GeoDataFrame(geometry=[shapely.box(0, 0, 50, 100), shapely.box(25, 0, 50, 100)], crs=cfg.area_crs)
    assert benchmark.public_share_pct(area, land, cfg) == pytest.approx(50)
    with pytest.raises(ValueError):
        benchmark.public_share_pct(area, land.to_crs("EPSG:7844"), cfg)


def test_burncube_tile_names(cfg):
    # Tile x08y28 spans -1,920,000 to -1,824,000 and -2,784,000 to -2,688,000 in its published metadata.
    assert benchmark.burncube_tiles((-1_920_000, -2_784_000, -1_824_000, -2_688_000), cfg) == ["x08y28"]
    assert benchmark.burncube_tiles((-1_920_000, -2_784_000, -1_823_970, -2_688_000), cfg) == ["x08y28", "x09y28"]
    assert benchmark.burncube_url("x08y28", "count", cfg).endswith(
        "ga_s2_ard_bc_fyear_3/3-0-0/x08/y28/2019-07-01--P1Y/ga_s2_ard_bc_fyear_3_x08y28_2019-07-01--P1Y_final_count.tif"
    )


def test_burncube_window_is_mosaicked_from_its_tiles(cfg, tmp_path, monkeypatch):
    size, (ox, oy) = cfg.burncube.tile_size_m, cfg.burncube.tile_origin_m
    n = size // cfg.burncube.resolution_m
    for i, tile in enumerate(["x10y10", "x10y11"], start=1):
        transform = rasterio.Affine(30, 0, ox + 10 * size, 0, -30, oy + (10 + i) * size)
        with rasterio.open(tmp_path / f"{tile}.tif", "w", driver="GTiff", height=n, width=n, count=1, dtype="int16", crs="EPSG:3577", transform=transform) as dst:
            dst.write(np.full((n, n), i, "int16"), 1)
    monkeypatch.setattr(benchmark, "burncube_url", lambda tile, layer, cfg: str(tmp_path / f"{tile}.tif"))
    edge = oy + 11 * size  # border between the two tiles
    values, box = benchmark.read_burncube((ox + 10 * size + 300, edge - 60, ox + 10 * size + 390, edge + 30), "count", AOI, cfg)
    assert box.shape == (3, 3)
    assert values.tolist() == [[2, 2, 2], [1, 1, 1], [1, 1, 1]]


def test_burncube_layers_match_the_prd(cfg):
    # Written out on purpose: PRD C11 fixes both layers before the test set is opened.
    assert (cfg.burncube.burnt_layer, cfg.burncube.second_layer) == ("wofsmoderate", "wofssevere")
    assert (cfg.burncube.count_layer, cfg.burncube.min_observations, cfg.burncube.burnt_above) == ("count", 1, 0)
    with pytest.raises(ConfigError):
        replace(cfg.burncube, second_layer=cfg.burncube.burnt_layer)


def test_burncube_rule(cfg):
    burnt, count = np.array([[0.0, 1.0, 1.0, 0.0]]), np.array([[5, 5, 0, 0]])
    expected = [[benchmark.UNBURNT, benchmark.BURNT, benchmark.NO_DATA, benchmark.NO_DATA]]
    assert benchmark.burncube_classes(burnt, count, cfg).tolist() == expected
    with pytest.raises(ConfigError):
        replace(cfg.burncube, burnt_layer="unknown")


def test_30_m_classes_on_the_20_m_grid(cfg):
    coarse = GeoBox((2, 2), rasterio.Affine(30, 0, 0, 0, -30, 60), cfg.area_crs)
    fine = GeoBox((3, 4), rasterio.Affine(20, 0, 0, 0, -20, 60), cfg.area_crs)
    out = benchmark.to_grid(np.array([[1, 0], [0, 255]], np.uint8), coarse, fine)
    assert out[0, 0] == 1 and out[0, 2] == 0 and out[2, 0] == 0
    assert out[2, 2] == benchmark.NO_DATA and (out[:, 3] == benchmark.NO_DATA).all()  # no value, and outside the source


def test_source_check_uses_training_fires(cfg):
    pairs = (cfg.paths.reports / "phase_03" / "image_pairs.csv").read_text()
    assert cfg.source_check.plm25_fire in pairs and cfg.source_check.burncube_fire in pairs
    assert cfg.test_lock is True
