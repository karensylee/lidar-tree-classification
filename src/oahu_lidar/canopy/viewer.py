"""Hawaiʻi Tree Canopy Viewer (USFS / Kaulunani, EarthDefine, imagery to 2020) as an independent comparison.

The layer is published only as a cached tile service (PNG, Web Mercator, cached to zoom 17, about
1.1 m per pixel at Honolulu). Canopy is drawn in one colour, (38, 115, 0), with anti-aliased edges, so a
pixel with alpha >= 128 is canopy. Tiles are mosaicked per pilot block and resampled to the block's 1 m
grid in EPSG:6634.
"""
import io
import math

import matplotlib.image as mpimg
import numpy as np
import rasterio
from rasterio.transform import from_origin
from rasterio.warp import Resampling, reproject

from ..acquire import _get, _session

URL = "https://tiles.arcgis.com/tiles/gGHDlz6USftL5Pau/arcgis/rest/services/Hawaii_Tree_Canopy_2020/MapServer"
ZOOM = 17
ORIGIN = 20037508.342789244


def _tile_xy(lon, lat, z):
    n = 2 ** z
    x = (lon + 180) / 360 * n
    y = (1 - math.asinh(math.tan(math.radians(lat))) / math.pi) / 2 * n
    return x, y


def canopy_on_grid(bounds_6634, cell=1.0, sess=None):
    """Viewer canopy (bool) on a grid covering bounds (EPSG:6634); None where no tile exists."""
    from pyproj import Transformer
    sess = sess or _session()
    to_ll = Transformer.from_crs("EPSG:6634", "EPSG:4326", always_xy=True)
    lon0, lat0, lon1, lat1 = to_ll.transform_bounds(*bounds_6634, densify_pts=11)
    x0, y1 = _tile_xy(lon0, lat0, ZOOM)
    x1, y0 = _tile_xy(lon1, lat1, ZOOM)
    cols, rows = range(int(x0), int(x1) + 1), range(int(y0), int(y1) + 1)
    mosaic = np.zeros((len(rows) * 256, len(cols) * 256), np.float32)
    have = np.zeros_like(mosaic, bool)
    for i, r in enumerate(rows):
        for j, c in enumerate(cols):
            resp = sess.get(f"{URL}/tile/{ZOOM}/{r}/{c}", timeout=60)
            if resp.status_code != 200 or not resp.headers.get("content-type", "").startswith("image"):
                continue
            a = mpimg.imread(io.BytesIO(resp.content), format="png")
            mosaic[i * 256:(i + 1) * 256, j * 256:(j + 1) * 256] = a[..., 3] if a.shape[2] == 4 else 0
            have[i * 256:(i + 1) * 256, j * 256:(j + 1) * 256] = True
    size = 2 * ORIGIN / 2 ** ZOOM
    src_tf = from_origin(-ORIGIN + cols[0] * size, ORIGIN - rows[0] * size, size / 256, size / 256)
    nx = int(round((bounds_6634[2] - bounds_6634[0]) / cell))
    ny = int(round((bounds_6634[3] - bounds_6634[1]) / cell))
    dst_tf = from_origin(bounds_6634[0], bounds_6634[3], cell, cell)
    out = np.zeros((ny, nx), np.float32)
    cov = np.zeros((ny, nx), np.float32)
    for src, dst in [(mosaic, out), (have.astype(np.float32), cov)]:
        reproject(src, dst, src_transform=src_tf, src_crs="EPSG:3857", dst_transform=dst_tf, dst_crs="EPSG:6634",
                  resampling=Resampling.nearest)
    return out >= 0.5, cov > 0.5, dst_tf
