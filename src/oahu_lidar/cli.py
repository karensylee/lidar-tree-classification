"""python -m oahu_lidar.cli {discover,acquire,inventory,ept,qc,checkpoint,phase-a,gate,canopy-gate} [--config PATH]"""
import argparse
import json
import logging
import sys

import pandas as pd

from . import acquire, checkpoint, config, discover, qc


def main(argv=None):
    ap = argparse.ArgumentParser(prog="oahu_lidar")
    ap.add_argument("step", choices=["discover", "acquire", "inventory", "ept", "qc", "checkpoint", "phase-a", "gate", "canopy-gate"])
    ap.add_argument("--config", default="config/oahu.yaml")
    ap.add_argument("--workers", type=int, default=None, help="processes for qc")
    args = ap.parse_args(argv)
    if args.step == "canopy-gate":
        ok, info = checkpoint.canopy_gate_open(args.config if args.config != "config/oahu.yaml" else "config/canopy.yaml")
        print(info if ok else f"CANOPY GATE CLOSED: {info}")
        return 0 if ok else 2
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    cfg = config.load(args.config)
    meta = cfg["_paths"]["meta"]
    steps = ["discover", "inventory", "ept", "acquire", "qc", "checkpoint"] if args.step == "phase-a" else [args.step]

    for step in steps:
        if step == "discover":
            r = discover.run(cfg)
            print(r["summary"].to_string(index=False))
        elif step == "acquire":
            sel = acquire.select_tiles(cfg, pd.read_parquet(meta / "tnm_tiles.parquet"))
            sel.to_parquet(meta / "selected_tiles.parquet")
            print(f"{len(sel)} tiles, {sel['size_bytes'].sum() / 1e9:.1f} GB selected (scope={cfg['acquire']['scope']})")
            d = acquire.download(cfg, sel)
            print(d["status"].str.split(":").str[0].value_counts().to_string())
        elif step == "inventory":
            if cfg["acquire"]["inventory"] != "none":
                inv = acquire.inventory(cfg, pd.read_parquet(meta / "tnm_tiles.parquet"))
                print(inv.groupby(["workunit", "source"])["point_count"].agg(["count", "sum"]).to_string())
        elif step == "ept":
            if cfg["acquire"]["ept_preview"]["enabled"]:
                print(json.dumps(acquire.ept_preview(cfg), indent=2))
        elif step == "qc":
            df = qc.run(cfg, pd.read_parquet(meta / "downloads.parquet"), workers=args.workers)
            print(f"tile qc rows: {len(df)}, errors: {df['error'].notna().sum() if 'error' in df else 0}")
        elif step == "checkpoint":
            r = checkpoint.run(cfg)
            print("\n".join(r["findings"]))
            print(f"report: {cfg['_paths']['report'] / 'CHECKPOINT.md'}")
        elif step == "gate":
            ok, info = checkpoint.gate_open(cfg)
            print(info if ok else f"GATE CLOSED: {info}")
            return 0 if ok else 2
        config.write_manifest(cfg, step)
    return 0


if __name__ == "__main__":
    sys.exit(main())
