"""Tile selection, resumable LAZ download, header range-scan and EPT coarse preview."""
import io
import json
import logging
import struct
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

import laspy
import numpy as np
import pandas as pd
import requests
from pyproj import CRS, Transformer
from tqdm.auto import tqdm

log = logging.getLogger(__name__)
_HIERARCHY = {}
DIMS = ["intensity", "return_number", "number_of_returns", "classification", "gps_time",
        "point_source_id"]


def _session(pool=64):
    s = requests.Session()
    s.headers["User-Agent"] = "oahu-lidar-pipeline"
    adapter = requests.adapters.HTTPAdapter(pool_connections=pool, pool_maxsize=pool)
    s.mount("https://", adapter)
    s.mount("http://", adapter)
    return s


def _get(sess, url, timeout, retries=6):
    for attempt in range(1, retries + 1):
        try:
            r = sess.get(url, timeout=timeout)
            if r.status_code in (429, 500, 502, 503, 504):
                raise requests.HTTPError(f"{r.status_code} for {url}", response=r)
            r.raise_for_status()
            return r
        except (requests.ConnectionError, requests.Timeout, requests.HTTPError) as exc:
            status = getattr(getattr(exc, "response", None), "status_code", None)
            if attempt == retries or (status is not None and status < 500 and status != 429):
                raise
            time.sleep(min(60, 2 ** attempt))


def select_tiles(cfg, tiles):
    a = cfg["acquire"]
    tiles = tiles[tiles["workunit"].isin([d["workunit"] for d in cfg["datasets"]])].copy()
    tiles["cx"] = (tiles["minx"] + tiles["maxx"]) / 2
    tiles["cy"] = (tiles["miny"] + tiles["maxy"]) / 2
    if a["scope"] == "island":
        return tiles
    if a["scope"] == "aoi":
        keep = np.zeros(len(tiles), bool)
        for w, s, e, n in a["aoi_boxes"]:
            keep |= ((tiles["maxx"] > w) & (tiles["minx"] < e) & (tiles["maxy"] > s) & (tiles["miny"] < n)).to_numpy()
        return tiles[keep]
    if a["scope"] != "sample":
        raise ValueError(f"unknown acquire.scope {a['scope']!r}")
    w, s, e, n = cfg["aoi"]["bbox"]
    cols, rows = a["sample"]["grid"]
    tiles["cell"] = (
        np.clip(((tiles["cy"] - s) / (n - s) * rows).astype(int), 0, rows - 1) * cols
        + np.clip(((tiles["cx"] - w) / (e - w) * cols).astype(int), 0, cols - 1)
    )
    return (
        tiles.groupby(["workunit", "cell"], group_keys=False)
        .sample(n=1, random_state=a["sample"]["seed"])
        .reset_index(drop=True)
    )


def _download(sess, url, dest, size, retries, timeout):
    if dest.exists() and (not size or dest.stat().st_size == size):
        return dest, "cached"
    tmp = dest.with_suffix(dest.suffix + ".part")
    for attempt in range(1, retries + 1):
        try:
            have = tmp.stat().st_size if tmp.exists() else 0
            headers = {"Range": f"bytes={have}-"} if have else {}
            with sess.get(url, headers=headers, stream=True, timeout=timeout) as r:
                if r.status_code == 416:
                    break
                if r.status_code in (429, 503):
                    wait = float(r.headers.get("Retry-After", min(300, 15 * 2 ** attempt)))
                    log.info("%s throttled (%s); sleeping %.0fs", url, r.status_code, wait)
                    time.sleep(wait)
                    continue
                r.raise_for_status()
                mode = "ab" if have and r.status_code == 206 else "wb"
                with open(tmp, mode) as f:
                    for chunk in r.iter_content(1 << 20):
                        f.write(chunk)
            if size and tmp.stat().st_size != size:
                raise IOError(f"size {tmp.stat().st_size} != expected {size}")
            tmp.rename(dest)
            return dest, "downloaded"
        except Exception as exc:
            log.warning("%s attempt %d/%d: %s", url, attempt, retries, exc)
            time.sleep(min(60, 2 ** attempt))
    raise RuntimeError(f"failed after {retries} attempts: {url}")


def download(cfg, selected):
    a, raw = cfg["acquire"], cfg["_paths"]["raw"]
    sess, results = _session(), []
    if a["source"] == "ept":
        inv = pd.read_parquet(cfg["_paths"]["meta"] / "tile_inventory.parquet")
        if "nminx" not in inv:
            raise RuntimeError("acquire.source=ept needs the VPC inventory (native tile bounds); run `inventory` "
                               "first or set acquire.source=laz")
        selected = selected.merge(inv[["url", "nminx", "nminy", "nmaxx", "nmaxy", "native_epsg"]], on="url")
        ept_name = {d["workunit"]: d["ept"] for d in cfg["datasets"]}
        ept_info = {wu: _get(sess, f"{cfg['sources']['ept_base']}/{e}/ept.json", a["timeout_s"]).json()
                    for wu, e in ept_name.items()}
    workers = a["workers"] if a["source"] == "laz" else a["ept_workers"]
    with ThreadPoolExecutor(workers) as ex:
        futs = {}
        for t in selected.itertuples():
            d = raw / t.workunit
            d.mkdir(parents=True, exist_ok=True)
            if a["source"] == "ept":
                base = f"{cfg['sources']['ept_base']}/{ept_name[t.workunit]}"
                job = ex.submit(ept_tile, sess, base, ept_info[t.workunit], (t.nminx, t.nminy, t.nmaxx, t.nmaxy),
                                int(t.native_epsg), d / t.file, a["timeout_s"], a["ept_node_workers"])
            else:
                job = ex.submit(_download, sess, t.url, d / t.file, t.size_bytes, a["retries"], a["timeout_s"])
            futs[job] = t
        for fut in tqdm(as_completed(futs), total=len(futs), desc="download"):
            t = futs[fut]
            try:
                path, status = fut.result()
                results.append({"url": t.url, "workunit": t.workunit, "path": str(path), "status": status})
            except Exception as exc:
                results.append({"url": t.url, "workunit": t.workunit, "path": None, "status": f"error: {exc}"})
    df = pd.DataFrame(results)
    df.to_parquet(cfg["_paths"]["meta"] / "downloads.parquet")
    return df


def _header_from_url(sess, url, nbytes, timeout):
    r = sess.get(url, headers={"Range": f"bytes=0-{nbytes - 1}"}, timeout=timeout)
    r.raise_for_status()
    buf = r.content
    offset = struct.unpack_from("<I", buf, 96)[0]
    if offset > len(buf):
        r = sess.get(url, headers={"Range": f"bytes=0-{offset - 1}"}, timeout=timeout)
        r.raise_for_status()
        buf = r.content
    return laspy.LasHeader.read_from(io.BytesIO(buf))


def header_row(h):
    crs = None
    try:
        c = h.parse_crs()
        crs = c.to_string() if c else None
    except Exception:
        pass
    area = float((h.maxs[0] - h.mins[0]) * (h.maxs[1] - h.mins[1]))
    by_ret = list(map(int, h.number_of_points_by_return))
    return {
        "source": "header",
        "version": str(h.version),
        "point_format": h.point_format.id,
        "point_count": int(h.point_count),
        "first_returns": by_ret[0] if by_ret else None,
        "points_by_return": json.dumps(by_ret),
        "gps_time_type": h.global_encoding.gps_time_type.name,
        "creation_date": str(h.creation_date) if h.creation_date else None,
        "crs": crs,
        "minx": h.mins[0], "miny": h.mins[1], "minz": h.mins[2],
        "maxx": h.maxs[0], "maxy": h.maxs[1], "maxz": h.maxs[2],
        "tile_area_m2": area,
        "density_all_tile": h.point_count / area if area else None,
        "density_first_tile": by_ret[0] / area if area and by_ret else None,
        "system_id": h.system_identifier,
        "software": h.generating_software,
    }


def scan_headers(cfg, tiles):
    """Range-read LAS headers. rockyweb throttles (HTTP 429), so keep concurrency low."""
    a, sess = cfg["acquire"], _session()

    def one(t):
        for attempt in range(1, a["retries"] + 1):
            try:
                return {"url": t.url, "workunit": t.workunit,
                        **header_row(_header_from_url(sess, t.url, a["header_bytes"], a["timeout_s"]))}
            except requests.HTTPError as exc:
                if exc.response is not None and exc.response.status_code in (429, 503):
                    time.sleep(min(300, 15 * 2 ** attempt))
                    continue
                return {"url": t.url, "workunit": t.workunit, "error": str(exc)}
            except Exception as exc:
                return {"url": t.url, "workunit": t.workunit, "error": str(exc)}
        return {"url": t.url, "workunit": t.workunit, "error": "throttled"}

    with ThreadPoolExecutor(min(4, a["workers"])) as ex:
        return pd.DataFrame(list(tqdm(ex.map(one, tiles.itertuples()), total=len(tiles), desc="headers")))


def _horizontal_epsg(wkt):
    crs = CRS.from_wkt(wkt)
    for c in crs.sub_crs_list or [crs]:
        if c.is_projected or c.is_geographic:
            return c.to_epsg()
    return None


def _polygon_area(ring):
    x, y = np.asarray([p[0] for p in ring]), np.asarray([p[1] for p in ring])
    return float(abs(np.dot(x, np.roll(y, 1)) - np.dot(y, np.roll(x, 1))) / 2)


def vpc_inventory(cfg, tiles, workunit):
    """Per-tile point counts from the USGS virtual point cloud (STAC) index on S3; no rate limit."""
    project = tiles.loc[tiles["workunit"] == workunit, "project"].iloc[0]
    url = f"{cfg['sources']['lpc_s3']}/{project}/{workunit}/{workunit}.vpc"
    r = requests.get(url, timeout=cfg["acquire"]["timeout_s"])
    if r.status_code == 404:
        return None
    r.raise_for_status()
    rows, epsg = [], None
    for f in r.json()["features"]:
        p = f["properties"]
        if epsg is None and p.get("proj:wkt2"):
            epsg = _horizontal_epsg(p["proj:wkt2"])
        area = _polygon_area(p["proj:geometry"]["coordinates"][0])
        bb = p["proj:bbox"]
        rows.append({
            "file": f["assets"]["data"]["href"].rsplit("/", 1)[-1],
            "source": "vpc",
            "point_count": p["pc:count"],
            "tile_area_m2": area,
            "density_all_tile": p["pc:count"] / area if area else None,
            "nminx": bb[0], "nminy": bb[1], "nmaxx": bb[3], "nmaxy": bb[4], "minz": bb[2], "maxz": bb[5],
            "crs": CRS.from_wkt(p["proj:wkt2"]).name if p.get("proj:wkt2") else None,
            "vpc_datetime": p.get("datetime"),
        })
    df = pd.DataFrame(rows)
    df["native_epsg"] = epsg
    sub = tiles[tiles["workunit"] == workunit][["url", "workunit", "file"]]
    return sub.merge(df, on="file", how="left").drop(columns="file")


def delivered_headers(cfg, tiles):
    """One original LAZ header per work unit: LAS version and point format as delivered (EPT tiles are rewritten)."""
    a, sess, out = cfg["acquire"], _session(4), {}
    for wu, g in tiles.groupby("workunit"):
        for attempt in range(1, a["retries"] + 1):
            try:
                h = _header_from_url(sess, g["url"].iloc[0], a["header_bytes"], a["timeout_s"])
                row = header_row(h)
                out[wu] = {"tile": g["file"].iloc[0], **{k: row[k] for k in
                           ("version", "point_format", "gps_time_type", "crs", "system_id", "software")}}
                break
            except Exception as exc:
                if attempt == a["retries"]:
                    out[wu] = {"error": str(exc)}
                time.sleep(min(120, 10 * attempt))
    (cfg["_paths"]["meta"] / "delivered_headers.json").write_text(json.dumps(out, indent=2, default=str))
    return out


def inventory(cfg, tiles):
    tiles = tiles[tiles["workunit"].isin([d["workunit"] for d in cfg["datasets"]])]
    delivered_headers(cfg, tiles)
    mode, parts = cfg["acquire"]["inventory"], []
    for wu in tiles["workunit"].unique():
        df = vpc_inventory(cfg, tiles, wu) if mode in ("vpc", "auto") else None
        if df is None and mode in ("headers", "auto"):
            log.info("%s: no VPC index, falling back to header range-scan", wu)
            df = scan_headers(cfg, tiles[tiles["workunit"] == wu])
        if df is not None:
            parts.append(df)
    df = pd.concat(parts, ignore_index=True) if parts else pd.DataFrame()
    df.to_parquet(cfg["_paths"]["meta"] / "tile_inventory.parquet")
    return df


def _ept_nodes(sess, base, key, bounds, aoi, max_depth, timeout):
    """Yield (key, count) for every node with depth <= max_depth whose cube intersects aoi."""
    url = f"{base}/ept-hierarchy/{key}.json"
    if url not in _HIERARCHY:
        _HIERARCHY[url] = _get(sess, url, timeout).json()
    pending = list(_HIERARCHY[url].items())
    for k, count in pending:
        d, x, y, _ = map(int, k.split("-"))
        if d > max_depth:
            continue
        size = (bounds[3] - bounds[0]) / 2 ** d
        nx0, ny0 = bounds[0] + x * size, bounds[1] + y * size
        if nx0 > aoi[2] or nx0 + size < aoi[0] or ny0 > aoi[3] or ny0 + size < aoi[1]:
            continue
        if count == -1:
            yield from _ept_nodes(sess, base, k, bounds, aoi, max_depth, timeout)
        elif count > 0:
            yield k, count


def _ept_fetch(sess, base, key, timeout):
    return laspy.read(io.BytesIO(_get(sess, f"{base}/ept-data/{key}.laz", timeout).content))


def ept_points(sess, base, info, bounds, epsg, timeout, node_workers=16):
    """All EPT points inside bounds (given in EPSG:epsg), back in that CRS, as a dict of arrays."""
    src = f"EPSG:{info['srs']['horizontal']}"
    to_ept = Transformer.from_crs(f"EPSG:{epsg}", src, always_xy=True)
    to_native = Transformer.from_crs(src, f"EPSG:{epsg}", always_xy=True)
    aoi = to_ept.transform_bounds(*bounds, densify_pts=21)
    nodes = list(_ept_nodes(sess, base, "0-0-0-0", info["bounds"], aoi, 64, timeout))
    tol = 0.005  # half the 1 cm coordinate scale: recovers edge points lost to reprojection rounding
    cols = {}

    def fetch(key):
        return _ept_fetch(sess, base, key, timeout)

    with ThreadPoolExecutor(node_workers) as ex:
        node_las = list(ex.map(fetch, [k for k, _ in nodes]))
    for las in node_las:
        x, y = to_native.transform(np.asarray(las.x), np.asarray(las.y))
        x, y = np.round(x, 2), np.round(y, 2)
        keep = ((x >= bounds[0] - tol) & (x <= bounds[2] + tol) & (y >= bounds[1] - tol) & (y <= bounds[3] + tol))
        if not keep.any():
            continue
        names = set(las.point_format.dimension_names)
        flags = np.asarray(las["ClassFlags"]) if "ClassFlags" in names else np.zeros(len(las.x), np.uint8)
        part = {
            "x": x[keep], "y": y[keep], "z": np.asarray(las.z)[keep],
            "intensity": np.asarray(las.intensity)[keep],
            "return_number": np.asarray(las.return_number)[keep],
            "number_of_returns": np.asarray(las.number_of_returns)[keep],
            "classification": np.asarray(las.classification)[keep],
            "withheld": (((flags & 4) > 0) | np.asarray(las.withheld, bool))[keep],
            "overlap": ((flags & 8) > 0)[keep],
            "synthetic": np.asarray(las.synthetic, bool)[keep],
            "key_point": np.asarray(las.key_point, bool)[keep],
            "scan_angle": (np.asarray(las.scan_angle_rank, np.float64) / 0.006).astype(np.int16)[keep],
            "user_data": np.asarray(las.user_data)[keep],
            "point_source_id": np.asarray(las.point_source_id)[keep],
            "gps_time": np.asarray(las.gps_time)[keep],
            "scan_direction_flag": np.asarray(las.scan_direction_flag)[keep],
            "edge_of_flight_line": np.asarray(las.edge_of_flight_line)[keep],
        }
        if "ScanChannel" in names:
            part["scanner_channel"] = np.asarray(las["ScanChannel"])[keep]
        for k, v in part.items():
            cols.setdefault(k, []).append(v)
    if not cols:
        raise RuntimeError(f"no EPT points inside {bounds}")
    cols = {k: np.concatenate(v) for k, v in cols.items()}
    return cols, len(nodes)


def ept_tile(sess, base, info, bounds, epsg, dest, timeout, node_workers=16):
    """Rebuild one delivered tile from EPT at full resolution, back in its native CRS, as LAS 1.4 PF6."""
    if dest.exists():
        return dest, "cached"
    cols, n_nodes = ept_points(sess, base, info, bounds, epsg, timeout, node_workers)
    hdr = laspy.LasHeader(point_format=6, version="1.4")
    hdr.scales = np.array([0.01, 0.01, 0.01])
    hdr.offsets = np.array([bounds[0], bounds[1], 0.0])
    hdr.add_crs(CRS.from_epsg(epsg))
    hdr.global_encoding.gps_time_type = laspy.header.GpsTimeType.STANDARD
    hdr.generating_software = "oahu_lidar ept_tile"
    out = laspy.LasData(hdr)
    for k, v in cols.items():
        out[k] = v
    tmp = dest.with_suffix(".part.laz")
    out.write(tmp)
    tmp.rename(dest)
    return dest, f"ept:{n_nodes} nodes"


def ept_preview(cfg):
    p, a = cfg["_paths"], cfg["acquire"]
    sess, out = _session(), {}
    w, s, e, n = cfg["aoi"]["bbox"]
    for ds in cfg["datasets"]:
        base = f"{cfg['sources']['ept_base']}/{ds['ept']}"
        info = _get(sess, f"{base}/ept.json", a["timeout_s"]).json()
        to_native = Transformer.from_crs("EPSG:4326", f"EPSG:{info['srs']['horizontal']}", always_xy=True)
        xs, ys = to_native.transform([w, e, e, w], [s, s, n, n])
        aoi = (min(xs), min(ys), max(xs), max(ys))
        ep = a["ept_preview"]
        for depth in range(ep["max_depth"] + 1):
            nodes = list(_ept_nodes(sess, base, "0-0-0-0", info["bounds"], aoi, depth, a["timeout_s"]))
            if sum(c for _, c in nodes) >= ep["target_points"]:
                break

        def fetch(node):
            las = _ept_fetch(sess, base, node[0], a["timeout_s"])
            x, y = np.asarray(las.x), np.asarray(las.y)
            keep = (x >= aoi[0]) & (x <= aoi[2]) & (y >= aoi[1]) & (y <= aoi[3])
            cols = {"x": x[keep], "y": y[keep], "z": np.asarray(las.z)[keep]}
            for d in DIMS:
                if d in las.point_format.dimension_names:
                    cols[d] = np.asarray(las[d])[keep]
            return cols

        parts = []
        with ThreadPoolExecutor(a["workers"]) as ex:
            for part in tqdm(ex.map(fetch, nodes), total=len(nodes), desc=f"ept {ds['ept']}"):
                parts.append(part)
        arrays = {k: np.concatenate([pt[k] for pt in parts]) for k in parts[0]} if parts else {}
        dest = p["ept"] / f"{ds['ept']}_d{depth}.npz"
        np.savez_compressed(dest, srs=info["srs"]["horizontal"], **arrays)
        out[ds["workunit"]] = {"path": str(dest), "depth": depth, "nodes": len(nodes),
                               "points": int(len(arrays.get("x", [])))}
    (p["meta"] / "ept_preview.json").write_text(json.dumps(out, indent=2))
    return out
