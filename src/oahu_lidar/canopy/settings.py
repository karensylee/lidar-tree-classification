import os
from pathlib import Path

import yaml

from ..config import REPO

ACRE_M2 = 4046.8564224
WORK_EPSG = 6634


def load(path="config/canopy.yaml", lidar_path="config/oahu.yaml"):
    path = Path(path)
    if not path.is_absolute():
        path = REPO / path
    cfg = yaml.safe_load(path.read_text())
    lidar = yaml.safe_load((REPO / lidar_path).read_text())
    cfg["lidar"] = lidar
    root = Path(os.environ.get("OAHU_LIDAR_ROOT", lidar["storage"]["root"])) / cfg["storage"]["subdir"]
    cfg["_paths"] = {k: root / k for k in
                     ["baseline", "boundaries", "inputs", "masks", "geo", "pilot", "tiles", "accuracy",
                      "change", "summaries", "metadata"]}
    cfg["_paths"]["root"] = root
    cfg["_paths"]["meta"] = cfg["_paths"]["metadata"]
    cfg["_paths"]["report"] = REPO / "reports" / "canopy"
    for p in cfg["_paths"].values():
        p.mkdir(parents=True, exist_ok=True)
    cfg["_config_path"] = str(path)
    return cfg
