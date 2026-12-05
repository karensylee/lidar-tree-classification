"""C1: reconstruct the 2010 and 2013 UVM canopy baseline from the City's published layers.

Findings that shape this module (verified 2026-12-04):
- The 2013 tables (TC_ID up to 167,118) do not join correctly to the hub's 2013 "Parcels with TC_ID"
  layer, whose TC_ID runs 1-127,234: only 6.6% of those joins agree on area within 5%.
- The 2010 parcel layers keep the original TC_ID: 99.3% of joins with the 2013 tables agree on area
  within 5%. 2013 values are therefore attached to 2010 geometry, keeping area-verified matches only.
- 2010 area fields are square feet (TC_Land_A / polygon area = 10.77); 2013 table areas are m2.
"""
import json
import logging

import geopandas as gpd
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import shapely
from pyproj import Transformer

from . import arcgis
from .settings import ACRE_M2, WORK_EPSG

log = logging.getLogger(__name__)
NATIVE_EPSG = 26904  # NAD83 / UTM 4N, requested from the hub for every layer
FT2_TO_M2 = 0.09290304
AREA_MATCH_TOL = 0.05
ID_COLS = ["OBJECTID", "TYPE", "TMK", "TAXPIN", "TMK8NUM", "TMK9NUM"]


def _url(cfg, rel):
    return f"{cfg['baseline']['hub']}/{rel}"


def fetch(cfg):
    out = cfg["_paths"]["baseline"]
    b = cfg["baseline"]
    layer13 = arcgis.fetch(_url(cfg, b["layers_2013"]["parcels"]), out_sr=NATIVE_EPSG)
    layer13.to_parquet(out / "layer2013_parcels.parquet")
    tc = arcgis.fetch(_url(cfg, b["layers_2013"]["canopy_table"]), geometry=False)
    lc = arcgis.fetch(_url(cfg, b["layers_2013"]["landcover_table"]), geometry=False)
    tables = tc.drop(columns=ID_COLS).merge(lc.drop(columns=ID_COLS), on="TC_ID", how="outer", validate="1:1")
    tables.to_parquet(out / "tables2013.parquet")
    p10 = arcgis.fetch(_url(cfg, b["layers_2010"]["existing"]), out_sr=NATIVE_EPSG)
    p10.to_parquet(out / "layer2010_existing.parquet")
    slud = arcgis.fetch(_url(cfg, b["urban_zone_layer"]), out_sr=NATIVE_EPSG)
    slud.to_parquet(out / "state_land_use.parquet")
    return {"layer2013_parcels": len(layer13), "tables2013": len(tables), "layer2010_existing": len(p10),
            "state_land_use": len(slud)}


def _match(geoms, tables, key="TC_ID"):
    m = geoms[[key, "geometry"]].merge(tables, on=key, how="inner")
    ratio = m["Total_A"] / m.geometry.area
    return m, ratio


def join_2013(cfg):
    """2013 table values on area-verified parcel geometry; returns the joined frame and match stats."""
    out = cfg["_paths"]["baseline"]
    tables = pd.read_parquet(out / "tables2013.parquet")
    layer13 = gpd.read_parquet(out / "layer2013_parcels.parquet")
    p10 = gpd.read_parquet(out / "layer2010_existing.parquet")
    stats = {}
    for name, g in [("layer2013", layer13), ("layer2010", p10)]:
        m, r = _match(g, tables)
        ok = (r - 1).abs() <= AREA_MATCH_TOL
        stats[name] = {"joined": int(len(m)), "area_verified": int(ok.sum()), "share_verified": float(ok.mean())}
    m, r = _match(p10, tables)
    m = m[(r - 1).abs() <= AREA_MATCH_TOL].copy()
    m = gpd.GeoDataFrame(m, geometry="geometry", crs=p10.crs)
    m.to_parquet(out / "uvm2013_parcels.parquet")
    stats["table_rows"] = int(len(tables))
    stats["table_rows_with_verified_geometry"] = int(len(m))
    stats["verified_share_of_table_area"] = float(m["Total_A"].sum() / tables["Total_A"].sum())
    return m, tables, stats


def _closing(geoms, dist):
    grown = shapely.union_all(shapely.buffer(np.asarray(geoms), dist / 2, quad_segs=2))
    return shapely.buffer(grown, -dist / 2, quad_segs=2)


def _area_ac(geom):
    return float(shapely.area(geom)) / ACRE_M2


def boundaries(cfg, refresh=False):
    """S10/S13 (parcel union closed over road rights-of-way, clipped to land), U10/U13, land, urban."""
    out, bdir = cfg["_paths"]["baseline"], cfg["_paths"]["boundaries"]
    names = ["S13", "U13", "S10", "U10", "oahu_land", "state_urban_district"]
    if not refresh and all((bdir / f"{n}.gpkg").exists() for n in names):
        return {n: gpd.read_file(bdir / f"{n}.gpkg").to_crs(NATIVE_EPSG).geometry.iloc[0] for n in names}
    fill = cfg["baseline"]["row_fill_m"]
    slud = gpd.read_parquet(out / "state_land_use.parquet")
    land = shapely.union_all(slud.geometry.values)
    urban = shapely.union_all(slud.loc[slud["lud_code"] == 1].geometry.values)
    geoms = {"oahu_land": land, "state_urban_district": urban}
    for yy, f in [("13", "layer2013_parcels.parquet"), ("10", "layer2010_existing.parquet")]:
        parcels = gpd.read_parquet(out / f)
        s = shapely.intersection(_closing(parcels.geometry.values, fill), land)
        geoms[f"S{yy}"], geoms[f"U{yy}"] = s, shapely.intersection(s, urban)
    for n, g in geoms.items():
        src = (f"reconstructed from UVM 20{n[1:]} parcels, closing {fill} m, clipped to State Land Use districts"
               if n[0] in "SU" and n[1:].isdigit() else "State Land Use Districts (Honolulu open data)")
        gpd.GeoDataFrame({"name": [n], "source": [src], "area_ac": [_area_ac(g)]}, geometry=[g],
                         crs=f"EPSG:{NATIVE_EPSG}").to_crs(WORK_EPSG).to_file(bdir / f"{n}.gpkg", driver="GPKG")
    return geoms


def _within_share(parcels, zone, cols):
    """Area-weighted sums of cols for the part of each parcel inside zone (uniform cover assumed)."""
    pa = parcels[cols + ["geometry"]].copy()
    pa["_area"] = pa.area
    ov = gpd.overlay(pa, gpd.GeoDataFrame(geometry=[zone], crs=pa.crs), how="intersection", keep_geom_type=True)
    frac = (ov.area / ov["_area"]).clip(0, 1)
    return {c: float((ov[c] * frac).sum()) for c in cols}


def reconstruct(cfg, refresh=False):
    out = cfg["_paths"]["baseline"]
    rep = cfg["baseline"]["reported"]
    tol = cfg["baseline"]["urban_area_tolerance"]
    p13, tables, jstats = join_2013(cfg)
    g = boundaries(cfg, refresh)
    res = {"join_2013": jstats}

    tot, can, wat = (float(tables[c].sum()) for c in ["Total_A", "Can_A", "Water_A"])
    res["y2013_table_all_rows"] = {"rows": int(len(tables)), "total_ac": tot / ACRE_M2, "canopy_ac": can / ACRE_M2,
                                   "water_ac": wat / ACRE_M2, "land_ac": (tot - wat) / ACRE_M2,
                                   "canopy_pct_of_land": 100 * can / (tot - wat)}
    p10 = gpd.read_parquet(out / "layer2010_existing.parquet")
    p10 = p10.dropna(subset=["TC_E_A"]).copy()
    p10["can_m2"], p10["land_m2"] = p10["TC_E_A"] * FT2_TO_M2, p10["TC_Land_A"] * FT2_TO_M2
    res["y2010_layer_all"] = {"parcels": int(len(p10)), "units": "ft2 converted to m2",
                              "ft2_check_median_TC_Land_A_over_geom_area": float((p10["TC_Land_A"] / p10.area).median()),
                              "canopy_ac": float(p10["can_m2"].sum()) / ACRE_M2, "land_ac": float(p10["land_m2"].sum()) / ACRE_M2,
                              "canopy_pct_of_land": 100 * float(p10["can_m2"].sum() / p10["land_m2"].sum())}
    for n in ["oahu_land", "state_urban_district", "S13", "U13", "S10", "U10"]:
        res[f"{n}_ac"] = _area_ac(g[n])

    p13["land_m2"] = p13["Total_A"] - p13["Water_A"]
    for year, parcels, can_col, key, ukey in [("2013", p13, "Can_A", "y2013_urban", "U13"),
                                              ("2010", p10, "can_m2", "y2010_urban", "U10")]:
        sums = _within_share(parcels, g["state_urban_district"], [can_col, "land_m2"])
        r = rep[key]
        implied = r["canopy_ac"] / (r["pct"] / 100)
        lo, hi = r["canopy_ac"] / ((r["pct"] + 0.5) / 100), r["canopy_ac"] / ((r["pct"] - 0.5) / 100)
        u = res[f"{ukey}_ac"]
        res[f"urban_check_{year}"] = {
            "reported_canopy_ac": r["canopy_ac"], "reported_pct": r["pct"], "implied_land_ac": implied,
            "implied_land_range_ac": [lo, hi], "reconstructed_U_ac": u, "U_vs_implied": u / implied - 1,
            "U_area_pass": bool(abs(u / implied - 1) <= tol),
            "parcel_canopy_pct_in_urban": 100 * sums[can_col] / sums["land_m2"],
            "parcel_land_in_urban_ac": sums["land_m2"] / ACRE_M2,
            "note": "parcel figures cover parcels only (no road rights-of-way) and, for 2013, area-verified joins only",
        }
    r = rep["y2013_study"]
    res["study_check_2013"] = {
        "reported_canopy_ac": r["canopy_ac"], "reported_pct": r["pct"],
        "implied_land_ac": r["canopy_ac"] / (r["pct"] / 100),
        "implied_land_range_ac": [r["canopy_ac"] / ((r["pct"] + 0.5) / 100), r["canopy_ac"] / ((r["pct"] - 0.5) / 100)],
        "reconstructed_S13_ac": res["S13_ac"],
        "table_canopy_ac": res["y2013_table_all_rows"]["canopy_ac"],
        "canopy_outside_parcels_ac": r["canopy_ac"] - res["y2013_table_all_rows"]["canopy_ac"],
    }
    t = Transformer.from_crs(f"EPSG:{NATIVE_EPSG}", f"EPSG:{WORK_EPSG}", always_xy=True)
    res["crs_note"] = {"native": f"EPSG:{NATIVE_EPSG}", "work": f"EPSG:{WORK_EPSG}", "transformation": t.description}
    (out / "totals.json").write_text(json.dumps(res, indent=2))
    _figure(cfg, p13, g)
    return res


def _figure(cfg, p13, g):
    figdir = cfg["_paths"]["report"] / "figures"
    figdir.mkdir(parents=True, exist_ok=True)
    crs = f"EPSG:{NATIVE_EPSG}"
    fig, ax = plt.subplots(figsize=(11, 6.5))
    gpd.GeoSeries([g["oahu_land"]], crs=crs).plot(ax=ax, color="#eeeeee", edgecolor="none")
    p = p13.assign(pct=100 * p13["Can_A"] / p13["land_m2"].where(p13["land_m2"] > 0))
    p.plot(ax=ax, column="pct", cmap="Greens", vmin=0, vmax=80, linewidth=0, legend=True,
           legend_kwds={"label": "2013 canopy, % of parcel land (UVM)", "shrink": 0.6})
    gpd.GeoSeries([g["S13"]], crs=crs).boundary.plot(ax=ax, color="black", linewidth=0.6)
    gpd.GeoSeries([g["U13"]], crs=crs).boundary.plot(ax=ax, color="#d62728", linewidth=0.5)
    ax.set_title("UVM 2013 parcel canopy (area-verified joins); reconstructed S13 (black) and U13 (red)")
    ax.set_axis_off()
    fig.tight_layout()
    fig.savefig(figdir / "c1_baseline_map.png", dpi=150)
    plt.close(fig)
