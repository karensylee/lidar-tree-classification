"""C2: inputs. Building footprints, NAIP index and windowed reads, processing grid, inventory."""
import json
import logging
import re
from datetime import date

import geopandas as gpd
import numpy as np
import pandas as pd
import rasterio
import shapely
from rasterio.enums import Resampling
from rasterio.features import rasterize
from rasterio.windows import from_bounds

from ..acquire import _get, _session
from . import arcgis
from .settings import ACRE_M2, WORK_EPSG

log = logging.getLogger(__name__)
GDAL_ENV = {"GDAL_DISABLE_READDIR_ON_OPEN": "EMPTY_DIR", "GDAL_HTTP_MULTIRANGE": "YES",
            "GDAL_HTTP_MERGE_CONSECUTIVE_RANGES": "YES", "VSI_CACHE": "TRUE", "GDAL_HTTP_MAX_RETRY": "5",
            "GDAL_HTTP_RETRY_DELAY": "2"}
NAIP_NAME = re.compile(r"(m_(\d{7})_(ne|nw|se|sw)_(\d{2})_060_(\d{8}))\.tif")


def buildings(cfg, refresh=False):
    out = cfg["_paths"]["masks"] / "buildings_cch.parquet"
    if out.exists() and not refresh:
        return gpd.read_parquet(out)
    g = arcgis.fetch(f"{cfg['baseline']['hub']}/{cfg['data']['buildings']}", out_sr=26904)
    g = g.set_crs(WORK_EPSG, allow_override=True)  # ballpark (zero-shift) frame change; see REPLICATION.md
    g.to_parquet(out)
    return g


def naip_index(cfg, refresh=False):
    """Oahu NAIP quarter-quads in UTM 4N with bounds and acquisition date, read from file headers."""
    out = cfg["_paths"]["inputs"] / "naip_oahu.parquet"
    if out.exists() and not refresh:
        return gpd.read_parquet(out)
    base = cfg["data"]["naip"]["base"]
    urls = _get(_session(), f"{base}/urllist9668.txt", 60).text.split()
    rows = []
    for name in sorted({m.group(1) for u in urls if (m := NAIP_NAME.search(u))}):
        m = NAIP_NAME.search(name + ".tif")
        if m.group(4) != "04" or m.group(2)[:5] not in ("21157", "21158"):
            continue
        with rasterio.Env(**GDAL_ENV), rasterio.open(f"/vsicurl/{base}/{name}.tif") as s:
            b = s.bounds
            rows.append({"name": name, "date": date.fromisoformat(f"{m.group(5)[:4]}-{m.group(5)[4:6]}-{m.group(5)[6:]}"),
                         "res": s.res[0], "count": s.count, "epsg": s.crs.to_epsg(),
                         "geometry": shapely.box(b.left, b.bottom, b.right, b.top)})
    g = gpd.GeoDataFrame(rows, crs=WORK_EPSG)
    g.to_parquet(out)
    return g


def naip_window(cfg, grid):
    """NAIP R, G, B, NIR resampled onto a processing grid (uint8, 0 = nodata)."""
    url = f"/vsicurl/{cfg['data']['naip']['base']}/{cfg['data']['naip']['vrt']}"
    with rasterio.Env(**GDAL_ENV), rasterio.open(url) as src:
        win = from_bounds(*grid.bounds, transform=src.transform)
        return src.read(window=win, out_shape=(4, grid.ny, grid.nx), resampling=Resampling.bilinear,
                        boundless=True, fill_value=0)


def naip_dates(naip, geom):
    hit = naip[naip.intersects(geom)]
    return sorted({d.isoformat() for d in hit["date"]})


def rasterize_mask(geoms, grid, all_touched=False):
    geoms = [g for g in geoms if g is not None and not g.is_empty]
    if not geoms:
        return np.zeros((grid.ny, grid.nx), bool)
    return rasterize(((g, 1) for g in geoms), out_shape=(grid.ny, grid.nx), transform=grid.transform,
                     fill=0, dtype="uint8", all_touched=all_touched).astype(bool)


def processing_grid(boundary, size=500):
    """500 m processing tiles (EPSG:6634, aligned to multiples of size) that intersect a boundary."""
    x0, y0, x1, y1 = boundary.bounds
    xs = np.arange(np.floor(x0 / size) * size, x1, size)
    ys = np.arange(np.floor(y0 / size) * size, y1, size)
    boxes = [shapely.box(x, y, x + size, y + size) for x in xs for y in ys]
    g = gpd.GeoDataFrame({"tile": [f"{int(b.bounds[0])}_{int(b.bounds[1])}" for b in boxes]}, geometry=boxes,
                         crs=WORK_EPSG)
    return g[g.intersects(boundary)].reset_index(drop=True)


def run(cfg, refresh=False):
    bdir = cfg["_paths"]["boundaries"]
    res = {}
    b = buildings(cfg, refresh)
    res["buildings_cch"] = len(b)
    naip = naip_index(cfg, refresh)
    res["naip_oahu_tiles"] = len(naip)
    res["naip_date_range"] = [str(naip["date"].min()), str(naip["date"].max())]
    res["naip_tiles_by_month"] = naip["date"].map(lambda d: d.strftime("%Y-%m")).value_counts().sort_index().to_dict()
    land = gpd.read_file(bdir / "oahu_land.gpkg").geometry.iloc[0]
    s13 = gpd.read_file(bdir / "S13.gpkg").geometry.iloc[0]
    for name, geom in [("S13", s13), ("OAHU", land)]:
        tiles = processing_grid(geom.buffer(30))
        tiles.to_parquet(cfg["_paths"]["inputs"] / f"tiles_{name}.parquet")
        cover = shapely.union_all(naip.geometry.values)
        res[f"tiles_{name}"] = len(tiles)
        res[f"naip_missing_ac_{name}"] = float(shapely.area(shapely.difference(geom, cover))) / ACRE_M2
    pts_per_tile = 45.4e9 / 5724
    res["est_points_S13_2023"] = res["tiles_S13"] * pts_per_tile
    res["est_laz_gb_S13_2023"] = res["tiles_S13"] * 532 / 5724
    (cfg["_paths"]["inputs"] / "inputs_summary.json").write_text(json.dumps(res, indent=2, default=str))
    return res
