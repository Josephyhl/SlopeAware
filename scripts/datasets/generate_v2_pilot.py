"""Generate a Dataset V2 pilot from a config (resumable: rerun to continue)."""

import argparse
import json
from pathlib import Path

from slopeaware.dataset.v2 import generate_v2

ROOT = Path(__file__).resolve().parents[2]

if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--config", default=str(ROOT / "configs/dataset_v2_pilot.json"))
    p.add_argument("--workers", type=int, default=6)
    args = p.parse_args()
    cfg = json.loads(Path(args.config).read_text())
    folders = [ROOT / f for f in cfg.get("real_folders", ["data/raw/v2_real"])]
    print(generate_v2(cfg, folders, workers=args.workers))
