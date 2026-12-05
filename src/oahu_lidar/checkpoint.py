"""Gate G1: assemble the post-download data assessment and stop for a human decision."""
import json
from datetime import date
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import matplotlib.dates as mdates
import yaml
from .qc import gps_to_dates
from pyproj import Transformer


GPS_EPOCH_NUM = mdates.date2num(np.datetime64("1980-01-06"))
HAWAII_VERTICAL_WARN = {"5703": "NAVD88 height (EPSG:5703) is not defined in Hawaii; confirm the true vertical "
                                "datum (local MSL / GEOID12B) before mixing with other elevation data."}
ASPRS = {0: "never classified", 1: "unclassified", 2: "ground", 3: "low veg", 4: "medium veg", 5: "high veg",
         6: "building", 7: "low noise", 9: "water", 10: "rail", 11: "road", 17: "bridge deck", 18: "high noise",
         20: "ignored ground", 21: "snow", 22: "temporal exclusion"}

def class_label(code, las_version):
    if las_version and las_version < "1.4" and code >= 13:
        return f"{code} user-defined (LAS {las_version})"
    return f"{code} {ASPRS.get(code, 'reserved')}"


# Heuristic bands on canopy first-return density (pts/m^2). Revisit in docs/TECHNIQUES.md section 4.
DENSITY_BANDS = [
    (0, 2, "Area-based only: grid metrics (height percentiles, cover) + plot/label regression. No reliable ITD."),
    (2, 8, "CHM-based ITD (local maxima + watershed/Dalponte). Semantic: feature-based RF/GBM, or a model "
           "pretrained on denser ALS (Myria3D/FRACTAL, ~40 pts/m^2) after fine-tuning."),
    (8, 30, "CHM ITD + point-based segmentation (Li 2012); deep semantic segmentation (KPConv, PTv3, RandLA-Net) "
            "with fine-tuning; test SegmentAnyTree on a held-out block before committing."),
    (30, 1e9, "Point-based deep instance segmentation (SegmentAnyTree, ForAINet, ForestFormer3D) is realistic; "
              "keep CHM ITD as a baseline."),
]


def _md(df, floatfmt="{:.2f}"):
    cols = list(df.columns)
    out = ["| " + " | ".join(map(str, cols)) + " |", "|" + "---|" * len(cols)]
    for r in df.itertuples(index=False):
        out.append("| " + " | ".join(floatfmt.format(v) if isinstance(v, float) else str(v) for v in r) + " |")
    return "\n".join(out)


def _band(d):
    for lo, hi, text in DENSITY_BANDS:
        if lo <= d < hi:
            return f"{lo}-{hi if hi < 1e9 else '+'} pts/m^2: {text}"
    return "n/a"


def run(cfg):
    p = cfg["_paths"]
    meta, qcdir, rep = p["meta"], p["qc"], p["report"]
    figs = rep / "figures"
    figs.mkdir(exist_ok=True)
    summary = pd.read_csv(meta / "discovery_summary.csv", dtype={"horiz_crs": str, "vert_crs": str})
    tiles = pd.read_parquet(meta / "tnm_tiles.parquet")
    hdr = pd.read_parquet(meta / "tile_inventory.parquet") if (meta / "tile_inventory.parquet").exists() else None
    ts = pd.read_parquet(qcdir / "tile_stats.parquet") if (qcdir / "tile_stats.parquet").exists() else None
    hist = np.load(qcdir / "histograms.npz") if (qcdir / "histograms.npz").exists() else None
    ept_meta = json.loads((meta / "ept_preview.json").read_text()) if (meta / "ept_preview.json").exists() else {}
    delivered = (json.loads((meta / "delivered_headers.json").read_text())
                 if (meta / "delivered_headers.json").exists() else {})
    findings, per_wu = [], {}

    for wu in summary["workunit"]:
        row = summary[summary["workunit"] == wu].iloc[0]
        info = {"project": row["project"], "tiles": int(row["tiles"]), "size_gb": round(float(row["gb"]), 1),
                "wesm_collect": f"{row['collect_start']} to {row['collect_end']}", "ql": row["ql"],
                "spec": row["spec"], "horiz_crs": row["horiz_crs"], "vert_crs": row["vert_crs"],
                "geoid": row["geoid"], "lpc_category": f"{row['lpc_category']} ({row['lpc_reason']})"}
        dh = delivered.get(wu, {})
        las_version = dh.get("version")
        if las_version:
            info |= {"delivered_las_version": las_version, "delivered_point_format": dh.get("point_format"),
                     "delivered_gps_time_type": dh.get("gps_time_type")}
        if str(row["vert_crs"]) in HAWAII_VERTICAL_WARN:
            findings.append(f"`{wu}`: {HAWAII_VERTICAL_WARN[str(row['vert_crs'])]}")

        if hdr is not None and "point_count" in hdr:
            h = hdr[(hdr["workunit"] == wu) & hdr["point_count"].notna()]
            info |= {"inventory_source": ",".join(sorted(h["source"].dropna().unique())),
                     "inventory_tiles": len(h),
                     "inventory_missing": int((hdr["workunit"] == wu).sum() - len(h)),
                     "points_total": int(h["point_count"].sum()),
                     "inventory_crs": h["crs"].value_counts().head(2).to_dict(),
                     "tile_density_all_median": round(float(h["density_all_tile"].median()), 2),
                     "tile_density_all_p10_p90": [round(float(h["density_all_tile"].quantile(q)), 2) for q in (.1, .9)],
                     "z_range_m_incl_noise": [round(float(h["minz"].min()), 1), round(float(h["maxz"].max()), 1)]}
            for col in ("version", "point_format", "gps_time_type"):
                if col in h and h[col].notna().any():
                    info[f"header_{col}"] = h[col].dropna().astype(str).value_counts().to_dict()

        if ts is not None and "points" in ts:
            t = ts[(ts["workunit"] == wu) & ts["points"].notna()]
            if len(t):
                classes = {}
                for cc in t["class_counts"]:
                    for k, v in json.loads(cc).items():
                        classes[int(k)] = classes.get(int(k), 0) + v
                total = sum(classes.values())
                dates = sorted({d for ds in t["dates"] for d in json.loads(ds)})
                w = t["land_area_m2"]
                info |= {
                    "qc_tiles": len(t),
                    "qc_tile_errors": int((ts["workunit"] == wu).sum() - len(t)),
                    "pulse_density_median_of_tiles": round(float(t["pulse_density_p50"].median()), 2),
                    "pulse_density_area_weighted_mean": round(float(np.average(t["pulse_density_mean"], weights=w)), 2),
                    "pulse_density_p05_of_tiles": round(float(t["pulse_density_p05"].median()), 2),
                    "point_density_median": round(float(t["point_density_p50"].median()), 2),
                    "ground_density_median": round(float(t["ground_density_p50"].median()), 2),
                    "ground_void_frac_mean": round(float(np.average(t["ground_void_frac"], weights=w)), 3),
                    "multi_return_frac": round(float(t["multi_return_frac"].mean()), 3),
                    "max_returns": int(t["max_returns"].max()),
                    "flightlines_per_tile_median": float(t["flightlines"].median()),
                    "scan_angle_p95": round(float(t["scan_angle_p95"].median()), 1),
                    "intensity_max": int(t["intensity_max"].max()),
                    "withheld_points": int(t["withheld"].sum()),
                    "overlap_points": int(t["overlap"].sum()),
                    "classes": {class_label(k, las_version): round(v / total, 4) for k, v in sorted(classes.items())},
                    "acquisition_dates": dates if len(dates) <= 40 else dates[:20] + ["..."] + dates[-20:],
                    "acquisition_span": f"{dates[0]} to {dates[-1]} ({len(dates)} flight days)" if dates else
                    "not derivable from points (GPS week time); use WESM window",
                }
                for q in cfg["qc"]["ql_thresholds"]:
                    info[f"frac_cells_ge_{q}"] = round(float(np.average(t[f"frac_cells_ge_{q}"], weights=w)), 3)
                if "canopy_cover" in t:
                    info |= {
                        "canopy_cover_mean": round(float(np.average(t["canopy_cover"].fillna(0), weights=w)), 3),
                        "chm_p95_median": round(float(t["chm_p95"].median()), 1),
                        "canopy_first_density_median": round(float(t["canopy_first_density_median"].median()), 2),
                        "canopy_points_per_m2_median": round(float(t["canopy_all_points_per_m2"].median()), 2),
                    }
                    info["model_band"] = _band(info["canopy_first_density_median"])
                if las_version and las_version < "1.4" and any(c >= 13 for c in classes):
                    findings.append(f"`{wu}`: delivered as LAS {las_version}; class codes 13+ "
                                    f"({sorted(c for c in classes if c >= 13)}) are project-specific. Read the "
                                    "project report/metadata for their meaning before using them.")
                user_codes = las_version and las_version < "1.4" and any(c >= 13 for c in classes)
                if not any(c in classes for c in (3, 4, 5)):
                    findings.append(f"`{wu}`: no standard vegetation classes (3/4/5) in delivered data"
                                    + ("; check whether the project-specific codes encode vegetation."
                                       if user_codes else "; vegetation must be classified in M6."))
                if 6 not in classes:
                    findings.append(f"`{wu}`: no building class (6); urban canopy separation needs a building model.")
                ql = str(row["ql"]).replace(" ", "")
                thr = cfg["qc"]["ql_thresholds"].get(ql)
                if thr and info["pulse_density_median_of_tiles"] < thr:
                    findings.append(f"`{wu}`: median pulse density {info['pulse_density_median_of_tiles']} < "
                                    f"{ql} threshold {thr} pts/m^2.")
                if len(dates) > 1:
                    findings.append(f"`{wu}`: flown on {len(dates)} days ({dates[0]} to {dates[-1]}); expect "
                                    "seasonal/phenology differences across tiles.")
        if wu in ept_meta and Path(ept_meta[wu]["path"]).exists():
            d = np.load(ept_meta[wu]["path"])
            if "gps_time" in d and len(d["gps_time"]):
                dates = gps_to_dates(d["gps_time"], "STANDARD")
                info |= {"ept_preview_points": int(len(d["gps_time"])),
                         "ept_island_flight_days": len(dates),
                         "ept_island_date_span": f"{dates[0]} to {dates[-1]}" if dates else None,
                         "ept_island_months": sorted({x[:7] for x in dates})}
        per_wu[wu] = info

    years = {wu: v["wesm_collect"][:4] for wu, v in per_wu.items()}
    if len(set(years.values())) > 1:
        findings.append("Collections span " + ", ".join(f"{k}: {v}" for k, v in years.items()) +
                        ". Multi-temporal change analysis is possible only after co-registration and datum checks.")

    _plots(cfg, tiles, hdr, ts, hist, ept_meta, figs, delivered)
    result = {"generated": date.today().isoformat(), "workunits": per_wu, "findings": findings,
              "density_bands": [b[:3] for b in DENSITY_BANDS]}
    (rep / "checkpoint.json").write_text(json.dumps(result, indent=2, default=str))
    (rep / "CHECKPOINT.md").write_text(_render(result, cfg))
    return result


def _plots(cfg, tiles, hdr, ts, hist, ept_meta, figs, delivered):
    if hdr is not None and "density_all_tile" in hdr:
        m = tiles.merge(hdr[["url", "density_all_tile"]], on="url")
        fig, axes = plt.subplots(1, m["workunit"].nunique(), figsize=(7 * m["workunit"].nunique(), 5), squeeze=False)
        for ax, (wu, g) in zip(axes[0], m.groupby("workunit")):
            sc = ax.scatter((g.minx + g.maxx) / 2, (g.miny + g.maxy) / 2, c=g.density_all_tile.clip(0, 60),
                            s=4, cmap="viridis")
            ax.set_title(f"{wu}: all returns / tile area (pts/m^2)")
            ax.set_aspect("equal")
            fig.colorbar(sc, ax=ax)
        fig.tight_layout(); fig.savefig(figs / "header_density_map.png", dpi=130); plt.close(fig)

    if hist is not None:
        for kind, xlabel in (("density", "first-return density per cell (pts/m^2)"), ("chm", "canopy height (m)")):
            keys = [k for k in hist.files if k.startswith(kind + "__")]
            if not keys:
                continue
            bins = hist[f"{kind}_bins"]
            fig, ax = plt.subplots(figsize=(8, 4))
            for k in keys:
                c = hist[k].astype(float)
                if c.sum():
                    ax.step(bins[:-1], c / c.sum(), where="post", label=k.split("__", 1)[1])
            ax.set_xlabel(xlabel); ax.set_ylabel("fraction of cells"); ax.legend()
            fig.tight_layout(); fig.savefig(figs / f"{kind}_histogram.png", dpi=130); plt.close(fig)

    for wu, e in ept_meta.items():
        d = np.load(e["path"])
        if "gps_time" not in d or len(d["x"]) == 0:
            continue
        rng = np.random.default_rng(0)
        i = rng.choice(len(d["x"]), size=min(300_000, len(d["x"])), replace=False)
        lon, lat = Transformer.from_crs(f"EPSG:{int(d['srs'])}", "EPSG:4326", always_xy=True).transform(
            d["x"][i], d["y"][i])
        gps = d["gps_time"][i]
        secs = np.where(gps > 1e9, gps, gps + 1e9)
        fig, axes = plt.subplots(1, 2, figsize=(15, 5.5))
        sc = axes[0].scatter(lon, lat, c=GPS_EPOCH_NUM + secs / 86400, s=0.2, cmap="turbo")
        axes[0].set_aspect("equal")
        axes[0].set_title(f"{wu}: acquisition date (EPT preview)")
        cb = fig.colorbar(sc, ax=axes[0])
        cb.ax.yaxis.set_major_formatter(mdates.DateFormatter("%Y-%m-%d"))
        cls, cnt = np.unique(d["classification"], return_counts=True)
        ver = delivered.get(wu, {}).get("version")
        axes[1].bar([class_label(int(c), ver) for c in cls], cnt / cnt.sum())
        axes[1].tick_params(axis="x", rotation=60)
        axes[1].set_title("class shares in EPT preview\n(coarse octree levels over-represent isolated points such "
                          "as noise;\nuse tile QC for class shares)", fontsize=9)
        fig.tight_layout(); fig.savefig(figs / f"ept_preview_{wu}.png", dpi=130); plt.close(fig)


def _render(res, cfg):
    lines = [f"# Checkpoint G1: Oahu 3DEP lidar data assessment", "",
             f"Generated {res['generated']} from `{Path(cfg['_config_path']).name}` "
             f"(acquire.scope = `{cfg['acquire']['scope']}`).", "",
             "**STOP.** Phase B (classification) is blocked until `config/decision.yaml` exists with "
             "`approved: true`. Fill it from `config/decision.template.yaml` using the evidence below.", "",
             "## Key findings", ""]
    lines += [f"- {f}" for f in res["findings"]] or ["- none flagged automatically"]
    for wu, info in res["workunits"].items():
        lines += ["", f"## Work unit `{wu}`", ""]
        flat = [(k, json.dumps(v) if isinstance(v, (dict, list)) else v) for k, v in info.items()]
        lines.append(_md(pd.DataFrame(flat, columns=["metric", "value"])))
    lines += ["", "## Model-suitability bands (heuristic, canopy first-return density)", ""]
    lines += [f"- {lo}-{hi if hi < 1e9 else '+'} pts/m^2: {t}" for lo, hi, t in res["density_bands"]]
    lines += ["", "## Figures", ""]
    lines += [f"![{f.stem}](figures/{f.name})" for f in sorted((Path(cfg['_paths']['report']) / 'figures').glob('*.png'))]
    lines += ["", "## Decisions required (record in config/decision.yaml)", "",
              "1. Primary dataset(s) and whether the historical collection is used (change analysis or ignored).",
              "2. Classification targets: semantic classes, individual trees, species/functional groups.",
              "3. Reference/label sources selected from docs/LABELED_DATA.md (licence and positional accuracy checked).",
              "4. Model track per target (rule-based, feature ML, deep learning, pretrained + fine-tune).",
              "5. Processing extent (study blocks vs island) and storage plan for the full download.", ""]
    return "\n".join(lines)


def gate_open(cfg):
    path = Path(cfg["_config_path"]).parent.parent / cfg["gate"]["decision_file"]
    if not path.exists():
        return False, f"{path} missing: complete Checkpoint G1 first."
    d = yaml.safe_load(path.read_text()) or {}
    if not d.get("approved"):
        return False, f"{path} exists but approved is not true."
    return True, d


def canopy_gate_open(config_path):
    cfg_path = Path(config_path)
    gate = yaml.safe_load(cfg_path.read_text())["gate"]
    path = cfg_path.parent.parent / gate["decision_file"]
    if not path.exists():
        return False, f"{path} missing: complete Checkpoint C-G (prompts/canopy/C4) first."
    d = yaml.safe_load(path.read_text()) or {}
    if not d.get("approved"):
        return False, f"{path} exists but approved is not true."
    if d.get("h_min") is None:
        return False, f"{path} is approved but h_min is not set."
    return True, d
