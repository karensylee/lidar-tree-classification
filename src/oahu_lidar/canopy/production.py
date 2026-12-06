"""C5: production run. Variant A (the approved rules) on 500 m tiles, mosaics, run checks and map totals."""
import json
import logging
import os
import random
import shutil
import tempfile
import time
import traceback
from concurrent.futures import ProcessPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd
import rasterio
import rasterio.shutil
import shapely

from .. import checkpoint
from ..acquire import _session
from . import data, method, pilot, settings
from .settings import WORK_EPSG

log = logging.getLogger(__name__)
PRODUCTS = {"canopy": "uint8", "chm_dm": "uint16", "evidence": "uint8", "land": "uint8", "canopy1m": "uint8"}
_W = {}


class NoLidar(Exception):
    """The 2023 point cloud has no points over the tile: a coverage gap, not a failure to retry."""


def decision(cfg):
    ok, d = checkpoint.canopy_gate_open(cfg["_config_path"])
    if not ok:
        raise SystemExit(f"CANOPY GATE CLOSED: {d}")
    return d


def domains(cfg):
    b = cfg["_paths"]["boundaries"]
    read = lambda n: gpd.read_file(b / f"{n}.gpkg").geometry.iloc[0]
    land = read("oahu_land")
    return {"S13": read("S13"), "U13": read("U13"), "OAHU": land,
            "URBAN_ALL": read("state_urban_district").intersection(land)}


def tile_list(cfg):
    """All tiles, S13 first; columns tile, in_S13, geometry. Built by C2 (`cli data`)."""
    inp = cfg["_paths"]["inputs"]
    s13 = gpd.read_parquet(inp / "tiles_S13.parquet")
    oahu = gpd.read_parquet(inp / "tiles_OAHU.parquet")
    rest = oahu[~oahu["tile"].isin(s13["tile"])]
    return pd.concat([s13.assign(in_S13=True), rest.assign(in_S13=False)], ignore_index=True)


def _init_worker(config_path):
    cfg = settings.load(config_path)
    cfg["_decision"] = decision(cfg)
    _W.update(cfg=cfg, sess=_session(), bldg=data.buildings(cfg), dom=domains(cfg))
    _W["land"] = _W["dom"]["OAHU"]


def _done(outdir, tile):
    j = outdir / f"{tile}.json"
    return j.exists() and json.loads(j.read_text()).get("status") in ("ok", "no_lidar")


def run_tile(tile, x0, y0, outdir, size=500):
    """Map one tile with the approved settings; writes the core rasters and <tile>.json last."""
    cfg, h_list = _W["cfg"], _W["cfg"]["method"]["h_candidates"]
    h_min = cfg["_decision"]["h_min"]
    t0 = time.time()
    core = (x0, y0, x0 + size, y0 + size)
    buf = cfg["data"]["tile_buffer_m"]
    bounds = (core[0] - buf, core[1] - buf, core[2] + buf, core[3] + buf)
    box = shapely.box(*bounds)
    try:
        pts = pilot.fetch_points(_W["sess"], cfg, "2023", bounds)
    except RuntimeError as e:
        if "no EPT points" in str(e):
            raise NoLidar(str(e)) from e
        raise
    t_fetch = time.time() - t0
    if len(pts["x"]) == 0:
        raise NoLidar("no lidar points")
    bl = _W["bldg"].geometry.values[_W["bldg"].sindex.query(box)]
    land = shapely.clip_by_rect(_W["land"], *bounds)
    grid = method.Grid.from_bounds(bounds, cfg["method"]["cell_m"])
    r = pilot.compute_variant(cfg, grid, pts, "2023", core, bl, land, True)
    first = pts["return_number"] == 1
    inside = first & (pts["x"] >= core[0]) & (pts["x"] < core[2]) & (pts["y"] >= core[1]) & (pts["y"] < core[3])
    n_pts = int(len(pts["x"]))
    del pts
    c = lambda a: pilot._core(grid, core, a)
    packed, land_ok = c(r["packed"]), c(r["land_ok"])
    cg = method.Grid(core[0], core[3], *packed.shape[::-1], grid.cell)
    hm = method.unpack(packed, h_list, h_min)
    m1 = hm.reshape(hm.shape[0] // 2, 2, hm.shape[1] // 2, 2).mean((1, 3)) >= 0.5
    g1 = method.Grid(core[0], core[3], m1.shape[1], m1.shape[0], 2 * grid.cell)
    pilot._write(outdir / f"{tile}_canopy.tif", packed, cg, "uint8")
    pilot._write(outdir / f"{tile}_chm_dm.tif", np.clip(c(r["s"]["chm"]) * 10, 0, 65000), cg, "uint16")
    pilot._write(outdir / f"{tile}_evidence.tif", c(r["ev"]), cg, "uint8")
    pilot._write(outdir / f"{tile}_land.tif", land_ok, cg, "uint8")
    pilot._write(outdir / f"{tile}_canopy1m.tif", m1, g1, "uint8")
    stats = {"tile": tile, "status": "ok", "x0": x0, "y0": y0, "n_points": n_pts,
             "pulse_density": float(inside.sum() / size ** 2), "seconds": time.time() - t0, "fetch_s": t_fetch,
             "land_m2": float(land_ok.sum() * grid.cell ** 2),
             "data_coverage_of_land": float(land_ok.sum() / max(c(r["landm"]).sum(), 1)), "domains": {}}
    info = r["info"]
    cal, sh = info.get("ndvi_calibration", {}), info.get("naip_vs_lidar_shift") or {}
    stats.update(ndvi_threshold=cal.get("threshold"), ndvi_method=cal.get("method"),
                 naip_dx=sh.get("dx_m"), naip_dy=sh.get("dy_m"), naip_r=sh.get("peak_r"),
                 naip_shift_applied=sh.get("applied"))
    for name, geom in _W["dom"].items():
        g = shapely.clip_by_rect(geom, *core)
        if g.is_empty:
            continue
        dm = data.rasterize_mask([g], cg) & land_ok
        if dm.any():
            stats["domains"][name] = {"land_cells": int(dm.sum()), **{
                f"canopy_cells_h{h}": int((method.unpack(packed, h_list, h) & dm).sum()) for h in h_list}}
    (outdir / f"{tile}.json").write_text(json.dumps(stats, default=str))
    return stats


def _attempt(tile, x0, y0, outdir, retries):
    for k in range(retries + 1):
        try:
            return run_tile(tile, x0, y0, outdir)
        except NoLidar as e:
            err = {"tile": tile, "status": "no_lidar", "error": str(e)}
            (outdir / f"{tile}.json").write_text(json.dumps(err))
            return err
        except Exception as e:
            err = {"tile": tile, "status": "error", "attempt": k + 1, "error": repr(e),
                   "trace": traceback.format_exc()[-2000:]}
            time.sleep(min(60, 5 * 2 ** k))
    (outdir / f"{tile}.json").write_text(json.dumps(err))
    return err


def run(cfg, extent="S13", workers=None, limit=None):
    """Process the tiles of an extent (S13 first, then the rest of OAHU), resumably, sharded by session."""
    d = decision(cfg)
    if extent not in d["extents"]:
        raise SystemExit(f"{extent} not in approved extents {d['extents']}")
    p = cfg["production"]
    outdir = cfg["_paths"]["tiles"]
    outdir.mkdir(parents=True, exist_ok=True)
    tiles = tile_list(cfg)
    if extent == "S13":
        tiles = tiles[tiles["in_S13"]]
    shard, n_sh = int(os.environ.get("CANOPY_SHARD", 0)), int(p.get("sessions", 1))
    tiles = tiles[tiles.index % n_sh == shard]
    todo = [t for t in tiles.itertuples() if not _done(outdir, t.tile)]
    if limit:
        todo = todo[:limit]
    log.info("%s: %d tiles, %d to do (shard %d/%d)", extent, len(tiles), len(todo), shard, n_sh)
    logf = cfg["_paths"]["root"] / "run_log.jsonl"
    t0, n_ok, n_err = time.time(), 0, 0
    with ProcessPoolExecutor(workers or p["workers"], initializer=_init_worker,
                             initargs=(cfg["_config_path"],)) as ex:
        futs = {ex.submit(_attempt, t.tile, *map(int, t.geometry.bounds[:2]), outdir, p["retries"]): t.tile
                for t in todo}
        for i, f in enumerate(as_completed(futs), 1):
            r = f.result()
            n_ok += r["status"] == "ok"
            n_err += r["status"] == "error"
            with logf.open("a") as fh:
                fh.write(json.dumps({"utc": datetime.now(timezone.utc).isoformat(), "extent": extent,
                                     **{k: r.get(k) for k in ("tile", "status", "seconds", "error")}}) + "\n")
            if i % 25 == 0 or i == len(futs):
                rate = (time.time() - t0) / i
                log.info("%d/%d done (%d errors), %.1f s per tile, about %.1f h left", i, len(futs), n_err, rate,
                         rate * (len(futs) - i) / 3600)
    return {"extent": extent, "tiles": len(tiles), "processed": len(todo), "ok": n_ok, "errors": n_err,
            "hours": (time.time() - t0) / 3600}


def stats_table(cfg):
    rows = [json.loads(f.read_text()) for f in sorted(cfg["_paths"]["tiles"].glob("*.json"))]
    df = pd.DataFrame(rows)
    if "domains" in df:
        df["domains"] = df["domains"].map(lambda d: d if isinstance(d, dict) else {})
    df.drop(columns=["trace"], errors="ignore").assign(domains=df.get("domains", pd.Series(dtype=object)).map(
        json.dumps)).to_parquet(cfg["_paths"]["root"] / "tile_stats.parquet")
    return df


def _vrt(paths, out, dtype, cell, nodata=None, size=500):
    """Mosaic VRT over aligned tiles (all on the same grid, one file per tile)."""
    xy = [tuple(map(int, Path(p).name.split("_")[:2])) for p in paths]
    x0, y0 = min(x for x, _ in xy), min(y for _, y in xy)
    x1, y1 = max(x for x, _ in xy) + size, max(y for _, y in xy) + size
    nx, ny, px = int((x1 - x0) / cell), int((y1 - y0) / cell), int(size / cell)
    gdt = {"uint8": "Byte", "uint16": "UInt16"}[dtype]
    srs = rasterio.crs.CRS.from_epsg(WORK_EPSG).to_wkt().replace("&", "&amp;").replace('"', "&quot;")
    src = "".join(
        f'<SimpleSource><SourceFilename relativeToVRT="0">{p}</SourceFilename><SourceBand>1</SourceBand>'
        f'<SrcRect xOff="0" yOff="0" xSize="{px}" ySize="{px}"/>'
        f'<DstRect xOff="{int((x - x0) / cell)}" yOff="{int((y1 - y - size) / cell)}" xSize="{px}" ySize="{px}"/>'
        f'</SimpleSource>' for p, (x, y) in zip(paths, xy))
    out.write_text(f'<VRTDataset rasterXSize="{nx}" rasterYSize="{ny}"><SRS>{srs}</SRS>'
                   f'<GeoTransform>{x0}, {cell}, 0, {y1}, 0, {-cell}</GeoTransform>'
                   f'<VRTRasterBand dataType="{gdt}" band="1">'
                   f'{"" if nodata is None else f"<NoDataValue>{nodata}</NoDataValue>"}{src}</VRTRasterBand></VRTDataset>')


def mosaic(cfg, extent):
    """COG mosaics from the finished tiles of an extent (nodata where no tile)."""
    df = stats_table(cfg)
    tiles = tile_list(cfg)
    if extent == "S13":
        tiles = tiles[tiles["in_S13"]]
    ok = set(df.loc[df["status"] == "ok", "tile"]) & set(tiles["tile"])
    tdir, out = cfg["_paths"]["tiles"], cfg["_paths"]["root"]
    names = {"canopy": ("canopy_2023_05m", 255), "chm_dm": ("chm_2023_05m", 65535),
             "evidence": ("evidence_2023_05m", None), "canopy1m": ("canopy_2023_1m", 255)}
    res = {}
    for prod, (name, nodata) in names.items():
        paths = [str(tdir / f"{t}_{prod}.tif") for t in sorted(ok)]
        cell = cfg["method"]["cell_m"] * (2 if prod == "canopy1m" else 1)
        vrt = out / f"{extent.lower()}_{name}.vrt"
        _vrt(paths, vrt, PRODUCTS[prod], cell, nodata)
        cog = out / f"{extent.lower()}_{name}.tif"
        with rasterio.Env(GDAL_NUM_THREADS="ALL_CPUS", GDAL_CACHEMAX=2048):
            rasterio.shutil.copy(str(vrt), str(cog), driver="COG", COMPRESS="DEFLATE", BIGTIFF="YES",
                                 BLOCKSIZE=512, OVERVIEW_RESAMPLING="NEAREST", NUM_THREADS="ALL_CPUS")
        res[name] = str(cog)
    return res


def checks(cfg, extent, n_edges=200, repro_share=0.01, seed=20261206):
    """Coverage, seams, reproducibility, pilot comparison and unadjusted map totals for an extent."""
    h_list, h_min = cfg["method"]["h_candidates"], decision(cfg)["h_min"]
    tdir = cfg["_paths"]["tiles"]
    df = stats_table(cfg)
    tiles = tile_list(cfg)
    if extent == "S13":
        tiles = tiles[tiles["in_S13"]]
    df = df[df["tile"].isin(tiles["tile"])]
    ok = df[df["status"] == "ok"]
    dom = domains(cfg)
    clip = dom["S13"] if extent == "S13" else dom["OAHU"]
    missing = tiles[~tiles["tile"].isin(ok["tile"])]
    out = {"extent": extent, "tiles": len(tiles), "tiles_ok": len(ok), "tiles_missing": len(missing),
           "missing_land_km2": float(sum(g.intersection(clip).area for g in missing.geometry) / 1e6),
           "errors": df[df["status"] == "error"][["tile", "error"]].to_dict("records") if "error" in df else [],
           "no_lidar_tiles": int((df["status"] == "no_lidar").sum()),
           "no_lidar_land_km2": float(sum(g.intersection(clip).area for g in
                                          tiles[tiles["tile"].isin(df.loc[df["status"] == "no_lidar", "tile"])].geometry) / 1e6)}
    cov = ok["data_coverage_of_land"]
    out["lidar_coverage_of_land"] = float((cov * ok["land_m2"]).sum() / ok["land_m2"].sum()) if len(ok) else None
    rng = random.Random(seed)
    okset = set(ok["tile"])
    pairs = [(t, f"{int(t.split('_')[0]) + 500}_{t.split('_')[1]}") for t in okset]
    pairs = [p for p in pairs if p[1] in okset]
    seam = []
    for a, b in rng.sample(pairs, min(n_edges, len(pairs))):
        with rasterio.open(tdir / f"{a}_canopy.tif") as s:
            A = method.unpack(s.read(1)[:, -2:], h_list, h_min)
        with rasterio.open(tdir / f"{b}_canopy.tif") as s:
            B = method.unpack(s.read(1)[:, :1], h_list, h_min)
        seam.append({"across": float((A[:, 1] != B[:, 0]).mean()), "within": float((A[:, 0] != A[:, 1]).mean())})
    seam = pd.DataFrame(seam)
    out["seams"] = {"edges": len(seam), "change_rate_across_edge": float(seam["across"].mean()) if len(seam) else None,
                    "change_rate_within_tile": float(seam["within"].mean()) if len(seam) else None}
    redo = rng.sample(sorted(okset), max(1, int(round(repro_share * len(okset))))) if okset else []
    same = []
    if redo:
        _init_worker(cfg["_config_path"])
        with tempfile.TemporaryDirectory() as tmp:
            for t in redo:
                x0, y0 = map(int, t.split("_"))
                run_tile(t, x0, y0, Path(tmp))
                for prod in PRODUCTS:
                    with rasterio.open(tdir / f"{t}_{prod}.tif") as s1, rasterio.open(Path(tmp) / f"{t}_{prod}.tif") as s2:
                        same.append({"tile": t, "product": prod, "identical": bool(np.array_equal(s1.read(), s2.read()))})
    same = pd.DataFrame(same)
    out["reproducibility"] = {"tiles": len(redo), "all_identical": bool(same["identical"].all()) if len(same) else None,
                              "differing": same[~same["identical"]].to_dict("records") if len(same) else []}
    out["pilot_comparison"] = _pilot_compare(cfg, ok, h_list)
    out["map_totals_unadjusted"] = totals(ok, h_list, cfg["method"]["cell_m"] ** 2)
    path = cfg["_paths"]["root"] / f"c5_checks_{extent}.json"
    path.write_text(json.dumps(out, indent=2, default=str))
    return out


def _pilot_compare(cfg, ok, h_list):
    """Canopy % of land in each pilot block core: production tiles vs the C4 pilot run (variant A)."""
    blocks = gpd.read_file(cfg["_paths"]["pilot"] / "blocks.gpkg")
    summ = pd.read_csv(cfg["_paths"]["pilot"] / "blocks_summary.csv").set_index("block")
    okset, rows = set(ok["tile"]), []
    for _, b in blocks.iterrows():
        x0, y0, x1, y1 = map(int, b.geometry.bounds)
        tl = [f"{x}_{y}" for x in range(x0, x1, 500) for y in range(y0, y1, 500)]
        if not all(t in okset for t in tl):
            continue
        can = {h: 0 for h in h_list}
        land = 0
        for t in tl:
            with rasterio.open(cfg["_paths"]["tiles"] / f"{t}_canopy.tif") as s:
                pk = s.read(1)
            with rasterio.open(cfg["_paths"]["tiles"] / f"{t}_land.tif") as s:
                lm = s.read(1).astype(bool)
            land += lm.sum()
            for h in h_list:
                can[h] += (method.unpack(pk, h_list, h) & lm).sum()
        rows.append({"block": b["name"], **{f"prod_h{h}": 100 * can[h] / max(land, 1) for h in h_list},
                     **{f"pilot_h{h}": summ.loc[b["name"], f"A_2023_full_h{h}"] for h in h_list}})
    df = pd.DataFrame(rows)
    if df.empty:
        return {"blocks": 0}
    diff = {str(h): float((df[f"prod_h{h}"] - df[f"pilot_h{h}"]).abs().max()) for h in h_list}
    return {"blocks": len(df), "max_abs_diff_pp": diff, "table": df.round(3).to_dict("records"),
            "note": "Tiles calibrate NDVI and co-register NAIP per 500 m tile, the pilot per 1 km block, so small "
                    "differences are expected; identical code otherwise (pilot.compute_variant)."}


def totals(ok, h_list, cell_m2):
    """Unadjusted map proportion: canopy % of land per domain, summed over tiles (not the C6 estimate)."""
    acc = {}
    for d in ok["domains"]:
        for name, v in d.items():
            a = acc.setdefault(name, {"land_cells": 0, **{f"canopy_cells_h{h}": 0 for h in h_list}})
            for k in a:
                a[k] += v.get(k, 0)
    return {name: {"land_km2": a["land_cells"] * cell_m2 / 1e6,
                   **{f"canopy_pct_h{h}": 100 * a[f"canopy_cells_h{h}"] / max(a["land_cells"], 1) for h in h_list},
                   "label": "unadjusted map proportion"} for name, a in acc.items()}
