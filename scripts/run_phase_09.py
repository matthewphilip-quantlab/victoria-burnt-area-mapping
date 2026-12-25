"""Phase 9 (visualisation), PRD FR-9 and C14: the interactive map docs/map/index.html.

  python scripts/run_phase_09.py --step check                 # predict the six fires again, compare every count
  python scripts/run_phase_09.py --step map                   # overlays and page, only from maps that pass the check
  python scripts/run_phase_09.py --junit-xml FILE [FILE ...]  # only add the pytest counts to the JSON

``check`` keeps the burnt maps in data/interim/phase_09. ``map`` counts them again before it writes anything.
No score is computed: every number on the page is read from the committed files of Phase 8.
"""

from __future__ import annotations

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd
import run_phase_08 as phase_08

from victoria_burnt import dataset, evaluation, imagery, supplement, webmap
from victoria_burnt.config import Config, assert_test_unlocked, load_config
from victoria_burnt.evaluation import BASELINE, MODEL
from victoria_burnt.imagery import POST, PRE

PHASE = 9
OFFICIAL, SUPPLEMENTARY = "official", "supplementary"
TEMPLATE = "map_template.html"  # next to this script


def reports(cfg: Config) -> Path:
    path = cfg.paths.reports / "phase_09"
    path.mkdir(exist_ok=True)
    return path


def scored_fires(cfg: Config) -> list[tuple[str, tuple, Config]]:
    """(result set, fire, config of its data) for the fires of the scoring run, in the order of the page."""
    assert_test_unlocked(PHASE, cfg)
    found = {}
    for extra, name in ((False, OFFICIAL), (True, SUPPLEMENTARY)):
        version = phase_08.test_version(cfg, extra)  # raises when a frozen file changed
        found |= {fire.fire_id: (name, fire, version.cfg) for fire in phase_08.test_fires(version).itertuples(index=False)}
    order = list(webmap.load_settings(cfg)["names"])
    if set(order) != set(found):
        raise ValueError(f"map.yaml names other fires than the scoring run: {sorted(set(order) ^ set(found))}")
    return [found[f] for f in order]


def committed_counts(cfg: Config, group: str, fire_id: str) -> pd.DataFrame:
    folder = cfg.paths.reports / "phase_08" / "test"
    return pd.read_csv((folder / OFFICIAL if group == OFFICIAL else folder / SUPPLEMENTARY / fire_id) / "counts.csv")


def saved_maps(cfg: Config, fire_id: str) -> Path:
    return cfg.paths.interim / "phase_09" / f"maps_{fire_id}.npz"


def compare(cfg: Config, fires: list, maps_of) -> pd.DataFrame:
    parts = []
    for group, fire, own_cfg in fires:
        label, maps = maps_of(fire, own_cfg)
        parts.append(webmap.check_counts(fire.fire_id, label, maps, committed_counts(cfg, group, fire.fire_id)))
        print(f"{fire.fire_id}: largest difference {parts[-1]['difference'].abs().max()}", flush=True)
    return pd.concat(parts, ignore_index=True)


def check(cfg: Config) -> dict:
    """Predict with the frozen model and thresholds, and compare the counts of both maps with the committed ones (C14)."""
    fitted, rules = evaluation.load_frozen_model(cfg), evaluation.frozen_rules(cfg)

    def predicted(fire, own_cfg: Config) -> tuple[np.ndarray, dict]:
        label, maps = evaluation.burnt_maps(fire, evaluation.predict(fitted, fire.fire_id, own_cfg), rules, own_cfg)
        path = saved_maps(cfg, fire.fire_id)
        path.parent.mkdir(parents=True, exist_ok=True)
        np.savez_compressed(path, label=label, **{m: maps[m] for m in (MODEL, BASELINE)})
        return label, {m: maps[m] for m in (MODEL, BASELINE)}

    table = compare(cfg, scored_fires(cfg), predicted)
    table.to_csv(reports(cfg) / "map_count_check.csv", index=False)
    webmap.assert_equal(table)
    return {"fires": int(table["fire_id"].nunique()), "values_compared": len(table), "differences": int((table["difference"] != 0).sum())}


def facts(cfg: Config, group: str, fire_id: str) -> dict:
    """What the panel shows, from the committed files of Phase 8."""
    folder, prefix = cfg.paths.reports / "phase_08", "" if group == OFFICIAL else "supplementary_"
    scores = pd.read_csv(folder / "recheck_per_fire.csv")
    scores = scores[(scores["result"] == group) & (scores["fire_id"] == fire_id)].set_index("method")
    pair = pd.read_csv(folder / f"{prefix}image_pairs.csv").set_index("fire_id").loc[fire_id]
    recorded = pd.read_csv(folder / "test_fires.csv").set_index("fire_id").loc[supplement.official_id(fire_id)]
    return {
        "start": pair["start_date"], "end": pair["end_date"], "recorded_start": recorded["start_date"], "pre": pair["pre_date"], "post": pair["post_date"],
        "fire_ha": float(pair["area_ha"]), "scored_ha": float(scores.loc[MODEL, "label_ha"]),
        **{f"{key}_{m}": float(scores.loc[method, key]) for m, method in (("model", MODEL), ("baseline", BASELINE)) for key in ("iou", "area_error_pct")},
    }  # fmt: skip


def headline(cfg: Config) -> dict:
    """The headline and what must always stand next to it (docs/phase_09.md, point 10)."""
    scores = pd.read_csv(cfg.paths.reports / "phase_08" / "recheck_scores.csv").set_index(["result", "fires", "method"])
    data = json.loads((cfg.paths.metrics / "phase_08_data.json").read_text())["test_data"]
    iou = lambda result, fires, method: float(scores.loc[(result, fires, method), "mean_iou"])  # noqa: E731
    return {
        "model": iou(OFFICIAL, "all", MODEL), "baseline": iou(OFFICIAL, "all", BASELINE), "fires": int(data["ready"]), "share_pct": float(data["ready_share_pct"]),
        "snowy_model": iou(SUPPLEMENTARY, "supplementary fire alone", MODEL), "snowy_baseline": iou(SUPPLEMENTARY, "supplementary fire alone", BASELINE),
    }  # fmt: skip


def make_map(cfg: Config) -> dict:
    settings, fires = webmap.load_settings(cfg), scored_fires(cfg)
    kept = {}

    def saved(fire, own_cfg: Config) -> tuple[np.ndarray, dict]:
        with np.load(saved_maps(cfg, fire.fire_id)) as file:
            maps = {m: file[m] for m in (MODEL, BASELINE)}
        label, _ = dataset.read_labels(fire.fire_id, own_cfg)
        kept[fire.fire_id] = (label, maps)
        return label, maps

    webmap.assert_equal(compare(cfg, fires, saved))  # before any overlay is written
    out = cfg.repo_root / settings["output"]
    overlays = out / "overlays"
    overlays.mkdir(parents=True, exist_ok=True)
    page, rows = [], []
    for group, fire, own_cfg in fires:
        (label, maps), source = kept.pop(fire.fire_id), imagery.fire_geobox(fire.geometry, cfg)
        target = webmap.web_grid(source, settings["max_overlay_pixels"])
        bounds, metres = webmap.corners(target), webmap.ground_metres(target)
        drawn = webmap.outline(fire.geometry, settings["outline_tolerance_pixels"] * metres, cfg)
        bands = cfg.imagery.figure_false_colour
        for role in (PRE, POST):
            colour = dataset.read_features(fire.fire_id, [f"{role}_{b}" for b in bands], own_cfg) * cfg.features.reflectance_scale / cfg.imagery.figure_false_colour_max
            webmap.Image.fromarray(webmap.reduce_image(np.clip(colour, 0, 1), source, target)).save(overlays / f"{fire.fire_id}_{role}.webp", quality=settings["image_quality"], method=6)
        layers = {
            "model": (webmap.prediction_classes(label, maps[MODEL]), webmap.PREDICTION, settings["prediction_colours"]),
            "errors_model": (webmap.error_classes(label, maps[MODEL]), webmap.ERRORS, settings["error_colours"]),
            "errors_baseline": (webmap.error_classes(label, maps[BASELINE]), webmap.ERRORS, settings["error_colours"]),
        }
        for name, (classes, codes, colours) in layers.items():
            path = overlays / f"{fire.fire_id}_{name}.png"
            webmap.write_classes(webmap.reduce_classes(classes, source, target), codes, colours, path)
            shown = webmap.read_classes(path)  # the checks use the finished file
            full, reduced = webmap.class_shares(classes, codes), webmap.class_shares(shown, codes)
            row = {"fire_id": fire.fire_id, "layer": name, "width": shown.shape[1], "height": shown.shape[0], "metres_per_pixel": round(metres, 1)}
            row["largest_share_change_points"] = round(max(abs(full[n] - reduced[n]) for n in codes), 3)
            if codes is webmap.ERRORS:
                row |= webmap.alignment(shown, bounds, drawn)
            rows.append(row)
        page.append({
            "id": fire.fire_id, "name": settings["names"][fire.fire_id], "group": group, "bounds": bounds, "metres": round(metres), "outline": drawn, **facts(cfg, group, fire.fire_id),
        })  # fmt: skip
        print(f"overlays {fire.fire_id}: {target.shape[1]} x {target.shape[0]} pixels of {metres:.0f} m", flush=True)
    table = pd.DataFrame(rows)
    table.to_csv(reports(cfg) / "map_overlay_check.csv", index=False)
    aligned = table.dropna(subset=["inside_outline_pct"])
    if (aligned["inside_outline_pct"] < settings["min_inside_outline_pct"]).any() or any(s != [0, 0] for s in aligned["best_shift"]):
        raise webmap.MapError(f"An overlay does not line up with the outline:\n{aligned.to_string(index=False)}")
    data = {
        "headline": headline(cfg), "fires": page, "basemap": settings["basemap"],
        "colours": {"errors": settings["error_colours"], "model": settings["prediction_colours"]},
    }  # fmt: skip
    html = Path(__file__).with_name(TEMPLATE).read_text(encoding="utf-8")
    leaflet = settings["leaflet"]
    for key, value in {"LEAFLET_VERSION": leaflet["version"], "JS_INTEGRITY": leaflet["js_integrity"], "CSS_INTEGRITY": leaflet["css_integrity"], "DATA": json.dumps(data, separators=(",", ":"))}.items():
        html = html.replace(f"%%{key}%%", value)
    (out / "index.html").write_text(html, encoding="utf-8")
    size = sum(f.stat().st_size for f in out.rglob("*") if f.is_file()) / 1e6
    if size > settings["max_total_mb"]:
        raise webmap.MapError(f"{out.name} holds {size:.1f} MB, above {settings['max_total_mb']} MB")
    return {
        "size_mb": round(size, 1), "overlays": len(table) + 2 * len(page), "metres_per_pixel": {p["id"]: p["metres"] for p in page},
        "largest_class_share_change_points": float(table["largest_share_change_points"].max()),
        "min_scored_pixels_on_the_right_side_of_the_outline_pct": float(aligned["inside_outline_pct"].min()), "best_shift_is_zero_for_every_overlay": True,
    }  # fmt: skip


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--step", choices=["check", "map"])
    parser.add_argument("--junit-xml", type=Path, nargs="+", help="one or more files; the counts are added up")
    args = parser.parse_args()
    if not args.step and not args.junit_xml:
        parser.error("give --step or --junit-xml")
    cfg = load_config()
    target = cfg.paths.metrics / "phase_09.json"
    metrics = json.loads(target.read_text()) if target.exists() else {"phase": PHASE}
    if args.step:
        key, step = {"check": ("map_count_check", check), "map": ("map", make_map)}[args.step]
        metrics[key] = {"generated_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"), **step(cfg)}
    if args.junit_xml:
        metrics["pytest"] = phase_08.pytest_counts(args.junit_xml)
    target.write_text(json.dumps(metrics, indent=2, allow_nan=False) + "\n")
    print(f"Wrote {target.relative_to(cfg.repo_root)}")


if __name__ == "__main__":
    main()
