"""Phase 9: the map shows the committed result, and its overlays are where they should be (PRD FR-9, C14)."""

from __future__ import annotations

import json
import re

import geopandas as gpd
import numpy as np
import pandas as pd
import pytest
import rasterio
import rasterio.features
import rasterio.warp
import shapely

from victoria_burnt import imagery, webmap
from victoria_burnt.baseline import COUNTS
from victoria_burnt.config import load_config
from victoria_burnt.evaluation import BASELINE, MODEL
from victoria_burnt.rasterise import BURNT, IGNORE, UNBURNT

CFG = load_config()
SETTINGS = webmap.load_settings(CFG)
MAP, TABLES = CFG.repo_root / SETTINGS["output"], CFG.paths.reports / "phase_09"
# A slanted shape near Omeo in EPSG:3577, so that a shift or a flip is visible.
SHAPE = shapely.Polygon([(1320000, -4120000), (1328000, -4118500), (1326000, -4111000), (1322500, -4113000)])


@pytest.fixture(scope="module")
def small():
    """Label with a 40 m grey zone, a map with some errors, and the grid."""
    grid = imagery.fire_geobox(SHAPE.buffer(1500), CFG)
    inside = imagery.polygon_mask(SHAPE, grid)
    label = np.where(inside, BURNT, UNBURNT).astype("uint8")
    label[imagery.polygon_mask(SHAPE.boundary.buffer(CFG.grey_zone_m), grid)] = IGNORE
    mapped = np.where(np.random.default_rng(1).random(label.shape) < 0.1, BURNT + UNBURNT - np.where(inside, BURNT, UNBURNT), np.where(inside, BURNT, UNBURNT))
    return grid, label, mapped.astype("uint8")


def committed(label, mapped, fire_id="F") -> pd.DataFrame:
    counts = webmap.model.grid_counts(label, mapped == BURNT)
    row = {"fire_id": fire_id, "scope": "grid", "reference": "label", "subset": "all", "method": MODEL, **dict(zip(COUNTS, counts))}
    return pd.DataFrame([row, row | {"scope": "own", "tp": -1}, row | {"subset": "public", "tp": -1}])


def test_one_different_pixel_stops_the_map(small):
    _, label, mapped = small
    table = webmap.check_counts("F", label, {MODEL: mapped}, committed(label, mapped))
    assert table["difference"].eq(0).all() and table["count"].tolist() == list(COUNTS)
    webmap.assert_equal(table)
    changed = mapped.copy()
    changed[tuple(np.argwhere((label == BURNT) & (mapped == BURNT))[0])] = UNBURNT
    with pytest.raises(webmap.MapError, match="no map is made"):
        webmap.assert_equal(webmap.check_counts("F", label, {MODEL: changed}, committed(label, mapped)))


def test_error_classes_equal_the_counts(small):
    _, label, mapped = small
    classes, counts = webmap.error_classes(label, mapped), webmap.model.grid_counts(label, mapped == BURNT)
    names = ["correct_burnt", "false_alarm", "missed", "correct_unburnt"]
    assert [int((classes == webmap.ERRORS[n]).sum()) for n in names] == counts.tolist()
    assert ((classes == webmap.ERRORS["not_scored"]) == (label == IGNORE)).all()


@pytest.mark.parametrize("max_pixels", [2000, 200])
def test_overlay_lines_up_with_the_outline_and_a_shift_is_found(small, max_pixels, tmp_path):
    grid, label, mapped = small
    target = webmap.web_grid(grid, max_pixels)
    assert max(target.shape) <= max_pixels and webmap.ground_metres(target) > CFG.resolution_m * 0.98
    classes = webmap.reduce_classes(webmap.error_classes(label, mapped), grid, target)
    webmap.write_classes(classes, webmap.ERRORS, SETTINGS["error_colours"], tmp_path / "a.png")
    shown = webmap.read_classes(tmp_path / "a.png")
    assert (shown == classes).all() and set(np.unique(shown)) <= {0, *webmap.ERRORS.values()}
    bounds, drawn = webmap.corners(target), webmap.outline(SHAPE, 0.5 * webmap.ground_metres(target), CFG)
    good = webmap.alignment(shown, bounds, drawn)
    assert good["inside_outline_pct"] > SETTINGS["min_inside_outline_pct"] and good["best_shift"] == [0, 0]
    if max_pixels == 200:  # two pixels of about 60 m are more than the grey zone
        assert webmap.alignment(np.roll(shown, 2, axis=1), bounds, drawn)["best_shift"] == [0, 2]
    full = webmap.class_shares(webmap.error_classes(label, mapped), webmap.ERRORS)
    assert max(abs(full[n] - v) for n, v in webmap.class_shares(shown, webmap.ERRORS).items()) < 1.5


def test_missing_image_data_is_transparent(small):
    grid, label, _ = small
    colour = np.full((3, *label.shape), 0.5, "float32")
    colour[1, :100] = np.nan
    image = webmap.reduce_image(colour, grid, webmap.web_grid(grid, 200))
    assert set(np.unique(image[..., 3])) == {0, 255} and (image[image[..., 3] == 255][:, :3] == 128).all()


# --- the committed page -----------------------------------------------------------------------


@pytest.fixture(scope="module")
def page() -> tuple[str, dict]:
    if not (MAP / "index.html").exists():
        pytest.skip("the map is not built; run scripts/run_phase_09.py")
    text = (MAP / "index.html").read_text(encoding="utf-8")
    return text, json.loads(re.search(r"^const DATA = (.*);$", text, re.M).group(1))


def test_the_count_check_shows_no_difference():
    table = pd.read_csv(TABLES / "map_count_check.csv")
    assert len(table) == 6 * 2 * 4 and set(table["map"]) == {MODEL, BASELINE} and table["difference"].eq(0).all()
    for fire_id, part in table.groupby("fire_id"):
        folder = "official" if not fire_id.endswith("-C13") else f"supplementary/{fire_id}"
        counts = pd.read_csv(CFG.paths.reports / "phase_08" / "test" / folder / "counts.csv")
        counts = counts[(counts["fire_id"] == fire_id) & (counts["scope"] == "grid") & (counts["reference"] == "label") & (counts["subset"] == "all")].set_index("method")
        assert part["committed"].tolist() == [counts.loc[m, c] for m, c in zip(part["map"], part["count"])]


def test_the_page_is_complete_and_small(page):
    text, data = page
    assert "%%" not in text and text.count("integrity=\"sha256-") == 2
    assert [f["id"] for f in data["fires"]] == list(SETTINGS["names"])
    wanted = {f"{f['id']}_{layer}" for f in data["fires"] for layer in ("pre.webp", "post.webp", "model.png", "errors_model.png", "errors_baseline.png")}
    assert {p.name for p in (MAP / "overlays").iterdir() if not p.name.startswith(".")} == wanted
    assert sum(p.stat().st_size for p in MAP.rglob("*") if p.is_file()) < SETTINGS["max_total_mb"] * 1e6
    start = (MAP.parent / "index.html").read_text(encoding="utf-8")  # the start page: relative links only, GitHub Pages uses a subfolder
    assert 'content="0; url=map/"' in start and re.findall(r'(?:href|src)="([^"]*)"', start) == ["map/"]


def test_the_grey_zone_lies_on_the_outline_to_the_pixel(page):
    """``webmap.alignment`` cannot see a shift below 40 m, because the grey zone hides it. The grey zone itself can."""
    for fire in page[1]["fires"]:
        shown = webmap.read_classes(MAP / "overlays" / f"{fire['id']}_errors_model.png")
        (south, west), (north, east) = fire["bounds"]
        left, bottom, right, top = rasterio.warp.transform_bounds(webmap.GEOGRAPHIC, webmap.WEB, west, south, east, north)
        transform = rasterio.transform.from_bounds(left, bottom, right, top, *shown.shape[::-1])
        line = gpd.GeoSeries([shapely.geometry.shape(fire["outline"]).boundary], crs=webmap.GEOGRAPHIC).to_crs(CFG.area_crs).buffer(CFG.grey_zone_m)
        band = rasterio.features.geometry_mask(line.to_crs(webmap.WEB), shown.shape, transform, invert=True)
        band &= shown != webmap.OUTSIDE
        unscored = shown == webmap.ERRORS["not_scored"]
        share = {(dy, dx): unscored[np.roll(band, (dy, dx), (0, 1))].mean() for dy in range(-2, 3) for dx in range(-2, 3)}
        assert max(share, key=share.get) == (0, 0), (fire["id"], share)


def test_every_number_on_the_page_is_a_committed_one(page):
    text, data = page
    assert '.toFixed(2) + "%"' in text  # with one decimal, -15.05% would look like the 15% target
    scores = pd.read_csv(CFG.paths.reports / "phase_08" / "recheck_per_fire.csv").set_index(["result", "fire_id", "method"])
    for fire in data["fires"]:
        for short, method in (("model", MODEL), ("baseline", BASELINE)):
            row = scores.loc[(fire["group"], fire["id"], method)]
            assert (fire[f"iou_{short}"], fire[f"area_error_pct_{short}"]) == (row["iou"], row["area_error_pct"])
    metrics, line = json.loads((CFG.paths.metrics / "phase_08.json").read_text())["test"], data["headline"]
    assert round(line["model"], 4) == metrics["official"]["all"][MODEL]["mean_iou"] and round(line["baseline"], 4) == metrics["official"]["all"][BASELINE]["mean_iou"]
    alone = metrics["supplementary"]["2020-W202045016-C13"]["supplementary fire alone"]
    assert (round(line["snowy_model"], 4), round(line["snowy_baseline"], 4)) == (alone[MODEL]["mean_iou"], alone[BASELINE]["mean_iou"])
    assert [f["group"] for f in data["fires"]] == ["official"] * line["fires"] + ["supplementary"]


def test_the_score_lock_is_closed():
    assert CFG.evaluation.scores_locked is True


# --- README and summary -----------------------------------------------------------------------


def area_error(value: float) -> str:
    """One decimal, but two where one decimal would hide that the target is missed (-15.05% is not -15.0%)."""
    target = CFG.evaluation.area_error_target_pct
    return f"{value:+.2f}%" if abs(value) > target >= abs(round(value, 1)) else f"{value:+.1f}%"


def committed_scores() -> dict[str, dict[str, tuple[str, str, str]]]:
    """Block -> method -> mean IoU, pooled IoU and area error, written as in the README."""
    test, out = CFG.paths.reports / "phase_08" / "test", {}
    for block, folder, fires in (("OFFICIAL", "official", "all"), ("SUPPLEMENTARY", "supplementary/2020-W202045016-C13", "supplementary fire alone")):
        table = pd.read_csv(test / folder / "summary.csv")
        table = table[(table["fires"] == fires) & (table["reference"] == "label")]
        exact = pd.read_csv(CFG.paths.reports / "phase_08" / "recheck_scores.csv")  # six decimals, for rounding once only
        exact = exact[(exact["result"] == block.lower()) & (exact["fires"] == fires)].set_index("method")
        rows = {m: (r["mean_iou"], r["pooled_iou"], r["difference_pct"]) for m, r in exact.iterrows()}
        for r in table[(table["subset"] == "burncube_data") & table["method"].str.startswith("burncube")].itertuples():
            rows[r.method] = (r.mean_iou, r.pooled_iou, r.difference_pct)
        out[block] = {m: (f"{a:.3f}", f"{b:.3f}", area_error(c)) for m, (a, b, c) in rows.items()}
    return out


def test_the_results_table_of_the_readme_is_the_committed_result():
    text = (CFG.repo_root / "README.md").read_text(encoding="utf-8").replace("*", "")
    names = {"Model": "model", "dNBR baseline (above 0.07)": "dnbr_baseline", "dNBR above 0.10 (untuned reference)": "dnbr_reference", "Secondary: model with a 5x5 filter": "model_filtered",
             "Interim product, not ground truth: BurnCube moderate": "burncube", "Interim product, not ground truth: BurnCube severe": "burncube_severe"}  # fmt: skip
    expected, found, block = committed_scores(), {}, None
    for line in text.splitlines():
        cells = [c.strip() for c in line.strip("| ").split("|")]
        block = next((b for b in expected if line.startswith(f"| {b}:")), block)
        if block and cells[0] in names and len(cells) == 4:
            found.setdefault(block, {})[names[cells[0]]] = tuple(cells[1:])
    assert found == expected


@pytest.mark.parametrize("name", ["README.md", "docs/summary.md"])
def test_the_headline_never_stands_without_its_limits(name):
    text, scores = (CFG.repo_root / name).read_text(encoding="utf-8"), committed_scores()
    share = json.loads((CFG.paths.metrics / "phase_08_data.json").read_text())["test_data"]["ready_share_pct"]
    numbers = [scores[b][m][0] for b in scores for m in ("model", "dnbr_baseline")] + [f"{share}%", "five fires", "Snowy Complex"]
    start = text.index(numbers[0]) - 400
    assert all(number in text[max(start, 0) : start + 1400] for number in numbers)
