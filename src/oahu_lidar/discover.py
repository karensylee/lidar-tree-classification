"""Find every 3DEP lidar work unit and tile covering the AOI, joined to WESM project metadata."""
import io
import logging

import pandas as pd
import requests

log = logging.getLogger(__name__)


def tnm_tiles(cfg, page=1000):
    src, (w, s, e, n) = cfg["sources"], cfg["aoi"]["bbox"]
    rows, offset, total = [], 0, None
    while total is None or offset < total:
        r = requests.get(
            src["tnm_api"],
            params={
                "datasets": src["tnm_dataset"],
                "bbox": f"{w},{s},{e},{n}",
                "max": page,
                "offset": offset,
                "outputFormat": "JSON",
            },
            timeout=120,
        )
        r.raise_for_status()
        d = r.json()
        total = d["total"]
        if not d["items"]:
            break
        for it in d["items"]:
            url = it["downloadLazURL"] or it["downloadURL"]
            parts = url.split("/Projects/")[1].split("/") if "/Projects/" in url else ["?", "?"]
            bb = it["boundingBox"]
            rows.append(
                {
                    "title": it["title"],
                    "project": parts[0],
                    "workunit": parts[1],
                    "url": url,
                    "meta_url": it.get("vendorMetaUrl"),
                    "size_bytes": it.get("sizeInBytes"),
                    "pub_date": it.get("publicationDate"),
                    "minx": bb["minX"], "miny": bb["minY"], "maxx": bb["maxX"], "maxy": bb["maxY"],
                }
            )
        offset += len(d["items"])
    df = pd.DataFrame(rows).drop_duplicates("url").reset_index(drop=True)
    if total is not None and len(df) != total:
        log.warning("TNM reported %s items but %s unique tiles were read", total, len(df))
    df["file"] = df["url"].str.rsplit("/", n=1).str[-1]
    return df


def wesm(cfg, workunits):
    r = requests.get(cfg["sources"]["wesm_csv"], timeout=120)
    r.raise_for_status()
    df = pd.read_csv(io.StringIO(r.text), dtype=str)
    return df[df["workunit"].isin(workunits)].reset_index(drop=True)


def ept_resources(cfg):
    r = requests.get(cfg["sources"]["ept_index"], timeout=120)
    r.raise_for_status()
    w, s, e, n = cfg["aoi"]["bbox"]
    out = []
    for f in r.json()["features"]:
        xs, ys = [], []

        def walk(c):
            if isinstance(c[0], (int, float)):
                xs.append(c[0]); ys.append(c[1])
            else:
                for i in c:
                    walk(i)

        walk(f["geometry"]["coordinates"])
        if min(xs) < e and max(xs) > w and min(ys) < n and max(ys) > s:
            p = f["properties"]
            out.append({"ept": p["name"], "ept_points": p["count"], "ept_url": p["url"]})
    return pd.DataFrame(out)


def run(cfg):
    meta = cfg["_paths"]["meta"]
    tiles = tnm_tiles(cfg)
    tiles.to_parquet(meta / "tnm_tiles.parquet")
    found = sorted(tiles["workunit"].unique())
    w = wesm(cfg, found)
    w.to_csv(meta / "wesm_workunits.csv", index=False)
    ept = ept_resources(cfg)
    ept.to_csv(meta / "ept_resources.csv", index=False)

    pinned = {d["workunit"] for d in cfg["datasets"]}
    new = set(found) - pinned
    if new:
        log.warning("Work units not pinned in config (review and add): %s", sorted(new))
    summary = (
        tiles.groupby(["project", "workunit"])
        .agg(tiles=("url", "size"), gb=("size_bytes", lambda s: s.sum() / 1e9))
        .reset_index()
        .merge(w[["workunit", "collect_start", "collect_end", "ql", "spec", "horiz_crs", "vert_crs",
                  "geoid", "lpc_category", "lpc_reason"]], on="workunit", how="left")
    )
    summary.to_csv(meta / "discovery_summary.csv", index=False)
    return {"summary": summary, "ept": ept, "unpinned": sorted(new)}
