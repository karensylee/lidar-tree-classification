"""C6: stratified sample, interpretation chips, AI and human labels, area-adjusted canopy estimates.

Design (prompts/canopy/C6_accuracy.md, Olofsson et al. 2014):
- domains U13, S13_rest (S13 minus U13) and OAHU_rest (Oahu land outside S13), sampled separately;
- strata within each domain from the production map at h_min: 0 non-canopy, 1 edge (non-canopy within
  edge_buffer_m.noncanopy of canopy, or canopy within edge_buffer_m.canopy of non-canopy), 2 canopy;
- sample unit: a 0.5 m pixel centre, drawn with the configured seed after C5.
URBAN_ALL is estimated by post-stratification.
"""
import json
import logging
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from pathlib import Path

import geopandas as gpd
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import rasterio
import shapely
from scipy import ndimage

from ..acquire import _session
from . import data, method, pilot, production

log = logging.getLogger(__name__)
DOMAINS = ["U13", "S13_rest", "OAHU_rest"]
STRATA = {0: "noncanopy", 1: "edge", 2: "canopy"}
_W = {}


def _domain_geoms(cfg):
    d = production.domains(cfg)
    return {"U13": d["U13"], "S13_rest": d["S13"].difference(d["U13"]),
            "OAHU_rest": d["OAHU"].difference(d["S13"]), "URBAN_ALL": d["URBAN_ALL"]}


def _init(config_path):
    cfg = production.settings.load(config_path)
    cfg["_decision"] = production.decision(cfg)
    _W.update(cfg=cfg, dom=_domain_geoms(cfg))


def tile_strata(cfg, tile, dom):
    """Per-pixel stratum (-1 outside land), domain index (-1 none) and URBAN_ALL flag for one tile."""
    h_list, h = cfg["method"]["h_candidates"], cfg["_decision"]["h_min"]
    tdir, cell = cfg["_paths"]["tiles"], cfg["method"]["cell_m"]
    with rasterio.open(tdir / f"{tile}_canopy.tif") as s:
        can = method.unpack(s.read(1), h_list, h)
        tf = s.transform
    with rasterio.open(tdir / f"{tile}_land.tif") as s:
        land = s.read(1).astype(bool)
    eb = cfg["accuracy"]["edge_buffer_m"]
    d_to_can = ndimage.distance_transform_edt(~can) * cell
    d_to_non = ndimage.distance_transform_edt(can) * cell
    edge = (~can & (d_to_can <= eb["noncanopy"])) | (can & (d_to_non <= eb["canopy"]))
    strat = np.where(edge, 1, np.where(can, 2, 0))
    strat[~land] = -1
    x0, y0 = map(int, tile.split("_"))
    g = method.Grid(x0, y0 + 500, can.shape[1], can.shape[0], cell)
    dom_idx = np.full(can.shape, -1, np.int8)
    for i, name in enumerate(DOMAINS):
        geom = shapely.clip_by_rect(dom[name], x0, y0, x0 + 500, y0 + 500)
        if not geom.is_empty:
            dom_idx[data.rasterize_mask([geom], g) & (dom_idx < 0)] = i
    ug = shapely.clip_by_rect(dom["URBAN_ALL"], x0, y0, x0 + 500, y0 + 500)
    urban = data.rasterize_mask([ug], g) if not ug.is_empty else np.zeros(can.shape, bool)
    return strat, dom_idx, urban, tf


def _count_tile(tile):
    strat, dom, urban, _ = tile_strata(_W["cfg"], tile, _W["dom"])
    rows = []
    for di, dname in enumerate(DOMAINS):
        for si in STRATA:
            m = (dom == di) & (strat == si)
            n = int(m.sum())
            if n:
                rows.append({"tile": tile, "domain": dname, "stratum": STRATA[si], "pixels": n,
                             "pixels_urban": int((m & urban).sum())})
    return rows


def stratum_counts(cfg, workers=8):
    """Pixel counts per tile, domain and stratum (the population for the sample and the weights)."""
    st = production.stats_table(cfg)
    tiles = sorted(st.loc[st["status"] == "ok", "tile"])
    rows = []
    with ProcessPoolExecutor(workers, initializer=_init, initargs=(cfg["_config_path"],)) as ex:
        for r in ex.map(_count_tile, tiles, chunksize=20):
            rows += r
    df = pd.DataFrame(rows)
    df.to_parquet(cfg["_paths"]["accuracy"] / "stratum_counts.parquet")
    return df


def allocate(cfg, counts, pilot_acc=None):
    """Sample sizes per domain and stratum: at least n_min_stratum, the rest in proportion to area.
    Also the expected SE of the canopy proportion per domain, from the pilot accuracies."""
    a = cfg["accuracy"]
    tot = counts.groupby(["domain", "stratum"])["pixels"].sum().unstack(fill_value=0)
    pilot_acc = pilot_acc or {"canopy": 0.99, "edge": 0.5, "noncanopy": 0.03}  # P(reference canopy | stratum)
    alloc, expected = {}, {}
    for dname, n in a["domains"].items():
        N = tot.loc[dname]
        k = len(N)
        base = {s: a["n_min_stratum"] for s in N.index}
        rest = n - a["n_min_stratum"] * k
        share = N / N.sum()
        add = (share * rest).round().astype(int)
        add.iloc[np.argmax(share.values)] += rest - add.sum()
        alloc[dname] = {s: int(base[s] + add[s]) for s in N.index}
        W = share
        se = np.sqrt(sum(W[s] ** 2 * pilot_acc[s] * (1 - pilot_acc[s]) / alloc[dname][s] for s in N.index))
        expected[dname] = {"area_km2": float(N.sum() * cfg["method"]["cell_m"] ** 2 / 1e6),
                           "stratum_share": W.round(4).to_dict(), "n": alloc[dname],
                           "expected_se_canopy_pct_points": float(100 * se)}
    out = {"allocation": alloc, "expected": expected, "assumed_p_ref_canopy_by_stratum": pilot_acc}
    (cfg["_paths"]["accuracy"] / "design.json").write_text(json.dumps(out, indent=2))
    return out


def draw_sample(cfg, counts, alloc):
    """Pixel-centre sample: tiles drawn with probability proportional to stratum pixels, then a pixel at
    random within the tile (equivalent to simple random sampling of pixels within each stratum)."""
    rng = np.random.default_rng(cfg["accuracy"]["seed"])
    _init(cfg["_config_path"])
    cell = cfg["method"]["cell_m"]
    pts = []
    for dname, per in alloc["allocation"].items():
        for sname, n in per.items():
            c = counts[(counts["domain"] == dname) & (counts["stratum"] == sname)].reset_index(drop=True)
            picks = rng.choice(len(c), size=n, p=c["pixels"] / c["pixels"].sum())
            for ti in sorted(set(picks)):
                tile = c.loc[ti, "tile"]
                strat, dom, urban, tf = tile_strata(_W["cfg"], tile, _W["dom"])
                rr, cc = np.nonzero((dom == DOMAINS.index(dname)) & (strat == {v: k for k, v in STRATA.items()}[sname]))
                for j in rng.choice(len(rr), size=int((picks == ti).sum()), replace=False):
                    x, y = tf * (cc[j] + 0.5, rr[j] + 0.5)
                    pts.append({"domain": dname, "stratum": sname, "tile": tile, "x": x, "y": y,
                                "urban_all": bool(urban[rr[j], cc[j]])})
    df = pd.DataFrame(pts)
    order = rng.permutation(len(df))
    df = df.iloc[order].reset_index(drop=True)
    df["point_id"] = [f"c6_{i:04d}" for i in range(len(df))]
    h_list = cfg["method"]["h_candidates"]
    for tile, g in df.groupby("tile"):
        with rasterio.open(cfg["_paths"]["tiles"] / f"{tile}_canopy.tif") as s:
            v = np.array([x[0] for x in s.sample(zip(g["x"], g["y"]))])
        with rasterio.open(cfg["_paths"]["tiles"] / f"{tile}_chm_dm.tif") as s:
            ch = np.array([x[0] for x in s.sample(zip(g["x"], g["y"]))]) / 10
        for i, h in enumerate(h_list):
            df.loc[g.index, f"map_h{h}"] = (v >> i) & 1
        df.loc[g.index, "chm_2023"] = ch
    gdf = gpd.GeoDataFrame(df, geometry=gpd.points_from_xy(df["x"], df["y"]), crs=production.WORK_EPSG)
    gdf.to_file(cfg["_paths"]["accuracy"] / "sample.gpkg", driver="GPKG")
    return gdf


# ---------- chips ----------

def _hag_points(cfg, pts, epoch, bounds):
    grid = method.Grid.from_bounds(bounds, cfg["method"]["cell_m"])
    ep = cfg["epochs"][epoch]
    s = method.surfaces(grid, pts, cfg["method"], ep["ground"], ep["exclude"], ())
    r, c, ok = grid.index(pts["x"], pts["y"])
    hag = np.full(len(pts["x"]), np.nan)
    hag[ok] = pts["z"][ok] - s["dtm"][r[ok], c[ok]]
    keep = ~np.isin(pts["classification"], ep["exclude"]) & ~pts.get("withheld", np.zeros(len(hag), bool))
    return s["chm"], grid, hag, keep


def chip(cfg, sess, p, outdir, half=20, prof_half=15, prof_w=0.75):
    """One interpretation chip: 2023 NAIP, CIR, CHM and cross-section; 2013 CHM and cross-section."""
    buf = half + 10
    bounds = (p.x - buf, p.y - buf, p.x + buf, p.y + buf)
    fig, ax = plt.subplots(2, 4, figsize=(12, 6.4), gridspec_kw={"width_ratios": [1, 1, 1.12, 1.25],
                                                                   "wspace": 0.32, "hspace": 0.32})
    info = {}
    g40 = method.Grid.from_bounds((p.x - half, p.y - half, p.x + half, p.y + half), cfg["method"]["cell_m"])
    rgbn = data.naip_window(cfg, g40).astype(float) / 255
    ax[0, 0].imshow(np.clip(np.dstack(rgbn[:3]) * 1.6, 0, 1)); ax[0, 0].set_title("NAIP 2022-23")
    ax[0, 1].imshow(np.clip(np.dstack([rgbn[3], rgbn[0], rgbn[1]]) * 1.6, 0, 1)); ax[0, 1].set_title("NAIP CIR")
    for row, epoch in ((0, "2023"), (1, "2013")):
        try:
            pts = pilot.fetch_points(sess, cfg, epoch, bounds)
            chm, grid, hag, keep = _hag_points(cfg, pts, epoch, bounds)
            rs, cs = grid.window((p.x - half, p.y - half, p.x + half, p.y + half))
            sub = chm[rs, cs]
            r, c, _ = grid.index(np.array([p.x]), np.array([p.y]))
            info[f"chm_{epoch}"] = float(chm[r[0], c[0]])
            im = ax[row, 2].imshow(sub, cmap="viridis", vmin=0, vmax=20)
            fig.colorbar(im, ax=ax[row, 2], fraction=0.046)
            sel = keep & (np.abs(pts["y"] - p.y) <= prof_w) & (np.abs(pts["x"] - p.x) <= prof_half)
            gr = np.isin(pts["classification"], cfg["epochs"][epoch]["ground"])
            ax[row, 3].scatter(pts["x"][sel & gr] - p.x, hag[sel & gr], s=2, c="saddlebrown")
            ax[row, 3].scatter(pts["x"][sel & ~gr] - p.x, hag[sel & ~gr], s=2, c="forestgreen")
            ax[row, 3].axvline(0, color="red", lw=1.2)
            ax[row, 3].axhline(cfg["_decision"]["h_min"], color="grey", lw=0.6, ls="--")
            ax[row, 3].set_xlim(-prof_half, prof_half)
            ax[row, 3].set_ylim(-1, max(8, np.nanpercentile(hag[sel], 99) + 1 if sel.any() else 8))
            ax[row, 3].set_ylabel("")
            ax[row, 3].set_xlabel("m from point")
        except Exception as e:
            info[f"chm_{epoch}"] = None
            ax[row, 2].text(0.5, 0.5, f"no {epoch} lidar", ha="center")
        ax[row, 2].set_title(f"CHM {epoch} (m)")
        ax[row, 3].set_title(f"{epoch} profile W-E, height above ground (m)", fontsize=10)
    mid = g40.nx / 2
    for a in (ax[0, 0], ax[0, 1], ax[0, 2], ax[1, 2]):
        a.plot(mid, mid, "+", color="red", ms=14, mew=1.5)
        a.set_xticks([]); a.set_yticks([])
    for a in (ax[1, 0], ax[1, 1]):
        a.axis("off")
    ax[1, 0].text(0, 0.8, "Top row: 2023 (NAIP says what it is,\nlidar says whether it is there).\n\n"
                          "Bottom row: 2013 (lidar only).\nBrown = ground returns,\ngreen = other returns,\n"
                          "dashed line = 3 m.", fontsize=10, va="top")
    c23, c13 = info.get("chm_2023"), info.get("chm_2013")
    fmt = lambda v: "none" if v is None else f"{v:.1f} m"
    fig.suptitle(f"{p.point_id}   CHM at point: 2023 {fmt(c23)}, 2013 {fmt(c13)}   NAIP {p.naip_date}")
    fig.subplots_adjust(left=0.01, right=0.95, top=0.9, bottom=0.08)
    fig.savefig(outdir / f"{p.point_id}.png", dpi=72)
    plt.close(fig)
    return {"point_id": p.point_id, "chip_chm_2023": c23, "chip_chm_2013": c13}


def make_chips(cfg, workers=8):
    sample = gpd.read_file(cfg["_paths"]["accuracy"] / "sample.gpkg")
    naip = data.naip_index(cfg)
    j = gpd.sjoin(sample[["point_id", "geometry"]], naip[["date", "geometry"]], predicate="within", how="left")
    dates = j.groupby("point_id")["date"].max().astype(str)
    sample["naip_date"] = sample["point_id"].map(dates)
    out = cfg["_paths"]["accuracy"] / "chips"
    out.mkdir(exist_ok=True)
    cfg = dict(cfg)
    cfg["_decision"] = production.decision(cfg)
    todo = [p for p in sample.itertuples() if not (out / f"{p.point_id}.png").exists()]

    def one(p):
        return chip(cfg, _session(), p, out)

    with ThreadPoolExecutor(workers) as ex:
        rows = list(ex.map(one, todo))
    sample[["point_id", "naip_date"]].to_csv(cfg["_paths"]["accuracy"] / "naip_dates.csv", index=False)
    return {"chips": len(list(out.glob("*.png"))), "new": len(rows)}


def sheets(cfg, per=3):
    """Stack chips into sheets (sorted by point_id, which is in random order) for AI interpreters."""
    from PIL import Image
    src = cfg["_paths"]["accuracy"] / "chips"
    out = cfg["_paths"]["accuracy"] / "sheets"
    out.mkdir(exist_ok=True)
    fs = sorted(src.glob("*.png"))
    for k in range(0, len(fs), per):
        ims = [Image.open(f).convert("RGB") for f in fs[k:k + per]]
        w, h = ims[0].size
        sh = Image.new("RGB", (w, h * len(ims)), "white")
        for i, im in enumerate(ims):
            sh.paste(im, (0, h * i))
        sh.save(out / f"s{k // per:04d}.png")
    return {"sheets": (len(fs) + per - 1) // per}


# ---------- labels and estimates ----------

TREE = {"tree", "palm"}


def load_labels(cfg):
    ldir = Path(cfg["_paths"]["report"]) / "accuracy_labels"
    labels = pd.concat([pd.read_csv(f) for f in sorted(ldir.glob("labels_*.csv"))], ignore_index=True)
    return labels


def audit_set(cfg, random_share=0.05, seed=20261206):
    """Points for a person: AI-AI disagreements (2023 or 2013), AI consensus vs map disagreements at
    h_min, and a random share of the rest. Group is recorded but not shown to the person."""
    labels = load_labels(cfg)
    ai = labels[labels["interpreter"].str.startswith(pilot.AI_PREFIX)]
    s = gpd.read_file(cfg["_paths"]["accuracy"] / "sample.gpkg").set_index("point_id")
    h = production.decision(cfg)["h_min"]
    w23 = ai.assign(t=ai["label_2023"].isin(TREE)).pivot_table(index="point_id", columns="interpreter", values="t",
                                                               aggfunc="first")
    w13 = ai.assign(t=ai["label_2013"].isin(TREE)).pivot_table(index="point_id", columns="interpreter", values="t",
                                                               aggfunc="first")
    split = (w23.nunique(axis=1) > 1) | (w13.nunique(axis=1) > 1)
    unsure = ai.groupby("point_id").apply(lambda g: (g["label_2023"] == "unsure").any())
    cons = w23.all(axis=1) & (s.loc[w23.index, "chm_2023"] >= h)
    vs_map = ~split & (cons.astype(int) != s.loc[w23.index, f"map_h{h}"].astype(int))
    g = pd.Series("random", index=w23.index)
    g[vs_map] = "map_disagreement"
    g[split | unsure.reindex(w23.index, fill_value=False)] = "interpreter_disagreement"
    rest = g[g == "random"].index
    rnd = pd.Index(np.random.default_rng(seed).choice(rest, size=int(round(random_share * len(rest))), replace=False))
    audit = g[(g != "random") | g.index.isin(rnd)].rename("group").reset_index()
    ldir = Path(cfg["_paths"]["report"]) / "accuracy_labels"
    audit.sort_values("point_id").to_csv(ldir / "audit_points.csv", index=False)
    out = cfg["_paths"]["accuracy"] / "chips_audit"
    out.mkdir(exist_ok=True)
    import shutil
    for pid in audit["point_id"]:
        shutil.copy(cfg["_paths"]["accuracy"] / "chips" / f"{pid}.png", out / f"{pid}.png")
    return audit["group"].value_counts().to_dict()


def reference(cfg):
    """Final label per point: a person's if present, else the AI consensus, else the first AI label."""
    labels = load_labels(cfg)
    labels["_ai"] = labels["interpreter"].str.startswith(pilot.AI_PREFIX)
    labels = labels.sort_values(["_ai", "interpreter"], kind="stable")
    return labels.drop_duplicates("point_id", keep="first").set_index("point_id")


def _est(df, W, y, x=None):
    """Stratified mean (or ratio) and SE; df has a stratum key column 'key' and weights W[key]."""
    g = df.assign(_y=y.astype(float), _x=(x if x is not None else pd.Series(1.0, index=df.index)).astype(float))
    my, mx, n = g.groupby("key")["_y"].mean(), g.groupby("key")["_x"].mean(), g.groupby("key").size()
    w = W.reindex(my.index).fillna(0)
    w = w / w.sum()
    Y, X = (w * my).sum(), (w * mx).sum()
    r = Y / X if X else np.nan
    g["_r"] = g["_y"] - r * g["_x"]
    var = (w ** 2 * g.groupby("key")["_r"].var(ddof=1).fillna(0) / n).sum() / X ** 2 if X else np.nan
    return float(r), float(np.sqrt(var))


def estimate(cfg):
    """Area-adjusted canopy proportions, accuracies and error matrices per domain and combined extents."""
    h_list = [2.0, production.decision(cfg)["h_min"], 5.0]
    s = gpd.read_file(cfg["_paths"]["accuracy"] / "sample.gpkg").set_index("point_id")
    ref = reference(cfg)
    df = s.join(ref[["label_2023", "label_2013", "interpreter"]], how="inner")
    df = df[df["label_2023"] != "unsure"]
    counts = pd.read_parquet(cfg["_paths"]["accuracy"] / "stratum_counts.parquet")
    cell2 = cfg["method"]["cell_m"] ** 2
    N = counts.groupby(["domain", "stratum"])["pixels"].sum()
    NU = counts.groupby(["domain", "stratum"])["pixels_urban"].sum()
    df["key"] = df["domain"] + "/" + df["stratum"]
    extents = {"U13": ["U13"], "S13_rest": ["S13_rest"], "OAHU_rest": ["OAHU_rest"], "S13": ["U13", "S13_rest"],
               "OAHU": DOMAINS}
    res = {"n_points": int(len(df)), "label_source": df["interpreter"].value_counts().to_dict(), "by_extent": {}}
    acre = 4046.8564224
    for name, doms in list(extents.items()) + [("URBAN_ALL", DOMAINS)]:
        sub = df[df["domain"].isin(doms)]
        if name == "URBAN_ALL":
            sub = sub[sub["urban_all"].astype(bool)]
            W = pd.Series({f"{d}/{t}": v for (d, t), v in NU.items() if d in doms})
        else:
            W = pd.Series({f"{d}/{t}": v for (d, t), v in N.items() if d in doms})
        area_m2 = float(W.sum() * cell2)
        out = {"land_acres": area_m2 / acre, "n": int(len(sub)), "by_h": {}}
        if name == "URBAN_ALL":
            out["note"] = "post-stratified: sample points inside URBAN_ALL, weights = URBAN_ALL pixels per stratum"
        for h in h_list:
            refc = sub["label_2023"].isin(TREE) & (sub["chm_2023"] >= h)
            mp = sub[f"map_h{h}"].astype(int) == 1
            e = {k: _est(sub, W, *v) for k, v in {
                "canopy_pct": (refc,), "map_pct": (mp,), "overall": (mp == refc,),
                "users_canopy": (mp & refc, mp), "producers_canopy": (mp & refc, refc),
                "users_noncanopy": (~mp & ~refc, ~mp), "producers_noncanopy": (~mp & ~refc, ~refc)}.items()}
            matrix = {f"{a}|{b}": _est(sub, W, (mp == (a == "map_canopy")) & (refc == (b == "ref_canopy")))[0]
                      for a in ("map_canopy", "map_noncanopy") for b in ("ref_canopy", "ref_noncanopy")}
            z = 1.96
            out["by_h"][str(h)] = {
                **{k: {"est": v[0], "ci95": z * v[1]} for k, v in e.items()},
                "canopy_acres": {"est": e["canopy_pct"][0] * area_m2 / acre, "ci95": z * e["canopy_pct"][1] * area_m2 / acre},
                "error_matrix_area_proportions": matrix}
        res["by_extent"][name] = out
    errs = df.assign(refc=df["label_2023"].isin(TREE) & (df["chm_2023"] >= h_list[1]),
                     mp=df[f"map_h{h_list[1]}"].astype(int) == 1)
    res["errors_by_label_and_stratum"] = errs[errs["refc"] != errs["mp"]].groupby(
        ["label_2023", "stratum", "mp"]).size().rename("n").reset_index().to_dict("records")
    (cfg["_paths"]["accuracy"] / "results.json").write_text(json.dumps(res, indent=2, default=str))
    return res
