"""Download the Fire History labels and the LGA boundaries, untouched, into data/raw/.

Finished pages are kept, so an interrupted run can be restarted. To force a new
download, delete data/raw/fire_history and data/raw/lga first.
"""

from __future__ import annotations

import json

from victoria_burnt.config import load_config
from victoria_burnt.download import download_source


def main() -> None:
    cfg = load_config()
    for source in (cfg.sources.lga, cfg.sources.fire_history):
        print(json.dumps(download_source(cfg, source), indent=2), flush=True)


if __name__ == "__main__":
    main()
