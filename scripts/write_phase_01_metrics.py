"""Write reports/metrics/phase_01.json from the outputs of the Phase 1 rebuild check.

Every value comes from a file or command output, not typed by hand:
  - pinned versions: environment.yml, checked against `conda list --json` of the rebuilt env
  - pytest counts: pytest --junitxml output
  - pytest time: the summary line in pytest's terminal output
  - GDAL and PROJ versions: the output of scripts/smoke_test.py
  - smoke test exit code, rebuild time, git commit: passed in from the shell that ran them
"""

from __future__ import annotations

import argparse
import json
import platform
import re
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path

import yaml

from victoria_burnt.config import load_config


def pinned_versions(env_file: Path) -> dict[str, str]:
    spec = yaml.safe_load(env_file.read_text())
    pins = {}
    for dep in spec["dependencies"]:
        if isinstance(dep, str):
            name, _, ver = dep.partition("=")
            pins[name] = ver.lstrip("=")
    return pins


def pytest_counts(junit_xml: Path) -> dict[str, int]:
    root = ET.parse(junit_xml).getroot()
    suite = root if root.tag == "testsuite" else root.find("testsuite")
    total = int(suite.get("tests"))
    failed = int(suite.get("failures")) + int(suite.get("errors"))
    skipped = int(suite.get("skipped"))
    return {"total": total, "passed": total - failed - skipped, "failed": failed, "skipped": skipped}


def pytest_time(pytest_output: Path, expected_passed: int) -> dict[str, str | float]:
    """Read the summary line, e.g. "33 passed in 0.16s", and check it against the junit counts."""
    matches = re.findall(r"^=*\s*((?:\d+ \w+, )*(\d+) passed.* in ([\d.]+)s)", pytest_output.read_text(), re.M)
    if len(matches) != 1:
        raise SystemExit(f"Expected one pytest summary line in {pytest_output}, found {len(matches)}")
    line, passed, seconds = matches[0]
    if int(passed) != expected_passed:
        raise SystemExit(f"pytest output says {passed} passed, junit XML says {expected_passed}")
    return {"summary_line": line, "time_seconds": float(seconds)}


def native_versions(smoke_output: Path) -> dict[str, str]:
    text = smoke_output.read_text()
    versions = {}
    for name in ("GDAL", "PROJ"):
        matches = re.findall(rf"^{name}\s+(\S+)$", text, re.M)
        if len(matches) != 1:
            raise SystemExit(f"Expected one {name} line in {smoke_output}, found {len(matches)}")
        versions[name] = matches[0]
    return versions


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--conda-list-json", type=Path, required=True)
    parser.add_argument("--junit-xml", type=Path, required=True)
    parser.add_argument("--pytest-output", type=Path, required=True)
    parser.add_argument("--smoke-output", type=Path, required=True)
    parser.add_argument("--smoke-exit-code", type=int, required=True)
    parser.add_argument("--rebuild-seconds", type=float, required=True)
    parser.add_argument("--git-commit", required=True)
    args = parser.parse_args()

    cfg = load_config()
    pins = pinned_versions(cfg.repo_root / "environment.yml")
    installed = {p["name"]: p["version"] for p in json.loads(args.conda_list_json.read_text())}
    mismatches = {n: {"pinned": v, "installed": installed.get(n)} for n, v in pins.items() if installed.get(n) != v}
    if mismatches:
        raise SystemExit(f"Installed versions differ from environment.yml: {mismatches}")

    counts = pytest_counts(args.junit_xml)
    metrics = {
        "phase": 1,
        "generated_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "git_commit": args.git_commit,
        "platform": f"{platform.system()} {platform.machine()}",
        "python_version": platform.python_version(),
        "native_libraries": native_versions(args.smoke_output),
        "pinned_packages": pins,
        "pinned_match_installed": True,
        "n_packages_installed": len(installed),  # conda packages + the editable victoria-burnt
        "pytest": {**counts, **pytest_time(args.pytest_output, counts["passed"])},
        "smoke_test_exit_code": args.smoke_exit_code,
        "rebuild_seconds": round(args.rebuild_seconds, 1),
    }
    out = cfg.paths.metrics / "phase_01.json"
    out.write_text(json.dumps(metrics, indent=2) + "\n")
    print(f"Wrote {out}")


if __name__ == "__main__":
    main()
