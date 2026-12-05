"""Paged reads from ArcGIS REST feature services."""
import json
import logging
from urllib.parse import urlencode

import geopandas as gpd
import pandas as pd

from ..acquire import _get, _session

log = logging.getLogger(__name__)


def layer_info(url, sess=None):
    sess = sess or _session()
    return _get(sess, f"{url}?f=json", 60).json()


def count(url, where="1=1", sess=None):
    sess = sess or _session()
    return _get(sess, f"{url}/query?{urlencode({'where': where, 'returnCountOnly': 'true', 'f': 'json'})}", 60).json()["count"]


def fetch(url, where="1=1", fields="*", geometry=True, out_sr=None, page=None, sess=None):
    """Return every record of a layer as a GeoDataFrame (or DataFrame when geometry=False)."""
    sess = sess or _session()
    info = layer_info(url, sess)
    page = page or min(info.get("maxRecordCount", 1000), 2000)
    oid = info.get("objectIdField") or next(f["name"] for f in info["fields"] if f["type"] == "esriFieldTypeOID")
    expected = count(url, where, sess)
    frames, offset = [], 0
    while offset < expected:
        q = {"where": where, "outFields": fields, "returnGeometry": str(geometry).lower(),
             "orderByFields": oid, "resultOffset": offset, "resultRecordCount": page,
             "f": "geojson" if geometry else "json"}
        if geometry and out_sr:
            q["outSR"] = out_sr
        r = _get(sess, f"{url}/query?{urlencode(q)}", 180)
        if geometry:
            gj = r.json()
            if not gj.get("features"):
                break
            frames.append(gpd.GeoDataFrame.from_features(gj["features"], crs=f"EPSG:{out_sr or 4326}"))
        else:
            js = r.json()
            if "error" in js:
                raise RuntimeError(json.dumps(js["error"]))
            if not js.get("features"):
                break
            frames.append(pd.DataFrame([f["attributes"] for f in js["features"]]))
        offset += len(frames[-1])
    out = pd.concat(frames, ignore_index=True) if frames else pd.DataFrame()
    if geometry:
        out = gpd.GeoDataFrame(out, geometry="geometry", crs=f"EPSG:{out_sr or 4326}")
    if len(out) != expected:
        raise RuntimeError(f"{url}: fetched {len(out)} of {expected} records")
    log.info("%s: %d records", url.rsplit('/services/', 1)[-1], len(out))
    return out
