"""Phase 8 Part B: compute the test scores again from counts.csv, without the frozen summary functions.

Standard library only. It compares with summary.csv (every row, 4 decimals) and reports/metrics/phase_08.json (all valid
pixels), and compares the valid pixels per fire with the dataset summaries. It changes no result.
  python scripts/recheck_scores.py
Writes reports/phase_08/recheck_per_fire.csv and recheck_scores.csv.
"""

from __future__ import annotations

import csv
import json
from collections import defaultdict
from pathlib import Path

REPORTS = Path(__file__).resolve().parents[1] / "reports"
TEST, PHASE = REPORTS / "phase_08" / "test", REPORTS / "phase_08"
SNOWY = "2020-W202045016-C13"
PIXEL_HA = 20 * 20 / 10_000  # 20 m pixels in EPSG:3577
COUNTS = ("tp", "fp", "fn", "tn")
TOLERANCE = 0.000051  # summary.csv has 4 decimals


def rows_of(path: Path) -> list[dict]:
    with path.open(newline="") as file:
        return list(csv.DictReader(file))


def ratio(top: float, bottom: float) -> float:
    return top / bottom if bottom else float("nan")


def score(c: dict) -> dict:
    tp, fp, fn = c["tp"], c["fp"], c["fn"]
    return {
        "iou": ratio(tp, tp + fp + fn), "precision": ratio(tp, tp + fp), "recall": ratio(tp, tp + fn), "f1": ratio(2 * tp, 2 * tp + fp + fn),
        "label_ha": (tp + fn) * PIXEL_HA, "predicted_ha": (tp + fp) * PIXEL_HA, "area_error_pct": 100 * ratio(fp - fn, tp + fn),
    }  # fmt: skip


def read_counts(path: Path) -> dict[tuple, dict[str, dict]]:
    """(scope, reference, subset, method) -> fire -> counts"""
    table: dict = defaultdict(dict)
    for r in rows_of(path):
        key, fire = (r["scope"], r["reference"], r["subset"], r["method"]), r["fire_id"]
        if fire in table[key]:
            raise SystemExit(f"{path}: {fire} appears twice in {key}")
        table[key][fire] = {k: int(r[k]) for k in COUNTS}
    return table


def summarise(whole: dict[str, dict], once: dict[str, dict]) -> dict | None:
    """Mean IoU over the fires on their whole grids; pooled scores and hectares from the pixels counted once."""
    scored = [score(c)["iou"] for c in whole.values() if c["tp"] + c["fn"] > 0]
    total = {k: sum(c[k] for c in once.values()) for k in COUNTS}
    if not scored or not total["tp"] + total["fn"]:
        return None
    pooled = score(total)
    return {"n_fires_scored": len(scored), "mean_iou": sum(scored) / len(scored), **{f"pooled_{k}": pooled[k] for k in ("iou", "precision", "recall", "f1")}, "difference_pct": pooled["area_error_pct"], **total}


def main() -> None:
    metrics = json.loads((REPORTS / "metrics" / "phase_08.json").read_text())["test"]
    per_fire, output, problems, compared = [], [], [], 0

    results = {"official": TEST / "official", "supplementary": TEST / "supplementary" / SNOWY}
    for name, folder in results.items():
        counts = read_counts(folder / "counts.csv")
        fires = sorted({fire for part in counts.values() for fire in part})
        if name == "official" and any(f.endswith("-C13") for f in fires):
            problems.append("a supplementary fire is in the official counts")
        tier = {r["fire_id"]: r["tier"] for r in rows_of(PHASE / "dataset_summary.csv")}

        def sets(key: tuple, name=name, counts=counts) -> dict[str, tuple[dict, dict]]:
            grid, own = counts[("grid", *key)], counts[("own", *key)]
            if name == "official":
                first = {f for f in grid if tier[f] == "1"}
                return {"all": (grid, own), "tier 1": ({f: c for f, c in grid.items() if f in first}, {f: c for f, c in own.items() if f in first})}
            alone = {SNOWY: grid[SNOWY]} if SNOWY in grid else {}
            return {"supplementary fire alone": (alone, alone), "all scored fires with this version": (grid, own)}

        # 1. every row of summary.csv
        summary = {(r["fires"], r["reference"], r["subset"], r["method"]): r for r in rows_of(folder / "summary.csv")}
        mine = {}
        for key in {k[1:] for k in counts}:
            for fires_name, (grid, own) in sets(key).items():
                if (found := summarise(grid, own)) is not None:
                    mine[(fires_name, *key)] = found
        if set(mine) != set(summary):
            problems.append(f"{name}: {len(set(mine) ^ set(summary))} rows are in only one of the two summaries")
        for key in set(mine) & set(summary):
            for column, value in mine[key].items():
                compared += 1
                if not abs(value - float(summary[key][column])) <= TOLERANCE:
                    problems.append(f"{name} {key} {column}: {value} against {summary[key][column]}")

        # 2. phase_08.json, on all valid pixels
        saved = metrics["official"] if name == "official" else metrics["supplementary"][SNOWY]
        for (fires_name, reference, subset, method), found in sorted(mine.items()):
            if (reference, subset) != ("label", "all"):
                continue
            entry = saved[fires_name][method]
            for column, value, digits in (("mean_iou", found["mean_iou"], 4), ("pooled_iou", found["pooled_iou"], 4), ("area_error_pct", found["difference_pct"], 2), ("fires_scored", found["n_fires_scored"], 0)):
                compared += 1
                if abs(value - entry[column]) > 0.51 * 10**-digits:
                    problems.append(f"{name} JSON {fires_name} {method} {column}: {value} against {entry[column]}")
            output.append({"result": name, "fires": fires_name, "method": method, **{k: round(v, 6) if isinstance(v, float) else v for k, v in found.items()}})

        # 3. valid pixels per fire against the dataset summaries, and the per-fire scores
        size = {r["fire_id"]: r for file in ("dataset_summary.csv", "supplementary_dataset_summary.csv") for r in rows_of(PHASE / file)}
        for (scope, reference, subset, method), part in sorted(counts.items()):
            if (scope, reference, subset) != ("grid", "label", "all"):
                continue
            for fire, c in sorted(part.items()):
                compared += 2
                if c["tp"] + c["fn"] != int(size[fire]["burnt"]) or c["fp"] + c["tn"] != int(size[fire]["unburnt"]):
                    problems.append(f"{name} {fire} {method}: burnt or unburnt pixels differ from the dataset summary")
                per_fire.append({"result": name, "fire_id": fire, "method": method, **{k: round(v, 6) for k, v in score(c).items()}, **c})
        print(f"{name}: fires {fires}")

    # 4. the five official fires have the same whole-grid counts in both runs, and the verdict
    a, b = (read_counts(folder / "counts.csv") for folder in results.values())
    for key, part in a.items():
        if key[0] == "grid":
            for fire, c in part.items():
                compared += 1
                if b[key].get(fire) != c:
                    problems.append(f"{fire} {key}: whole-grid counts differ between the two results")
    get = {r["method"]: r for r in output if r["result"] == "official" and r["fires"] == "all"}
    iou = {(r["fire_id"], r["method"]): r["iou"] for r in per_fire if r["result"] == "official"}
    fires = {f for f, _ in iou}
    verdict = {
        "test_target_met": get["model"]["mean_iou"] > get["dnbr_baseline"]["mean_iou"], "beats_baseline_pooled_iou": get["model"]["pooled_iou"] > get["dnbr_baseline"]["pooled_iou"],
        "beats_reference_mean_iou": get["model"]["mean_iou"] > get["dnbr_reference"]["mean_iou"], "beats_reference_pooled_iou": get["model"]["pooled_iou"] > get["dnbr_reference"]["pooled_iou"],
        "fires_better_than_baseline": sum(iou[f, "model"] > iou[f, "dnbr_baseline"] for f in fires), "area_error_within_target": abs(get["model"]["difference_pct"]) <= 15,
    }  # fmt: skip
    for key, value in verdict.items():
        compared += 1
        if metrics["verdict"][key] != value:
            problems.append(f"verdict {key}: {value} against {metrics['verdict'][key]}")

    for name, table in (("recheck_per_fire.csv", per_fire), ("recheck_scores.csv", output)):
        with (PHASE / name).open("w", newline="") as file:
            writer = csv.DictWriter(file, fieldnames=list(table[0]), lineterminator="\n")
            writer.writeheader()
            writer.writerows(table)
    print(f"{compared} values compared, {len(problems)} differences")
    print("\n".join(problems[:20]))
    raise SystemExit(bool(problems))


if __name__ == "__main__":
    main()
