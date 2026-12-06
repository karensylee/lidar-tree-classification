"""C4: pilot blocks, 2013 method bridge and the material for Checkpoint C-G."""
import json
from pathlib import Path
import logging
import time

import geopandas as gpd
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import rasterio
import shapely
from pyproj import Transformer
from scipy import ndimage

from ..acquire import _get, _session, ept_points
from . import data, method
from .settings import WORK_EPSG

log = logging.getLogger(__name__)
DIMS = ["x", "y", "z", "classification", "return_number", "number_of_returns", "withheld", "intensity",
        "gps_time", "point_source_id"]


def blocks(cfg):
    p = cfg["pilot"]
    size = p["block_m"]
    to_utm = Transformer.from_crs("EPSG:4326", f"EPSG:{WORK_EPSG}", always_xy=True)
    s13 = gpd.read_file(cfg["_paths"]["boundaries"] / "S13.gpkg").geometry.iloc[0]
    rows = []
    for b in p["blocks"]:
        x, y = to_utm.transform(b["lon"], b["lat"])
        x0, y0 = round(x / 500) * 500 - size / 2, round(y / 500) * 500 - size / 2
        geom = shapely.box(x0, y0, x0 + size, y0 + size)
        rows.append({**b, "x0": x0, "y0": y0, "frac_in_S13": geom.intersection(s13).area / geom.area,
                     "geometry": geom})
    g = gpd.GeoDataFrame(rows, crs=WORK_EPSG)
    g.to_file(cfg["_paths"]["pilot"] / "blocks.gpkg", driver="GPKG")
    return g


def _ept_info(sess, cfg, epoch):
    base = f"{cfg['lidar']['sources']['ept_base']}/{cfg['epochs'][epoch]['ept']}"
    return base, _get(sess, f"{base}/ept.json", 60).json()


def fetch_points(sess, cfg, epoch, bounds, cache_key=None):
    """EPT points for bounds; cached as .npz under canopy/cache when cache_key is given (public data)."""
    path = cfg["_paths"]["root"] / "cache" / f"{epoch}_{cache_key}.npz" if cache_key else None
    if path is not None and path.exists():
        with np.load(path) as z:
            return {k: z[k] for k in z.files}
    base, info = _ept_info(sess, cfg, epoch)
    cols, _ = ept_points(sess, base, info, bounds, WORK_EPSG, timeout=120, node_workers=16)
    pts = {k: cols[k] for k in DIMS if k in cols}
    if path is not None:
        path.parent.mkdir(exist_ok=True)
        tmp = path.with_name(path.stem + ".part.npz")
        np.savez(tmp, **pts)
        tmp.rename(path)
    return pts


def _write(path, arr, grid, dtype, nodata=None):
    prof = {"driver": "GTiff", "height": arr.shape[0], "width": arr.shape[1], "count": 1, "dtype": dtype,
            "crs": f"EPSG:{WORK_EPSG}", "transform": grid.transform, "compress": "deflate", "tiled": True,
            "blockxsize": 256, "blockysize": 256, "nodata": nodata}
    with rasterio.open(path, "w", **prof) as dst:
        dst.write(arr.astype(dtype), 1)


def _core(grid, core, arr):
    rs, cs = grid.window(core)
    return arr[rs, cs]


def _intensity(grid, pts):
    first = pts["return_number"] == 1
    r, c, ok = grid.index(pts["x"][first], pts["y"][first])
    s = method._reduce(grid, r[ok], c[ok], pts["intensity"][first][ok].astype(float), "sum")
    n = method._reduce(grid, r[ok], c[ok], np.ones(ok.sum()), "sum")
    with np.errstate(invalid="ignore"):
        return np.where(n > 0, s / n, np.nan)


def xcorr_shift(a, b, cell, max_shift_m=6.0):
    """Shift (dx, dy) in metres that best aligns b onto a (positive dx: b lies east of a)."""
    ok = np.isfinite(a) & np.isfinite(b)
    if ok.mean() < 0.3:
        return None
    a = np.where(ok, a, np.nanmean(a[ok]))
    b = np.where(ok, b, np.nanmean(b[ok]))
    a, b = (a - a.mean()) / (a.std() + 1e-9), (b - b.mean()) / (b.std() + 1e-9)
    f = np.fft.ifft2(np.fft.fft2(a) * np.conj(np.fft.fft2(b))).real / a.size
    f = np.fft.fftshift(f)
    cy, cx = np.array(f.shape) // 2
    k = int(max_shift_m / cell)
    sub = f[cy - k:cy + k + 1, cx - k:cx + k + 1]
    iy, ix = np.unravel_index(np.argmax(sub), sub.shape)

    def parab(m1, c0, p1):
        d = m1 - 2 * c0 + p1
        return 0.0 if d == 0 else 0.5 * (m1 - p1) / d

    fy = parab(*sub[iy - 1:iy + 2, ix]) if 0 < iy < sub.shape[0] - 1 else 0.0
    fx = parab(*sub[iy, ix - 1:ix + 2]) if 0 < ix < sub.shape[1] - 1 else 0.0
    dy_cells, dx_cells = iy - k + fy, ix - k + fx
    return {"dx_m": float(-dx_cells * cell), "dy_m": float(dy_cells * cell), "peak_r": float(sub.max())}


def _nir(rgbn):
    nir = rgbn[3].astype(float)
    nir[(rgbn == 0).all(0)] = np.nan
    return nir


def coregister_naip(rgbn, intensity, grid, core, apply=True, min_r=0.3, max_shift_m=2.0):
    """Measure the NAIP offset against lidar intensity (both near-infrared) and shift NAIP onto the lidar."""
    rs, cs = grid.window(core)
    before = xcorr_shift(intensity[rs, cs], _nir(rgbn)[rs, cs], grid.cell)
    if not apply or before is None:
        return before, rgbn, None
    if before["peak_r"] < min_r or max(abs(before["dx_m"]), abs(before["dy_m"])) > max_shift_m:
        before["applied"] = False
        before["reason"] = f"peak_r < {min_r} or shift > {max_shift_m} m: unreliable, NAIP left as published"
        return before, rgbn, None
    before["applied"] = True
    shift = (before["dy_m"] / grid.cell, -before["dx_m"] / grid.cell)
    moved = np.stack([ndimage.shift(b.astype(np.float32), shift, order=1, cval=0) for b in rgbn])
    moved = np.clip(np.round(moved), 0, 255).astype(np.uint8)
    after = xcorr_shift(intensity[rs, cs], _nir(moved)[rs, cs], grid.cell)
    return before, moved, after


def _variants(cfg):
    m = cfg["method"]
    return {
        "A_2023_full": {"epoch": "2023", "cell": m["cell_m"], "ndvi": True, "thin": False},
        "D_2023_height_1m": {"epoch": "2023", "cell": m["cell_m_2013"], "ndvi": False, "thin": False},
        "B_2023_thinned_1m": {"epoch": "2023", "cell": m["cell_m_2013"], "ndvi": False, "thin": True},
        "C_2013_1m": {"epoch": "2013", "cell": m["cell_m_2013"], "ndvi": False, "thin": False},
    }


def compute_variant(cfg, grid, pts, epoch, core, building_geoms, land, use_ndvi):
    """One canopy map on a buffered grid: surfaces, NAIP evidence (co-registered, NDVI calibrated on the
    core) when use_ndvi, else the lidar-only height rule. Shared by the pilot (C4) and production (C5)."""
    m, h_list = cfg["method"], cfg["method"]["h_candidates"]
    ep = cfg["epochs"][epoch]
    s = method.surfaces(grid, pts, m, ep["ground"], ep["exclude"], h_list)
    nd, dark, rgbn, info = None, None, None, {}
    if use_ndvi:
        rgbn = data.naip_window(cfg, grid)
        info["naip_vs_lidar_shift"], rgbn, info["naip_residual_shift"] = coregister_naip(
            rgbn, _intensity(grid, pts), grid, core, m.get("naip_coregister", True), m["naip_coreg_min_r"],
            m["naip_coreg_max_shift_m"])
        nd = method.ndvi(rgbn)
        dark = method.dark_mask(rgbn, m["dark_rgb_max"])
    roof = data.rasterize_mask(building_geoms, grid)
    mv = dict(m)
    if nd is not None and m["ndvi_min"] == "auto":
        mv["ndvi_min"], info["ndvi_calibration"] = method.calibrate_ndvi(s, nd, roof, m, grid.window(core))
        info["ndvi_calibration"]["threshold"] = mv["ndvi_min"]
    masks, ev = method.canopy_masks(s, mv, h_list, grid.cell, nd, roof, dark,
                                    evidence="ndvi+structure" if use_ndvi else "height")
    landm = data.rasterize_mask([land], grid)
    water = s["water_return"] & ~masks[h_list[0]]
    return {"s": s, "masks": masks, "ev": ev, "packed": method.pack(masks, h_list), "landm": landm,
            "land_ok": landm & ~water & s["has_data"], "ndvi": nd, "rgbn": rgbn, "info": info}


def run_block(cfg, sess, blk, bldg, land, naip_idx, outdir):
    m = cfg["method"]
    h_list = m["h_candidates"]
    buf = cfg["data"]["tile_buffer_m"]
    core = blk.geometry.bounds
    bounds = (core[0] - buf, core[1] - buf, core[2] + buf, core[3] + buf)
    area = blk.geometry.area
    res = {"block": blk["name"], "stratum": blk["stratum"], "core": core, "variants": {}, "timing_s": {}}
    pts = {}
    for epoch in ("2023", "2013"):
        t0 = time.time()
        pts[epoch] = fetch_points(sess, cfg, epoch, bounds, blk["name"] if cfg["pilot"].get("cache_points") else None)
        res["timing_s"][f"fetch_{epoch}"] = time.time() - t0
        cls, cnt = np.unique(pts[epoch]["classification"], return_counts=True)
        inside = ((pts[epoch]["x"] >= core[0]) & (pts[epoch]["x"] < core[2]) & (pts[epoch]["y"] >= core[1])
                  & (pts[epoch]["y"] < core[3]))
        first = inside & (pts[epoch]["return_number"] == 1)
        res[f"points_{epoch}"] = {"n": int(len(pts[epoch]["x"])), "classes": dict(zip(map(int, cls), map(int, cnt))),
                                  "pulse_density_core": float(first.sum() / area),
                                  "point_density_core": float(inside.sum() / area)}
    seed = cfg["pilot"]["seed"]
    target = res["points_2013"]["pulse_density_core"]
    thinned, before, after = method.thin_pulses(pts["2023"], target,
                                                (bounds[2] - bounds[0]) * (bounds[3] - bounds[1]), seed)
    res["thinning"] = {"target": float(target), "pulse_density_before": float(before), "after": float(after)}
    outs = {}
    for name, v in _variants(cfg).items():
        t0 = time.time()
        grid = method.Grid.from_bounds(bounds, v["cell"])
        p = thinned if v["thin"] else pts[v["epoch"]]
        r = compute_variant(cfg, grid, p, v["epoch"], core, bldg.geometry.values, land, v["ndvi"])
        s, masks, ev, packed, landm, land_ok, nd = (r[k] for k in ("s", "masks", "ev", "packed", "landm", "land_ok",
                                                                    "ndvi"))
        water = s["water_return"] & ~masks[h_list[0]]
        if v["ndvi"]:
            res.update(r["info"])
            outs["rgbn"] = (r["rgbn"], grid)
        c = lambda a: _core(grid, core, a)
        lc = c(land_ok)
        stats = {"land_m2": float(lc.sum() * grid.cell ** 2),
                 "data_coverage_of_land": float(c(land_ok).sum() / max(c(landm & ~water).sum(), 1)),
                 "canopy_pct": {str(h): float(100 * (c(masks[h]) & lc).sum() / max(lc.sum(), 1)) for h in h_list},
                 "evidence_share": {k: float(((c(ev) >> b) & 1).mean()) for b, k in method.EVIDENCE_BITS.items()},
                 "n_points": s["n_points"], "n_above_max_hag": s["n_above_max_hag"]}
        res["variants"][name] = stats
        cg = method.Grid(core[0], core[3], *c(packed).shape[::-1], grid.cell)
        _write(outdir / f"{name}_canopy.tif", c(packed), cg, "uint8")
        _write(outdir / f"{name}_chm_dm.tif", np.clip(c(s["chm"]) * 10, 0, 65000), cg, "uint16")
        _write(outdir / f"{name}_evidence.tif", c(ev), cg, "uint8")
        _write(outdir / f"{name}_land.tif", lc, cg, "uint8")
        outs[name] = {"grid": grid, "s": s, "masks": masks, "land": land_ok, "ndvi": nd}
        res["timing_s"][name] = time.time() - t0

    d, cc = outs["D_2023_height_1m"], outs["C_2013_1m"]
    rs, cs = d["grid"].window(core)
    res["epoch_shift_2013_vs_2023"] = xcorr_shift(d["s"]["chm"][rs, cs], cc["s"]["chm"][rs, cs], d["grid"].cell)
    dsm23 = (d["s"]["dtm"] + d["s"]["chm"])[rs, cs]
    dsm13 = (cc["s"]["dtm"] + cc["s"]["chm"])[rs, cs]
    open_ground = (d["s"]["chm"][rs, cs] < 0.3) & (cc["s"]["chm"][rs, cs] < 0.3) & d["land"][rs, cs]
    dz = (d["s"]["dtm"] - cc["s"]["dtm"])[rs, cs][open_ground]
    res["epoch_dz_open_ground_m"] = {"median": float(np.median(dz)) if dz.size else None,
                                     "iqr": float(np.subtract(*np.percentile(dz, [75, 25]))) if dz.size else None,
                                     "n": int(dz.size)}
    del dsm23, dsm13
    res["naip_dates"] = data.naip_dates(naip_idx, blk.geometry)
    _block_figure(cfg, blk, outs, core, outdir)
    return res, outs


def _block_figure(cfg, blk, outs, core, outdir):
    h = cfg["pilot"]["sample_h"]
    rgbn, g = outs["rgbn"]
    rs, cs = g.window(core)
    fc = np.dstack([rgbn[3], rgbn[0], rgbn[1]])[rs, cs].astype(float)
    fc = np.clip(fc / np.percentile(fc[fc > 0], 99), 0, 1) if (fc > 0).any() else fc
    a, cc = outs["A_2023_full"], outs["C_2013_1m"]
    ra, ca = a["grid"].window(core)
    rc, ccs = cc["grid"].window(core)
    fig, ax = plt.subplots(1, 4, figsize=(20, 5.4))
    ext = (core[0], core[2], core[1], core[3])
    ax[0].imshow(fc, extent=ext)
    ax[0].set_title(f"NAIP false colour ({', '.join(outs.get('naip_dates', [])) or 'NAIP'})")
    im = ax[1].imshow(a["s"]["chm"][ra, ca], extent=ext, cmap="viridis", vmin=0, vmax=25)
    ax[1].set_title("CHM 2023 (m)")
    fig.colorbar(im, ax=ax[1], fraction=0.046)
    ax[2].imshow(a["masks"][h][ra, ca], extent=ext, cmap="Greens", vmin=0, vmax=1)
    ax[2].set_title(f"Canopy 2023 (A, h={h} m)")
    ax[3].imshow(cc["masks"][h][rc, ccs], extent=ext, cmap="Greens", vmin=0, vmax=1)
    ax[3].set_title(f"Canopy 2013 (C, h={h} m)")
    for x in ax:
        x.set_xticks([])
        x.set_yticks([])
    fig.suptitle(f"{blk['name']} ({blk['stratum']})")
    fig.tight_layout()
    fig.savefig(outdir / "overview.png", dpi=110)
    plt.close(fig)


def parcel_compare(cfg, blk, outs):
    """Canopy per 2013 TC_ID parcel fully inside the block: UVM 2013 vs each variant and threshold."""
    p13 = gpd.read_parquet(cfg["_paths"]["baseline"] / "uvm2013_parcels.parquet")
    p13 = p13.set_crs(WORK_EPSG, allow_override=True)
    p13 = p13[p13.within(blk.geometry) & p13["Total_A"].notna() & (p13["Total_A"] > 0)]
    if p13.empty:
        return pd.DataFrame()
    rows = {"TC_ID": p13["TC_ID"].values, "block": blk["name"],
            "uvm_land_m2": (p13["Total_A"] - p13["Water_A"]).values,
            "uvm_canopy_m2": p13["Can_A"].values}
    ids = p13["TC_ID"].values
    for name, o in outs.items():
        if not isinstance(o, dict):
            continue
        g = o["grid"]
        lab = rasterio.features.rasterize(zip(p13.geometry.values, range(1, len(p13) + 1)),
                                          out_shape=(g.ny, g.nx), transform=g.transform, fill=0, dtype="int32")
        land = o["land"] & (lab > 0)
        n_land = np.bincount(lab[land], minlength=len(p13) + 1)[1:] * g.cell ** 2
        rows[f"{name}_land_m2"] = n_land
        for h, mk in o["masks"].items():
            rows[f"{name}_h{h}_m2"] = np.bincount(lab[land & mk], minlength=len(p13) + 1)[1:] * g.cell ** 2
    df = pd.DataFrame(rows)
    df["TC_ID"] = ids
    return df


def interpretation_points(cfg, blk, outs, outdir):
    """Blind development points with image chips: NAIP true and false colour and CHM. No map shown."""
    rng = np.random.default_rng(cfg["pilot"]["seed"] + int(blk.name))
    a = outs["A_2023_full"]
    g, core = a["grid"], blk.geometry.bounds
    rs, cs = g.window(core)
    mk = a["masks"][cfg["pilot"]["sample_h"]][rs, cs]
    land = a["land"][rs, cs]
    n = cfg["pilot"]["points_per_block"] // 2
    pts = []
    for stratum, sel in [("map_canopy", mk & land), ("map_noncanopy", ~mk & land)]:
        r, c = np.nonzero(sel)
        if not len(r):
            continue
        pick = rng.choice(len(r), size=min(n, len(r)), replace=False)
        for i in pick:
            x = core[0] + (c[i] + 0.5) * g.cell
            y = core[3] - (r[i] + 0.5) * g.cell
            pts.append({"block": blk["name"], "stratum_block": blk["stratum"], "sample_stratum": stratum,
                        "x": x, "y": y})
    df = pd.DataFrame(pts).sample(frac=1, random_state=0).reset_index(drop=True)
    df["point_id"] = [f"{blk['name']}_{i:03d}" for i in range(len(df))]
    rgbn, _ = outs["rgbn"]
    chm = a["s"]["chm"]
    chipdir = outdir / "chips"
    chipdir.mkdir(exist_ok=True)
    half = int(20 / g.cell)
    for _, p in df.iterrows():
        r, c, _ = g.index(np.array([p.x]), np.array([p.y]))
        r, c = int(r[0]), int(c[0])
        win = (slice(max(r - half, 0), r + half), slice(max(c - half, 0), c + half))
        tc = np.dstack([rgbn[0][win], rgbn[1][win], rgbn[2][win]]).astype(float) / 255
        fcol = np.dstack([rgbn[3][win], rgbn[0][win], rgbn[1][win]]).astype(float) / 255
        fig, ax = plt.subplots(1, 3, figsize=(9, 3.2))
        for x, img, t in [(ax[0], tc, "NAIP"), (ax[1], fcol, "NAIP CIR"), (ax[2], chm[win], "CHM 2023 (m)")]:
            if img.ndim == 3:
                x.imshow(np.clip(img * 1.6, 0, 1))
            else:
                im = x.imshow(img, cmap="viridis", vmin=0, vmax=20)
                fig.colorbar(im, ax=x, fraction=0.046)
            x.plot(c - win[1].start, r - win[0].start, "+", color="red", ms=14, mew=1.5)
            x.set_title(t)
            x.set_xticks([])
            x.set_yticks([])
        fig.suptitle(f"{p.point_id}  CHM at point: {chm[r, c]:.1f} m")
        fig.tight_layout()
        fig.savefig(chipdir / f"{p.point_id}.png", dpi=80)
        plt.close(fig)
    return df


def run(cfg):
    sess = _session()
    blk = blocks(cfg)
    bldg = data.buildings(cfg)
    land = gpd.read_file(cfg["_paths"]["boundaries"] / "oahu_land.gpkg").geometry.iloc[0]
    naip_idx = data.naip_index(cfg)
    results, parcels, points = [], [], []
    for i, b in blk.iterrows():
        outdir = cfg["_paths"]["pilot"] / b["name"]
        outdir.mkdir(exist_ok=True)
        done = outdir / "result.json"
        if done.exists() and (outdir / "parcels.parquet").exists() and (outdir / "points.csv").exists():
            results.append(json.loads(done.read_text()))
            parcels.append(pd.read_parquet(outdir / "parcels.parquet"))
            points.append(pd.read_csv(outdir / "points.csv"))
            continue
        if b["frac_in_S13"] < cfg["pilot"]["min_fraction_in_S13"]:
            log.warning("%s: only %.0f%% inside S13; run anyway and flag", b["name"], 100 * b["frac_in_S13"])
        t0 = time.time()
        sub = bldg[bldg.intersects(b.geometry.buffer(50))]
        res, outs = run_block(cfg, sess, b, sub, land.intersection(b.geometry.buffer(100)), naip_idx, outdir)
        pc = parcel_compare(cfg, b, outs)
        pc.to_parquet(outdir / "parcels.parquet")
        pt = interpretation_points(cfg, b, outs, outdir)
        pt.to_csv(outdir / "points.csv", index=False)
        res["frac_in_S13"] = float(b["frac_in_S13"])
        res["timing_s"]["total"] = time.time() - t0
        done.write_text(json.dumps(res, indent=2, default=str))
        results.append(res)
        parcels.append(pc)
        points.append(pt)
        log.info("%s done in %.0f s", b["name"], res["timing_s"]["total"])
        del outs
    pd.concat(parcels, ignore_index=True).to_parquet(cfg["_paths"]["pilot"] / "parcels.parquet")
    pts = pd.concat(points, ignore_index=True)
    pts[["point_id", "block", "x", "y"]].assign(label="", tree_height_class="", confidence="", interpreter="",
                                                note="").to_csv(cfg["_paths"]["pilot"] / "labels_template.csv",
                                                                index=False)
    pts.to_csv(cfg["_paths"]["pilot"] / "points_with_strata.csv", index=False)
    (cfg["_paths"]["pilot"] / "results.json").write_text(json.dumps(results, indent=2, default=str))
    return {"blocks": len(results), "parcels": int(sum(len(p) for p in parcels)), "points": len(pts)}


VARIANT_NOTES = {
    "A_2023_full": "2023, 0.5 m, calibrated NAIP NDVI + lidar structure (the production method)",
    "D_2023_height_1m": "2023, 1 m, lidar height + cover only",
    "B_2023_thinned_1m": "2023 thinned to the 2013 pulse density, 1 m, height + cover only",
    "C_2013_1m": "2013 lidar, 1 m, height + cover only",
}


def _agg(df, col_can, col_land):
    land = df[col_land].sum()
    return 100 * df[col_can].sum() / land if land else np.nan


def analyse(cfg):
    """Bridge statistics and checkpoint tables from the finished pilot blocks."""
    pdir = cfg["_paths"]["pilot"]
    results = json.loads((pdir / "results.json").read_text())
    parcels = pd.read_parquet(pdir / "parcels.parquet")
    h_list = cfg["method"]["h_candidates"]
    out = {"blocks": [], "bridge": {}, "effects": {}}
    for r in results:
        row = {"block": r["block"], "stratum": r["stratum"], "frac_in_S13": r.get("frac_in_S13"),
               "ndvi_th": (r.get("ndvi_calibration") or {}).get("threshold"),
               "pulse_2023": r["points_2023"]["pulse_density_core"], "pulse_2013": r["points_2013"]["pulse_density_core"],
               "naip_dx": (r["naip_vs_lidar_shift"] or {}).get("dx_m"), "naip_dy": (r["naip_vs_lidar_shift"] or {}).get("dy_m"),
               "naip_r": (r["naip_vs_lidar_shift"] or {}).get("peak_r"),
               "e13_dx": (r["epoch_shift_2013_vs_2023"] or {}).get("dx_m"),
               "e13_dy": (r["epoch_shift_2013_vs_2023"] or {}).get("dy_m"),
               "e13_dz_ground": r["epoch_dz_open_ground_m"]["median"], "naip_dates": ", ".join(r["naip_dates"]),
               "seconds": r["timing_s"]["total"],
               "naip_shift_applied": (r["naip_vs_lidar_shift"] or {}).get("applied"),
               "cov_2013": r["variants"]["C_2013_1m"].get("data_coverage_of_land")}
        for v, st in r["variants"].items():
            for h in h_list:
                row[f"{v}_h{h}"] = st["canopy_pct"][str(h)]
        out["blocks"].append(row)
    blocks = pd.DataFrame(out["blocks"])
    if (pdir / "viewer_blocks.csv").exists():
        blocks = blocks.merge(pd.read_csv(pdir / "viewer_blocks.csv"), on="block", how="left")
    blocks.to_csv(pdir / "blocks_summary.csv", index=False)

    p = parcels[parcels["uvm_land_m2"] > 0].copy()
    vfile = pdir / "viewer_parcels.parquet"
    if vfile.exists():
        p = p.merge(pd.read_parquet(vfile), on="TC_ID", how="left")
    cov = p["C_2013_1m_land_m2"] / p["D_2023_height_1m_land_m2"].where(p["D_2023_height_1m_land_m2"] > 0)
    out["bridge"]["parcels_dropped_2013_coverage"] = int((cov < 0.95).sum() + cov.isna().sum())
    p = p[cov >= 0.95]
    p["uvm_pct"] = 100 * p["uvm_canopy_m2"] / p["uvm_land_m2"]
    uvm_total = _agg(p, "uvm_canopy_m2", "uvm_land_m2")
    out["bridge"]["parcels"] = int(len(p))
    out["bridge"]["parcel_land_ac"] = float(p["uvm_land_m2"].sum() / 4046.8564224)
    out["bridge"]["uvm2013_pct"] = float(uvm_total)
    rows = []
    for v in VARIANT_NOTES:
        for h in h_list:
            can, land = f"{v}_h{h}_m2", f"{v}_land_m2"
            ok = p[land] > 0
            pct = 100 * p.loc[ok, can] / p.loc[ok, land]
            rows.append({"variant": v, "h": h, "pct_area_weighted": _agg(p[ok], can, land),
                         "bias_vs_uvm_pp": _agg(p[ok], can, land) - _agg(p[ok], "uvm_canopy_m2", "uvm_land_m2"),
                         "parcel_mae_pp": float(np.mean(np.abs(pct - p.loc[ok, "uvm_pct"]))),
                         "parcel_r": float(np.corrcoef(pct, p.loc[ok, "uvm_pct"])[0, 1]) if ok.sum() > 2 else np.nan,
                         "n": int(ok.sum())})
    if "V_viewer_m2" in p:
        ok = p["V_viewer_land_m2"] > 0
        pct = 100 * p.loc[ok, "V_viewer_m2"] / p.loc[ok, "V_viewer_land_m2"]
        rows.append({"variant": "V_viewer_2020", "h": np.nan, "pct_area_weighted": _agg(p[ok], "V_viewer_m2", "V_viewer_land_m2"),
                     "bias_vs_uvm_pp": _agg(p[ok], "V_viewer_m2", "V_viewer_land_m2") - _agg(p[ok], "uvm_canopy_m2", "uvm_land_m2"),
                     "parcel_mae_pp": float(np.mean(np.abs(pct - p.loc[ok, "uvm_pct"]))),
                     "parcel_r": float(np.corrcoef(pct, p.loc[ok, "uvm_pct"])[0, 1]), "n": int(ok.sum())})
    bridge = pd.DataFrame(rows)
    bridge.to_csv(pdir / "bridge_by_threshold.csv", index=False)
    c = bridge[bridge["variant"] == "C_2013_1m"]
    bridge_lidar = bridge[bridge["variant"] != "V_viewer_2020"]
    best = c.loc[c["bias_vs_uvm_pp"].abs().idxmin()]
    out["bridge"]["h_cmp"] = float(best["h"])
    out["bridge"]["h_cmp_bias_pp"] = float(best["bias_vs_uvm_pp"])
    piv = bridge_lidar.pivot(index="h", columns="variant", values="pct_area_weighted")
    out["effects"] = {
        "evidence_route_A_minus_D_pp": (piv["A_2023_full"] - piv["D_2023_height_1m"]).to_dict(),
        "density_D_minus_B_pp": (piv["D_2023_height_1m"] - piv["B_2023_thinned_1m"]).to_dict(),
        "change_B_minus_C_pp": (piv["B_2023_thinned_1m"] - piv["C_2013_1m"]).to_dict(),
        "method_C_minus_UVM_pp": (piv["C_2013_1m"] - uvm_total).to_dict(),
    }
    (pdir / "bridge.json").write_text(json.dumps(out["bridge"] | {"effects": out["effects"]}, indent=2, default=str))
    _bridge_figures(cfg, p, bridge, uvm_total, out["bridge"]["h_cmp"])
    return out, blocks, bridge


def _bridge_figures(cfg, p, bridge, uvm_total, h_cmp):
    figdir = cfg["_paths"]["report"].parent / "canopy_checkpoint" / "figures"
    figdir.mkdir(parents=True, exist_ok=True)
    fig, ax = plt.subplots(figsize=(7, 4.5))
    for v, note in VARIANT_NOTES.items():
        b = bridge[bridge["variant"] == v]
        ax.plot(b["h"], b["pct_area_weighted"], "o-", label=note)
    ax.axhline(uvm_total, color="black", ls="--", label="UVM 2013 on the same parcels")
    ax.set_xlabel("height threshold h (m)")
    ax.set_ylabel("canopy, % of parcel land")
    ax.set_title("Pilot parcels: canopy by threshold and variant")
    ax.legend(fontsize=7)
    fig.tight_layout()
    fig.savefig(figdir / "bridge_by_threshold.png", dpi=130)
    plt.close(fig)
    fig, axs = plt.subplots(1, 2, figsize=(10, 4.6))
    for ax, v in zip(axs, ["C_2013_1m", "A_2023_full"]):
        ok = p[f"{v}_land_m2"] > 0
        ours = 100 * p.loc[ok, f"{v}_h{h_cmp}_m2"] / p.loc[ok, f"{v}_land_m2"]
        ax.scatter(p.loc[ok, "uvm_pct"], ours, s=4, alpha=0.3)
        ax.plot([0, 100], [0, 100], color="black", lw=0.8)
        ax.set_xlabel("UVM 2013 canopy, % of parcel")
        ax.set_ylabel(f"{v}, h={h_cmp} m, %")
        ax.set_title(VARIANT_NOTES[v], fontsize=9)
    fig.tight_layout()
    fig.savefig(figdir / "bridge_parcels_scatter.png", dpi=130)
    plt.close(fig)


def _md(df, floatfmt="{:.1f}"):
    cols = list(df.columns)
    lines = ["| " + " | ".join(cols) + " |", "|" + "---|" * len(cols)]
    for _, r in df.iterrows():
        cells = [floatfmt.format(v) if isinstance(v, (float, np.floating)) and np.isfinite(v) else
                 ("" if isinstance(v, (float, np.floating)) else str(v)) for v in r.values]
        lines.append("| " + " | ".join(cells) + " |")
    return "\n".join(lines)


def checkpoint_tables(cfg):
    """Write reports/canopy_checkpoint/TABLES.md and copy block figures; returns the analysis."""
    import shutil
    out, blocks, bridge = analyse(cfg)
    rdir = cfg["_paths"]["report"].parent / "canopy_checkpoint"
    (rdir / "figures" / "blocks").mkdir(parents=True, exist_ok=True)
    for b in blocks["block"]:
        src = cfg["_paths"]["pilot"] / b / "overview.png"
        if src.exists():
            shutil.copy(src, rdir / "figures" / "blocks" / f"{b}.png")
    h_list = cfg["method"]["h_candidates"]
    t1 = blocks[["block", "stratum", "frac_in_S13", "pulse_2023", "pulse_2013", "cov_2013", "naip_dates", "ndvi_th",
                 "naip_dx", "naip_dy", "naip_shift_applied",
                 "e13_dx", "e13_dy", "e13_dz_ground", "seconds"]]
    cols = ["block", "stratum"] + [f"{v}_h{h}" for v in VARIANT_NOTES for h in (2.0, 3.0, 5.0)] + \
        (["viewer_pct"] if "viewer_pct" in blocks else [])
    t2 = blocks[cols].rename(columns=lambda c: c.replace("_2023_full", "").replace("_2023_height_1m", "")
                             .replace("_2023_thinned_1m", "").replace("_2013_1m", ""))
    text = ["# Checkpoint C-G tables (generated by `python -m oahu_lidar.canopy.cli checkpoint`)", "",
            "## Blocks: data and registration", "",
            "Pulse density is first returns per m² in the block core. NAIP dx/dy is the measured NAIP offset "
            "before correction (m, + = NAIP east/north of lidar). e13 is 2013 relative to 2023 (m); dz is the "
            "median 2023 minus 2013 ground height on open ground.", "", _md(t1, "{:.2f}"), "",
            "## Canopy, % of land in each block core", "",
            "Variants: " + "; ".join(f"**{k.split('_')[0]}** {v}" for k, v in VARIANT_NOTES.items()) +
            "; **viewer_pct** Hawaiʻi Tree Canopy Viewer (EarthDefine, imagery to 2020, decoded from cached tiles).", "",
            _md(t2), "",
            "## Bridge to UVM 2013 on parcels fully inside pilot blocks", "",
            f"{out['bridge']['parcels']:,} parcels, {out['bridge']['parcel_land_ac']:,.0f} ac of parcel land. "
            f"UVM 2013 canopy on these parcels: **{out['bridge']['uvm2013_pct']:.1f}%**.", "",
            _md(bridge.assign(h=bridge["h"].map(lambda v: f"{v:.1f}")), "{:.2f}"), "",
            "## Effects (percentage points of land, area-weighted over the bridge parcels)", ""]
    eff = pd.DataFrame(out["effects"]).reset_index().rename(columns={"index": "h"})
    text += [_md(eff, "{:.2f}"), "",
             f"Comparability threshold (2013 lidar closest to UVM): h_cmp = {out['bridge']['h_cmp']} m, "
             f"bias {out['bridge']['h_cmp_bias_pp']:+.2f} pp.", ""]
    (rdir / "TABLES.md").write_text("\n".join(text))
    gather_chips(cfg)
    (rdir / "bridge.json").write_text(json.dumps(out["bridge"] | {"effects": out["effects"]}, indent=2, default=str))
    blocks.to_csv(rdir / "blocks_summary.csv", index=False)
    bridge.to_csv(rdir / "bridge_by_threshold.csv", index=False)
    return out


def gather_chips(cfg):
    """Copy every block's chips into one folder for tools/label_points.html."""
    import shutil
    dst = cfg["_paths"]["pilot"] / "chips_all"
    dst.mkdir(exist_ok=True)
    n = 0
    for f in cfg["_paths"]["pilot"].glob("*/chips/*.png"):
        shutil.copy(f, dst / f.name)
        n += 1
    return dst, n


def map_values_at_points(cfg):
    """Sample each pilot block's production canopy (all thresholds) at the interpretation points."""
    pts = pd.read_csv(cfg["_paths"]["pilot"] / "points_with_strata.csv")
    h_list = cfg["method"]["h_candidates"]
    rows = []
    for blk, grp in pts.groupby("block"):
        with rasterio.open(cfg["_paths"]["pilot"] / blk / "A_2023_full_canopy.tif") as src:
            vals = np.array([v[0] for v in src.sample(zip(grp["x"], grp["y"]))])
        for (pid, v) in zip(grp["point_id"], vals):
            rows.append({"point_id": pid, **{f"map_h{h}": int((v >> i) & 1) for i, h in enumerate(h_list)}})
    return pd.DataFrame(rows)


TREE_LABELS = {"tree", "palm"}
AI_PREFIX = "claude"  # interpreter names starting with this are AI interpreters


def _sample(cfg, pts, name, decode):
    rows = []
    for blk, g in pts.groupby("block"):
        with rasterio.open(cfg["_paths"]["pilot"] / blk / f"A_2023_full_{name}.tif") as src:
            rows += [(pid, decode(v[0])) for pid, v in zip(g["point_id"], src.sample(zip(g["x"], g["y"])))]
    return pd.DataFrame(rows, columns=["point_id", name])


def _stratum_sizes(cfg):
    """Land cells per block core in each sampling stratum (production map at sample_h)."""
    from rasterio.windows import from_bounds
    h_list, h = cfg["method"]["h_candidates"], cfg["pilot"]["sample_h"]
    out = {}
    for _, b in gpd.read_file(cfg["_paths"]["pilot"] / "blocks.gpkg").iterrows():
        d = cfg["_paths"]["pilot"] / b["name"]
        with rasterio.open(d / "A_2023_full_canopy.tif") as s:
            can = method.unpack(s.read(1, window=from_bounds(*b.geometry.bounds, s.transform)), h_list, h)
        with rasterio.open(d / "A_2023_full_land.tif") as s:
            land = s.read(1, window=from_bounds(*b.geometry.bounds, s.transform)).astype(bool)
        out[(b["name"], "map_canopy")] = int((can & land).sum())
        out[(b["name"], "map_noncanopy")] = int((~can & land).sum())
    return out


def _stratified(df, y, x=None):
    """Stratified estimate of mean(y) (or ratio sum(y)/sum(x)) over strata with weights W, and its SE."""
    g = df.assign(_y=y.astype(float), _x=(x if x is not None else pd.Series(1.0, index=df.index)).astype(float))
    W = g.groupby("stratum")["W"].first()
    my, mx = g.groupby("stratum")["_y"].mean(), g.groupby("stratum")["_x"].mean()
    n = g.groupby("stratum").size()
    Y, X = (W * my).sum(), (W * mx).sum()
    r = Y / X if X else np.nan
    g["_r"] = g["_y"] - r * g["_x"]
    var = (W ** 2 * g.groupby("stratum")["_r"].var(ddof=1).fillna(0) / n).sum() / X ** 2
    return float(r), float(np.sqrt(var))


def _agreement(labels):
    """Pairwise agreement between interpreters: exact label, and tree/palm vs not with Cohen's kappa."""
    wide = labels.pivot_table(index="point_id", columns="interpreter", values="label", aggfunc="first")
    names, out = list(wide.columns), {}
    for i, a in enumerate(names):
        for b in names[i + 1:]:
            w = wide[[a, b]].dropna()
            if w.empty:
                continue
            ca, cb = w[a].isin(TREE_LABELS), w[b].isin(TREE_LABELS)
            po = float((ca == cb).mean())
            pe = float(ca.mean() * cb.mean() + (1 - ca.mean()) * (1 - cb.mean()))
            out[f"{a}|{b}"] = {"n": int(len(w)), "label_share": float((w[a] == w[b]).mean()),
                               "canopy_share": po, "canopy_kappa": (po - pe) / (1 - pe) if pe < 1 else np.nan}
    return out


def _reference(labels, use):
    """One label per point. use='combined': a person's label first, then AI interpreters in name order;
    use='consensus': only points where every interpreter who labelled it agrees on tree/palm vs not;
    any other value: that interpreter's labels only."""
    if use == "consensus":
        canopy = labels.assign(c=labels["label"].isin(TREE_LABELS)).groupby("point_id")["c"].nunique()
        unsure = labels.groupby("point_id")["label"].apply(lambda x: (x == "unsure").any())
        keep = canopy[(canopy == 1) & ~unsure].index
        labels = labels[labels["point_id"].isin(keep)]
    elif use != "combined":
        labels = labels[labels["interpreter"] == use]
    labels = labels.assign(_ai=labels["interpreter"].str.startswith(AI_PREFIX)) \
        .sort_values(["_ai", "interpreter"], kind="stable")
    return labels.drop_duplicates("point_id", keep="first")


def pilot_accuracy(cfg, label_dir, use="combined"):
    """Production map (variant A) against interpreter labels on the pilot points (development set).

    Reference canopy at threshold h: the point is labelled tree or palm and the 2023 CHM at the point is
    >= h (the interpreter decides what the object is; the lidar gives its height, as the chips show).
    Points were drawn half from map canopy and half from map non-canopy at sample_h in every block, so
    the area estimates weight each block-stratum by its land area (stratified estimator, Olofsson et al.
    2014); unweighted counts are also given.
    """
    from pathlib import Path
    labels = pd.concat([pd.read_csv(f) for f in sorted(Path(label_dir).glob("labels_*.csv"))], ignore_index=True)
    pts = pd.read_csv(cfg["_paths"]["pilot"] / "points_with_strata.csv")
    out = {"interpreters": sorted(labels["interpreter"].unique().tolist()), "n_labels": int(len(labels)),
           "reference": use}
    if labels["interpreter"].nunique() > 1:
        out["interpreter_agreement"] = _agreement(labels)
    final = _reference(labels, use)
    n_points = final["point_id"].nunique()
    final = final[final["label"] != "unsure"]
    out["n_points"] = int(n_points)
    out["n_unsure_dropped"] = int(n_points - final["point_id"].nunique())
    out["label_source"] = final["interpreter"].value_counts().to_dict()
    chm = _sample(cfg, pts, "chm_dm", lambda v: v / 10)
    df = final.merge(pts, on="point_id").merge(map_values_at_points(cfg), on="point_id").merge(chm, on="point_id")
    sizes = _stratum_sizes(cfg)
    df["stratum"] = df["block"] + "/" + df["sample_stratum"]
    total = sum(sizes.values())
    df["W"] = [sizes[(b, s)] / total for b, s in zip(df["block"], df["sample_stratum"])]
    tree = df["label"].isin(TREE_LABELS)
    res = {}
    for h in cfg["method"]["h_candidates"]:
        ref, mp = tree & (df["chm_dm"] >= h), df[f"map_h{h}"] == 1
        tp, fp, fn, tn = int((mp & ref).sum()), int((mp & ~ref).sum()), int((~mp & ref).sum()), int((~mp & ~ref).sum())
        est = {k: _stratified(df, *v) for k, v in {
            "overall": ((mp == ref),), "map_canopy_pct": (mp,), "ref_canopy_pct": (ref,),
            "users_canopy": (mp & ref, mp), "producers_canopy": (mp & ref, ref)}.items()}
        res[str(h)] = {"n": int(len(df)), "tp": tp, "fp": fp, "fn": fn, "tn": tn,
                       "unweighted": {"agreement": (tp + tn) / len(df), "users_canopy": tp / max(tp + fp, 1),
                                      "producers_canopy": tp / max(tp + fn, 1)},
                       "weighted": {k: {"est": v[0], "se": v[1]} for k, v in est.items()}}
    out["by_threshold"] = res
    h = cfg["pilot"]["sample_h"]
    df["ref"], df["map"] = tree & (df["chm_dm"] >= h), df[f"map_h{h}"] == 1
    out["errors_at_sample_h"] = df[df["ref"] != df["map"]].groupby(["label", "map"]).size().rename("n") \
        .reset_index().to_dict("records")
    out["agreement_by_stratum"] = df.groupby("stratum_block").apply(
        lambda g: float((g["ref"] == g["map"]).mean())).to_dict()
    out["agreement_by_confidence"] = df.groupby("confidence").apply(
        lambda g: {"n": int(len(g)), "agreement": float((g["ref"] == g["map"]).mean())}).to_dict()
    return out, df


def accuracy_report(cfg, label_dir=None):
    """Write accuracy_pilot.json, points_labelled.csv and ACCURACY_TABLES.md in reports/canopy_checkpoint."""
    rdir = cfg["_paths"]["report"].parent / "canopy_checkpoint"
    out, df = pilot_accuracy(cfg, label_dir or rdir / "labels")
    ev = _sample(cfg, df, "evidence", int)
    df = df.merge(ev, on="point_id")
    for b, name in method.EVIDENCE_BITS.items():
        df[name] = (df["evidence"].to_numpy().astype(int) >> b) & 1
    keep = ["point_id", "block", "stratum_block", "sample_stratum", "label", "tree_height_class", "confidence",
            "note", "chm_dm", "ref", "map"] + [c for c in df if c.startswith("map_h")] + list(method.EVIDENCE_BITS.values())
    df[keep].rename(columns={"chm_dm": "chm_m", "ref": f"ref_h{cfg['pilot']['sample_h']}",
                             "map": f"map_h{cfg['pilot']['sample_h']}_bool"}).to_csv(rdir / "points_labelled.csv",
                                                                                    index=False)
    (rdir / "accuracy_pilot.json").write_text(json.dumps(out, indent=2, default=str))
    pct = lambda d: f"{100 * d['est']:.1f} ± {100 * 1.96 * d['se']:.1f}"
    rows = ["| h (m) | map canopy % | reference canopy % | overall % | user's canopy % | producer's canopy % "
            "| unweighted user's / producer's % | FP / FN |", "|---|---|---|---|---|---|---|---|"]
    for h, r in out["by_threshold"].items():
        w, u = r["weighted"], r["unweighted"]
        rows.append(f"| {h} | {pct(w['map_canopy_pct'])} | {pct(w['ref_canopy_pct'])} | {pct(w['overall'])} | "
                    f"{pct(w['users_canopy'])} | {pct(w['producers_canopy'])} | "
                    f"{100 * u['users_canopy']:.1f} / {100 * u['producers_canopy']:.1f} | {r['fp']} / {r['fn']} |")
    h = cfg["pilot"]["sample_h"]
    err = df[df["ref"] != df["map"]]
    fn = err[err["ref"]]
    lines = [f"# Pilot accuracy (generated by `python -m oahu_lidar.canopy.cli labels`)", "",
             f"Interpreters: {', '.join(out['interpreters'])}; {out['n_labels']} labels, "
             f"{out['n_unsure_dropped']} 'unsure' dropped. Estimates ± 95% CI, stratified by block and map class "
             f"at {h} m, weighted by land area of the 16 block cores.", "", *rows, "",
             f"## Disagreements at {h} m", "",
             f"- Map canopy, reference not canopy (commission): {int((~err['ref']).sum())}; labels: "
             + ", ".join(f"{k} {v}" for k, v in err[~err["ref"]]["label"].value_counts().items()),
             f"- Reference tree, map not canopy (omission): {len(fn)}; of these, NDVI failed in "
             f"{int((fn['ndvi_pass'] == 0).sum())} (structure present in "
             f"{int(((fn['ndvi_pass'] == 0) & (fn['structure_pass'] == 1)).sum())}), and NDVI and structure both "
             f"passed in {int(((fn['ndvi_pass'] == 1) & (fn['structure_pass'] == 1)).sum())} (removed by cover, "
             f"opening or shape filters)", "",
             "Point-level table with evidence flags: `points_labelled.csv`."]
    if len(out["interpreters"]) > 1:
        lines += ["", "## Interpreters", "",
                  "| pair | points | same label % | same tree-or-not % | kappa (tree or not) |", "|---|---|---|---|---|"]
        for pair, a in out["interpreter_agreement"].items():
            lines.append(f"| {pair.replace('|', ' / ')} | {a['n']} | {100 * a['label_share']:.1f} | "
                         f"{100 * a['canopy_share']:.1f} | {a['canopy_kappa']:.2f} |")
        lines += ["", f"Accuracy at {h} m by reference (combined = a person first, then AI interpreters in name "
                  "order; consensus = only points where all interpreters agree on tree-or-not):", "",
                  "| reference | points | map canopy % | reference canopy % | user's % | producer's % |",
                  "|---|---|---|---|---|---|"]
        ldir = Path(label_dir or rdir / "labels")
        labels = pd.concat([pd.read_csv(f) for f in sorted(ldir.glob("labels_*.csv"))], ignore_index=True)
        n_pts = len(pd.read_csv(cfg["_paths"]["pilot"] / "points_with_strata.csv"))
        cover = labels.groupby("interpreter")["point_id"].nunique()
        full = [i for i in out["interpreters"] if cover[i] >= 0.9 * n_pts]
        for use in ["combined", "consensus", *full]:
            o, _ = pilot_accuracy(cfg, ldir, use=use)
            w = o["by_threshold"][str(h)]["weighted"]
            lines.append(f"| {use} | {o['by_threshold'][str(h)]['n']} | {pct(w['map_canopy_pct'])} | "
                         f"{pct(w['ref_canopy_pct'])} | {pct(w['users_canopy'])} | {pct(w['producers_canopy'])} |")
            out.setdefault("by_reference", {})[use] = o["by_threshold"]
        partial = [i for i in out["interpreters"] if i not in full]
        if partial:
            lines += ["", f"No area estimate for interpreters who labelled only a subset ({', '.join(partial)}): "
                      "the audit points are not a random sample within strata. Their labels enter 'combined'."]
        audit = ldir / "audit_points.csv"
        people = [i for i in out["interpreters"] if not i.startswith(AI_PREFIX)]
        if audit.exists() and people:
            g = pd.read_csv(audit)
            wide = labels.pivot_table(index="point_id", columns="interpreter", values="label", aggfunc="first")
            wide = wide.join(g.set_index("point_id"), how="inner")
            lines += ["", "## Human audit: agreement on tree-or-not by audit group", "",
                      "| person / AI | group | points | same tree-or-not % |", "|---|---|---|---|"]
            for person in people:
                for ai in [i for i in out["interpreters"] if i.startswith(AI_PREFIX)]:
                    for grp, x in wide.dropna(subset=[person, ai]).groupby("group"):
                        x = x[(x[person] != "unsure") & (x[ai] != "unsure")]
                        same = (x[person].isin(TREE_LABELS) == x[ai].isin(TREE_LABELS)).mean()
                        lines.append(f"| {person} / {ai} | {grp} | {len(x)} | {100 * same:.1f} |")
        (rdir / "accuracy_pilot.json").write_text(json.dumps(out, indent=2, default=str))
    (rdir / "ACCURACY_TABLES.md").write_text("\n".join(lines) + "\n")
    return out


def viewer_compare(cfg):
    """Hawaiʻi Tree Canopy Viewer (imagery to 2020) on each block core and on the bridge parcels."""
    from . import viewer
    sess = _session()
    blk = gpd.read_file(cfg["_paths"]["pilot"] / "blocks.gpkg")
    p13 = gpd.read_parquet(cfg["_paths"]["baseline"] / "uvm2013_parcels.parquet").set_crs(WORK_EPSG, allow_override=True)
    rows, prow = [], []
    for _, b in blk.iterrows():
        core = b.geometry.bounds
        can, cov, tf = viewer.canopy_on_grid(core, 1.0, sess)
        with rasterio.open(cfg["_paths"]["pilot"] / b["name"] / "D_2023_height_1m_land.tif") as src:
            land = src.read(1).astype(bool)
        ok = land & cov
        rows.append({"block": b["name"], "viewer_pct": float(100 * can[ok].mean()) if ok.any() else np.nan,
                     "viewer_coverage": float(cov[land].mean()) if land.any() else np.nan})
        pp = p13[p13.within(b.geometry)]
        if pp.empty:
            continue
        lab = rasterio.features.rasterize(zip(pp.geometry.values, range(1, len(pp) + 1)), out_shape=can.shape,
                                          transform=tf, fill=0, dtype="int32")
        n = len(pp) + 1
        prow.append(pd.DataFrame({"TC_ID": pp["TC_ID"].values,
                                  "V_viewer_land_m2": np.bincount(lab[ok], minlength=n)[1:].astype(float),
                                  "V_viewer_m2": np.bincount(lab[ok & can], minlength=n)[1:].astype(float)}))
    vb = pd.DataFrame(rows)
    vb.to_csv(cfg["_paths"]["pilot"] / "viewer_blocks.csv", index=False)
    vp = pd.concat(prow, ignore_index=True)
    vp.to_parquet(cfg["_paths"]["pilot"] / "viewer_parcels.parquet")
    return vb, vp


def make_audit_set(cfg, n_agree=56, seed=20261205):
    """Chips for a person to check the AI labels: every map-label disagreement at sample_h, every point
    where the interpreters disagree on tree or not, and a random draw of the rest, copied (blind, sorted
    by id) to canopy/pilot/chips_audit/."""
    import shutil
    rdir = cfg["_paths"]["report"].parent / "canopy_checkpoint"
    pts = pd.read_csv(rdir / "points_labelled.csv")
    h = cfg["pilot"]["sample_h"]
    dis = pts[pts[f"ref_h{h}"] != pts[f"map_h{h}_bool"]]
    labels = pd.concat([pd.read_csv(f) for f in sorted((rdir / "labels").glob("labels_*.csv"))])
    split = labels.assign(c=labels["label"].isin(TREE_LABELS)).groupby("point_id")["c"].nunique()
    split = pts[pts["point_id"].isin(split[split > 1].index) & ~pts.index.isin(dis.index)]
    agree = pts.drop(dis.index.union(split.index)).sample(n=n_agree, random_state=seed)
    audit = pd.concat([dis.assign(group="map_disagreement"), split.assign(group="interpreter_disagreement"),
                       agree.assign(group="agreement")])
    audit[["point_id", "group"]].sort_values("point_id").to_csv(rdir / "labels" / "audit_points.csv", index=False)
    out = cfg["_paths"]["pilot"] / "chips_audit"
    shutil.rmtree(out, ignore_errors=True)
    out.mkdir()
    for pid in audit["point_id"]:
        shutil.copy(cfg["_paths"]["pilot"] / "chips_all" / f"{pid}.png", out / f"{pid}.png")
    return {"n": len(audit), **audit["group"].value_counts().to_dict(), "folder": str(out)}
