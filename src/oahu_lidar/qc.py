"""Per-tile point-level QC: density, dates, classes, flags and a provisional vegetation structure profile."""
import json
import logging
from concurrent.futures import ProcessPoolExecutor
from datetime import datetime, timedelta

import laspy
import numpy as np
import pandas as pd
from scipy import ndimage
from tqdm.auto import tqdm

log = logging.getLogger(__name__)
GPS_EPOCH = datetime(1980, 1, 6)


def gps_to_dates(gps_time, time_type):
    """UTC days from GPS time. Values above one week are standard time even if the header flag says week time."""
    if len(gps_time) == 0:
        return []
    t = np.asarray(gps_time, np.float64)
    t = t[t > 0]
    if len(t) == 0:
        return []
    if t.max() > 1e9:
        secs = t
    elif time_type == "STANDARD" or t.max() > 604800 * 1.01:
        secs = t + 1e9
    else:
        return []
    days = np.unique((secs // 86400).astype(np.int64))
    return [(GPS_EPOCH + timedelta(days=int(d))).date().isoformat() for d in days]


def _grid_index(x, y, x0, y0, cell, nx, ny):
    ix = np.clip(((x - x0) / cell).astype(np.int64), 0, nx - 1)
    iy = np.clip(((y - y0) / cell).astype(np.int64), 0, ny - 1)
    return iy * nx + ix


def _ground_surface(x, y, z, ground, x0, y0, cell, nx, ny):
    surf = np.full(nx * ny, np.inf)
    if ground.any():
        np.minimum.at(surf, _grid_index(x[ground], y[ground], x0, y0, cell, nx, ny), z[ground])
    surf = surf.reshape(ny, nx)
    empty = ~np.isfinite(surf)
    if empty.all():
        return None
    if empty.any():
        _, (iy, ix) = ndimage.distance_transform_edt(empty, return_indices=True)
        surf = surf[iy, ix]
    return surf.ravel()


def tile_stats(path, qc, workunit=None):
    las = laspy.read(path)
    h = las.header
    dims = set(las.point_format.dimension_names)
    x, y, z = np.asarray(las.x), np.asarray(las.y), np.asarray(las.z)
    cls = np.asarray(las.classification)
    rn, nr = np.asarray(las.return_number), np.asarray(las.number_of_returns)
    withheld = np.asarray(las.withheld, bool) if "withheld" in dims else np.zeros(len(x), bool)
    overlap = np.asarray(las.overlap, bool) if "overlap" in dims else np.zeros(len(x), bool)
    valid = ~np.isin(cls, qc["exclude_classes"]) & ~withheld
    first = valid & (rn == 1)

    cell = qc["density_cell_m"]
    x0, y0 = h.mins[0], h.mins[1]
    nx = max(1, int(np.ceil((h.maxs[0] - x0) / cell)))
    ny = max(1, int(np.ceil((h.maxs[1] - y0) / cell)))
    idx = _grid_index(x, y, x0, y0, cell, nx, ny)
    land = np.bincount(idx[valid], minlength=nx * ny) > 0
    water_only = (np.bincount(idx[cls == 9], minlength=nx * ny) > 0) & ~land
    first_d = np.bincount(idx[first], minlength=nx * ny)[land] / cell ** 2
    all_d = np.bincount(idx[valid], minlength=nx * ny)[land] / cell ** 2
    ground = (cls == 2) & ~withheld
    ground_d = np.bincount(idx[ground], minlength=nx * ny)[land] / cell ** 2

    gcell = qc["ground_cell_m"]
    gnx, gny = max(1, int(np.ceil((h.maxs[0] - x0) / gcell))), max(1, int(np.ceil((h.maxs[1] - y0) / gcell)))
    surf = _ground_surface(x, y, z, ground, x0, y0, gcell, gnx, gny)
    struct = {}
    if surf is not None and first.any():
        hag = z - surf[_grid_index(x, y, x0, y0, gcell, gnx, gny)]
        canopy = first & (hag > qc["canopy_height_m"])
        chm = np.full(nx * ny, -np.inf)
        np.maximum.at(chm, idx[first], hag[first])
        chm = np.where(np.isfinite(chm), chm, np.nan)[land]
        canopy_cells = np.bincount(idx[canopy], minlength=nx * ny)[land]
        struct = {
            "canopy_cover": float(canopy.sum() / first.sum()),
            "chm_p50": float(np.nanpercentile(chm, 50)),
            "chm_p95": float(np.nanpercentile(chm, 95)),
            "chm_max": float(np.nanmax(chm)),
            "canopy_first_density_median": float(np.median(canopy_cells[canopy_cells > 0] / cell ** 2))
            if (canopy_cells > 0).any() else 0.0,
            "canopy_all_points_per_m2": float(((valid & (hag > qc["canopy_height_m"])).sum())
                                             / max(1, (canopy_cells > 0).sum() * cell ** 2)),
            "_chm": chm[np.isfinite(chm)],
        }

    pulses = first.sum()
    scan = np.abs(np.asarray(las.scan_angle) * 0.006) if "scan_angle" in dims else (
        np.abs(np.asarray(las.scan_angle_rank)) if "scan_angle_rank" in dims else np.array([np.nan]))
    inten = np.asarray(las.intensity)
    gps = np.asarray(las.gps_time) if "gps_time" in dims else np.array([])
    classes, counts = np.unique(cls, return_counts=True)
    land_area = land.sum() * cell ** 2
    row = {
        "path": str(path),
        "workunit": workunit,
        "version": str(h.version),
        "point_format": h.point_format.id,
        "crs": (h.parse_crs().to_string() if h.parse_crs() else None),
        "points": int(len(x)),
        "land_area_m2": float(land_area),
        "water_only_area_m2": float(water_only.sum() * cell ** 2),
        "pulse_density_mean": float(pulses / land_area) if land_area else 0.0,
        "pulse_density_p05": float(np.percentile(first_d, 5)) if land.any() else 0.0,
        "pulse_density_p50": float(np.median(first_d)) if land.any() else 0.0,
        "pulse_density_p95": float(np.percentile(first_d, 95)) if land.any() else 0.0,
        "point_density_p50": float(np.median(all_d)) if land.any() else 0.0,
        "ground_density_p50": float(np.median(ground_d)) if land.any() else 0.0,
        "ground_void_frac": float((ground_d == 0).mean()) if land.any() else 0.0,
        **{f"frac_cells_ge_{k}": float((first_d >= v).mean()) if land.any() else 0.0
           for k, v in qc["ql_thresholds"].items()},
        "multi_return_frac": float((nr[first] > 1).mean()) if pulses else 0.0,
        "max_returns": int(nr.max()) if len(nr) else 0,
        "class_counts": json.dumps({int(c): int(n) for c, n in zip(classes, counts)}),
        "withheld": int(withheld.sum()),
        "overlap": int(overlap.sum()),
        "flightlines": int(len(np.unique(las.point_source_id))),
        "scan_channels": int(len(np.unique(las.scanner_channel))) if "scanner_channel" in dims else None,
        "scan_angle_p95": float(np.nanpercentile(scan, 95)),
        "intensity_p50": float(np.median(inten)) if len(inten) else None,
        "intensity_p99": float(np.percentile(inten, 99)) if len(inten) else None,
        "intensity_max": int(inten.max()) if len(inten) else None,
        "gps_time_type": h.global_encoding.gps_time_type.name,
        "dates": json.dumps(gps_to_dates(gps, h.global_encoding.gps_time_type.name)),
        **{k: v for k, v in struct.items() if not k.startswith("_")},
    }
    return row, first_d, struct.get("_chm", np.array([]))


def _worker(args):
    path, qc, wu = args
    try:
        return tile_stats(path, qc, wu)
    except Exception as exc:
        return {"path": str(path), "workunit": wu, "error": repr(exc)}, np.array([]), np.array([])


def run(cfg, downloads, workers=None):
    qc = cfg["qc"]
    ok = downloads[downloads["path"].notna()]
    if qc.get("max_tiles"):
        ok = ok.groupby("workunit", group_keys=False).head(qc["max_tiles"])
    bins = np.arange(0, qc["density_hist_max"] + 1, 1.0)
    hbins = np.arange(0, 61, 1.0)
    rows, dens_hist, chm_hist = [], {}, {}
    with ProcessPoolExecutor(workers) as ex:
        jobs = [(r.path, qc, r.workunit) for r in ok.itertuples()]
        for row, fd, chm in tqdm(ex.map(_worker, jobs), total=len(jobs), desc="tile qc"):
            rows.append(row)
            wu = row["workunit"]
            dens_hist[wu] = dens_hist.get(wu, 0) + np.histogram(np.clip(fd, 0, bins[-1]), bins)[0]
            chm_hist[wu] = chm_hist.get(wu, 0) + np.histogram(np.clip(chm, 0, hbins[-1]), hbins)[0]
    df = pd.DataFrame(rows)
    out = cfg["_paths"]["qc"]
    df.to_parquet(out / "tile_stats.parquet")
    np.savez(out / "histograms.npz", density_bins=bins, chm_bins=hbins,
             **{f"density__{k}": v for k, v in dens_hist.items()},
             **{f"chm__{k}": v for k, v in chm_hist.items()})
    return df
