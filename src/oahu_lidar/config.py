import json
import os
import platform
import subprocess
import sys
from datetime import datetime, timezone
from importlib import metadata
from pathlib import Path

import yaml

REPO = Path(__file__).resolve().parents[2]


def load(path="config/oahu.yaml"):
    path = Path(path)
    if not path.is_absolute():
        path = REPO / path
    cfg = yaml.safe_load(path.read_text())
    root = Path(os.environ.get("OAHU_LIDAR_ROOT", cfg["storage"]["root"]))
    cfg["_paths"] = {
        "root": root,
        "meta": root / "metadata",
        "raw": root / "raw",
        "ept": root / "ept_preview",
        "qc": root / "qc",
        "report": root / "reports" / "checkpoint",
    }
    for p in cfg["_paths"].values():
        p.mkdir(parents=True, exist_ok=True)
    cfg["_config_path"] = str(path)
    return cfg


def _git_commit():
    try:
        return subprocess.check_output(["git", "-C", str(REPO), "rev-parse", "HEAD"], text=True, stderr=subprocess.DEVNULL).strip()
    except Exception:
        return None


def _gpu():
    try:
        return subprocess.check_output(
            ["nvidia-smi", "--query-gpu=name,memory.total", "--format=csv,noheader"], text=True
        ).strip()
    except Exception:
        return None


def write_manifest(cfg, step, extra=None):
    pkgs = {}
    for name in ["laspy", "lazrs", "numpy", "pandas", "pyproj", "scipy", "requests", "pdal", "geopandas",
                 "shapely", "pyogrio", "rasterio", "scikit-learn", "lightgbm", "matplotlib"]:
        try:
            pkgs[name] = metadata.version(name)
        except metadata.PackageNotFoundError:
            pass
    try:
        import rasterio
        pkgs["GDAL"] = rasterio.__gdal_version__
    except ImportError:
        pass
    try:
        import pyproj
        pkgs["PROJ"] = pyproj.proj_version_str
    except ImportError:
        pass
    manifest = {
        "step": step,
        "utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "git_commit": _git_commit(),
        "python": sys.version.split()[0],
        "platform": platform.platform(),
        "gpu": _gpu(),
        "packages": pkgs,
        "config": {k: v for k, v in cfg.items() if not k.startswith("_")},
        **(extra or {}),
    }
    out = cfg["_paths"]["meta"] / f"manifest_{step}.json"
    out.write_text(json.dumps(manifest, indent=2, default=str))
    return out
