"""C4: pilot blocks, 2013 method bridge and the material for Checkpoint C-G."""
import json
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


def fetch_points(sess, cfg, epoch, bounds):
    base, info = _ept_info(sess, cfg, epoch)
    cols, _ = ept_points(sess, base, info, bounds, WORK_EPSG, timeout=120, node_workers=16)
    return {k: cols[k] for k in DIMS if k in cols}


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


def _variants(cfg):
    m = cfg["method"]
    return {
        "A_2023_full": {"epoch": "2023", "cell": m["cell_m"], "ndvi": True, "thin": False},
        "D_2023_struct_1m": {"epoch": "2023", "cell": m["cell_m_2013"], "ndvi": False, "thin": False},
        "B_2023_thinned_1m": {"epoch": "2023", "cell": m["cell_m_2013"], "ndvi": False, "thin": True},
        "C_2013_1m": {"epoch": "2013", "cell": m["cell_m_2013"], "ndvi": False, "thin": False},
    }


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
        pts[epoch] = fetch_points(sess, cfg, epoch, bounds)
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
        ep = cfg["epochs"][v["epoch"]]
        s = method.surfaces(grid, p, m, ep["ground"], ep["exclude"])
        nd = None
        if v["ndvi"]:
            rgbn = data.naip_window(cfg, grid)
            nd = method.ndvi(rgbn)
            outs["rgbn"] = (rgbn, grid)
            outs["intensity"] = (_intensity(grid, p), grid)
        roof = data.rasterize_mask(bldg.geometry.values, grid)
        masks, ev = method.canopy_masks(s, m, h_list, grid.cell, nd, roof)
        packed = method.pack(masks, h_list)
        landm = data.rasterize_mask([land], grid)
        water = s["water_return"] & ~masks[h_list[0]]
        land_ok = landm & ~water
        c = lambda a: _core(grid, core, a)
        lc = c(land_ok)
        stats = {"land_m2": float(lc.sum() * grid.cell ** 2),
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

    # NAIP vs lidar intensity, 2023 vs 2013 offsets
    rgbn, g = outs["rgbn"]
    inten, _ = outs["intensity"]
    nir = rgbn[3].astype(float)
    nir[(rgbn == 0).all(0)] = np.nan
    rs, cs = g.window(core)
    res["naip_vs_lidar_shift"] = xcorr_shift(inten[rs, cs], nir[rs, cs], g.cell)
    d, cc = outs["D_2023_struct_1m"], outs["C_2013_1m"]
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
    "A_2023_full": "2023, 0.5 m, NAIP NDVI + lidar structure (the production method)",
    "D_2023_struct_1m": "2023, 1 m, lidar structure only",
    "B_2023_thinned_1m": "2023 thinned to the 2013 pulse density, 1 m, structure only",
    "C_2013_1m": "2013 lidar, 1 m, structure only",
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
               "pulse_2023": r["points_2023"]["pulse_density_core"], "pulse_2013": r["points_2013"]["pulse_density_core"],
               "naip_dx": (r["naip_vs_lidar_shift"] or {}).get("dx_m"), "naip_dy": (r["naip_vs_lidar_shift"] or {}).get("dy_m"),
               "naip_r": (r["naip_vs_lidar_shift"] or {}).get("peak_r"),
               "e13_dx": (r["epoch_shift_2013_vs_2023"] or {}).get("dx_m"),
               "e13_dy": (r["epoch_shift_2013_vs_2023"] or {}).get("dy_m"),
               "e13_dz_ground": r["epoch_dz_open_ground_m"]["median"], "naip_dates": ", ".join(r["naip_dates"]),
               "seconds": r["timing_s"]["total"]}
        for v, st in r["variants"].items():
            for h in h_list:
                row[f"{v}_h{h}"] = st["canopy_pct"][str(h)]
        out["blocks"].append(row)
    blocks = pd.DataFrame(out["blocks"])
    blocks.to_csv(pdir / "blocks_summary.csv", index=False)

    p = parcels[parcels["uvm_land_m2"] > 0].copy()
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
    bridge = pd.DataFrame(rows)
    bridge.to_csv(pdir / "bridge_by_threshold.csv", index=False)
    c = bridge[bridge["variant"] == "C_2013_1m"]
    best = c.loc[c["bias_vs_uvm_pp"].abs().idxmin()]
    out["bridge"]["h_cmp"] = float(best["h"])
    out["bridge"]["h_cmp_bias_pp"] = float(best["bias_vs_uvm_pp"])
    piv = bridge.pivot(index="h", columns="variant", values="pct_area_weighted")
    out["effects"] = {
        "evidence_route_A_minus_D_pp": (piv["A_2023_full"] - piv["D_2023_struct_1m"]).to_dict(),
        "density_D_minus_B_pp": (piv["D_2023_struct_1m"] - piv["B_2023_thinned_1m"]).to_dict(),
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
