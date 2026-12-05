"""C3: per-tile canopy mapping from lidar points, optional NAIP NDVI and a building mask."""
from dataclasses import dataclass

import numpy as np
from scipy import ndimage
from scipy.interpolate import LinearNDInterpolator
from scipy.spatial import Delaunay, cKDTree


@dataclass
class Grid:
    x0: float          # west edge
    y1: float          # north edge
    nx: int
    ny: int
    cell: float

    @classmethod
    def from_bounds(cls, bounds, cell):
        x0, y0, x1, y1 = bounds
        return cls(x0, y1, int(round((x1 - x0) / cell)), int(round((y1 - y0) / cell)), cell)

    @property
    def bounds(self):
        return (self.x0, self.y1 - self.ny * self.cell, self.x0 + self.nx * self.cell, self.y1)

    @property
    def transform(self):
        from rasterio.transform import from_origin
        return from_origin(self.x0, self.y1, self.cell, self.cell)

    def index(self, x, y):
        col = np.floor((x - self.x0) / self.cell).astype(np.int64)
        row = np.floor((self.y1 - y) / self.cell).astype(np.int64)
        ok = (col >= 0) & (col < self.nx) & (row >= 0) & (row < self.ny)
        return row, col, ok

    def centers(self):
        xs = self.x0 + (np.arange(self.nx) + 0.5) * self.cell
        ys = self.y1 - (np.arange(self.ny) + 0.5) * self.cell
        return np.meshgrid(xs, ys)

    def window(self, core):
        """Row/column slices of this grid that cover the core bounds."""
        c0 = int(round((core[0] - self.x0) / self.cell))
        c1 = int(round((core[2] - self.x0) / self.cell))
        r0 = int(round((self.y1 - core[3]) / self.cell))
        r1 = int(round((self.y1 - core[1]) / self.cell))
        return slice(r0, r1), slice(c0, c1)


def _reduce(grid, row, col, values, how, fill=np.nan):
    out = np.full(grid.ny * grid.nx, fill, np.float64)
    flat = row * grid.nx + col
    if how == "max":
        out[:] = -np.inf
        np.maximum.at(out, flat, values)
        out[np.isneginf(out)] = fill
    elif how == "min":
        out[:] = np.inf
        np.minimum.at(out, flat, values)
        out[np.isposinf(out)] = fill
    elif how == "sum":
        out[:] = 0
        np.add.at(out, flat, values)
    return out.reshape(grid.ny, grid.nx)


def dtm(grid, gx, gy, gz):
    """Ground TIN sampled at cell centres.

    One lowest ground point per cell keeps the TIN small. A ring of perimeter points (height of the
    nearest ground point) puts every cell centre inside the hull: SciPy otherwise falls back to a
    brute-force simplex search for each query outside the hull, which made 1 km blocks take hours.
    Coordinates are shifted to the grid origin for Qhull precision and speed.
    """
    row, col, ok = grid.index(gx, gy)
    flat = (row * grid.nx + col)[ok]
    order = np.lexsort((gz[ok], flat))
    first = np.r_[True, flat[order][1:] != flat[order][:-1]]
    sel = np.flatnonzero(ok)[order[first]]
    x0, y0, x1, y1 = grid.bounds
    px, py, pz = gx[sel] - x0, gy[sel] - y0, gz[sel]
    pad, step = grid.cell, max(grid.cell * 4, 2.0)
    w, h = x1 - x0, y1 - y0
    ex = np.arange(-pad, w + pad + step, step)
    ey = np.arange(-pad, h + pad + step, step)
    ring = np.r_[np.c_[ex, np.full_like(ex, -pad)], np.c_[ex, np.full_like(ex, h + pad)],
                 np.c_[np.full_like(ey, -pad), ey], np.c_[np.full_like(ey, w + pad), ey]]
    _, nn = cKDTree(np.c_[px, py]).query(ring)
    tri = Delaunay(np.r_[np.c_[px, py], ring])
    cx, cy = grid.centers()
    surf = LinearNDInterpolator(tri, np.r_[pz, pz[nn]])(cx - x0, cy - y0)
    holes = np.isnan(surf)
    if holes.any() and (~holes).any():
        idx = ndimage.distance_transform_edt(holes, return_distances=False, return_indices=True)
        surf = surf[tuple(idx)]
    return surf, len(sel)


def _ratio3(num, den):
    k = np.ones((3, 3))
    n = ndimage.convolve(num, k, mode="nearest")
    d = ndimage.convolve(den, k, mode="nearest")
    with np.errstate(invalid="ignore", divide="ignore"):
        return np.where(d > 0, n / d, 0.0)


def surfaces(grid, pts, mcfg, ground_classes, exclude):
    """CHM and structural evidence rasters from a point dict (x, y, z, classification, returns, withheld)."""
    cls = pts["classification"]
    valid = ~np.isin(cls, exclude)
    if "withheld" in pts:
        valid &= ~pts["withheld"]
    g = valid & np.isin(cls, ground_classes)
    if g.sum() < 3:
        raise RuntimeError("fewer than 3 ground points")
    ground, n_tin = dtm(grid, pts["x"][g], pts["y"][g], pts["z"][g])

    row, col, ok = grid.index(pts["x"], pts["y"])
    keep = valid & ok
    row, col = row[keep], col[keep]
    hag = pts["z"][keep] - ground[row, col]
    tall = hag > mcfg["max_hag_m"]
    n_tall = int(tall.sum())
    row, col, hag = row[~tall], col[~tall], hag[~tall]
    rn = pts["return_number"][keep][~tall]
    nr = pts["number_of_returns"][keep][~tall]
    first = rn == 1

    chm = _reduce(grid, row, col, hag, "max")
    empty = np.isnan(chm)
    filled = ndimage.maximum_filter(np.where(empty, -np.inf, chm), size=3)
    chm = np.where(empty & np.isfinite(filled), filled, chm)
    chm = np.clip(np.nan_to_num(chm, nan=0.0), 0, None)

    multi = _ratio3(_reduce(grid, row[first], col[first], (nr[first] > 1).astype(float), "sum"),
                    _reduce(grid, row[first], col[first], np.ones(first.sum()), "sum"))
    up = hag >= 1.0
    hi = _reduce(grid, row[up], col[up], hag[up], "max")
    lo = _reduce(grid, row[up], col[up], hag[up], "min")
    spread = ndimage.maximum_filter(np.nan_to_num(hi - lo, nan=0.0), size=3)

    gr, gc, gok = grid.index(pts["x"][g], pts["y"][g])
    gcount = _reduce(grid, gr[gok], gc[gok], np.ones(gok.sum()), "sum")
    k = max(1, int(round(10 / grid.cell)))
    gdens = ndimage.uniform_filter(gcount, size=k, mode="nearest") / grid.cell ** 2
    water = _reduce(grid, row, col, (cls[keep][~tall] == 9).astype(float), "sum") > 0
    return {
        "chm": chm, "multi": multi, "spread": spread, "dtm": ground,
        "sparse_ground": gdens < mcfg["min_ground_per_m2"], "water_return": water,
        "n_points": int(keep.sum()), "n_ground_tin": n_tin, "n_above_max_hag": n_tall,
    }


EVIDENCE_BITS = {0: "ndvi_pass", 1: "structure_pass", 2: "footprint", 3: "lidar_roof",
                 4: "sparse_ground", 5: "no_imagery", 6: "water_return"}


def _remove_small(mask, min_cells):
    lab, n = ndimage.label(mask)
    if not n:
        return mask
    small = np.bincount(lab.ravel()) < min_cells
    small[0] = False
    return mask & ~small[lab]


def ndvi(rgbn):
    red, nir = rgbn[0].astype(np.float32), rgbn[3].astype(np.float32)
    with np.errstate(invalid="ignore", divide="ignore"):
        v = (nir - red) / (nir + red)
    v[(rgbn == 0).all(axis=0)] = np.nan
    return v


def canopy_masks(s, mcfg, h_list, cell, ndvi_arr=None, roof_mask=None):
    """Canopy mask per height threshold, and evidence bit flags (see EVIDENCE_BITS)."""
    chm = s["chm"]
    struct = (s["multi"] >= mcfg["multi_min"]) & (s["spread"] >= mcfg["spread_min"])
    has_img = np.isfinite(ndvi_arr) if ndvi_arr is not None else np.zeros_like(struct)
    veg_img = has_img & (np.nan_to_num(ndvi_arr, nan=-1) >= mcfg["ndvi_min"]) if ndvi_arr is not None else has_img
    veg = veg_img | struct
    roof = np.zeros_like(struct) if roof_mask is None else roof_mask.astype(bool)
    flat_roof = (chm >= 2.0) & (s["multi"] < 0.1) & (s["spread"] < 0.3) & ~veg_img
    min_cells = int(np.ceil(mcfg["roof_min_m2"] / cell ** 2))
    lidar_roof = _remove_small(flat_roof, min_cells)
    on_roof = roof | lidar_roof
    both = veg_img & struct
    patch_cells = max(1, int(np.ceil(mcfg["min_patch_m2"] / cell ** 2)))
    hole_cells = max(1, int(np.ceil(mcfg["fill_hole_m2"] / cell ** 2)))
    masks = {}
    for h in h_list:
        m = (chm >= h) & veg & (~on_roof | both)
        m = ndimage.binary_opening(m, structure=ndimage.generate_binary_structure(2, 1))
        lab, n = ndimage.label(m)
        if n:
            area = np.bincount(lab.ravel())
            tallest = ndimage.maximum(chm, lab, index=np.arange(n + 1))
            drop = (area < patch_cells) & (np.asarray(tallest) < mcfg["keep_small_if_taller_m"])
            drop[0] = False
            m[drop[lab]] = False
        m = ~_remove_small(~m, hole_cells)
        masks[h] = m
    evidence = (veg_img.astype(np.uint8) | (struct.astype(np.uint8) << 1) | (roof.astype(np.uint8) << 2)
                | (lidar_roof.astype(np.uint8) << 3) | (s["sparse_ground"].astype(np.uint8) << 4)
                | ((~has_img).astype(np.uint8) << 5) | (s["water_return"].astype(np.uint8) << 6))
    return masks, evidence


def pack(masks, h_list):
    out = np.zeros(next(iter(masks.values())).shape, np.uint8)
    for i, h in enumerate(h_list):
        out |= masks[h].astype(np.uint8) << i
    return out


def unpack(packed, h_list, h):
    return (packed >> h_list.index(h)) & 1 == 1


def thin_pulses(pts, target, area_m2, seed):
    """Keep whole pulses at random so first-return density matches target (pulses per m2)."""
    first = pts["return_number"] == 1
    density = first.sum() / area_m2
    if density <= target:
        return pts, density, density
    p = target / density
    key = np.round(pts["gps_time"], 7) * 1e3 + pts["point_source_id"]
    _, inv = np.unique(key, return_inverse=True)
    rng = np.random.default_rng(seed)
    keep_pulse = rng.random(inv.max() + 1) < p
    keep = keep_pulse[inv]
    out = {k: v[keep] for k, v in pts.items()}
    return out, density, (out["return_number"] == 1).sum() / area_m2
