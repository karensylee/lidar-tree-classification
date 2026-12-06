"""python -m oahu_lidar.canopy.cli {baseline,data,pilot,checkpoint,labels,gate,production,accuracy} [--config config/canopy.yaml]"""
import argparse
import json
import logging
import sys

from .. import checkpoint
from ..config import write_manifest
from . import settings


def main(argv=None):
    ap = argparse.ArgumentParser(prog="oahu_lidar.canopy")
    ap.add_argument("step", choices=["baseline", "data", "pilot", "checkpoint", "labels", "gate", "production", "accuracy"])
    ap.add_argument("--config", default="config/canopy.yaml")
    ap.add_argument("--refresh", action="store_true", help="re-download inputs that already exist")
    ap.add_argument("--extent", default="S13", choices=["S13", "OAHU"], help="production: area to map")
    ap.add_argument("--workers", type=int, help="production: parallel processes (default production.workers)")
    ap.add_argument("--limit", type=int, help="production: process at most this many tiles (testing)")
    ap.add_argument("--action", choices=["sample", "chips", "audit", "estimate"],
                    help="accuracy: draw the sample, make chips and sheets, build the audit set, or estimate")
    ap.add_argument("--skip-mosaic", action="store_true", help="production: tiles only, no mosaic or checks")
    args = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    if args.step == "gate":
        ok, info = checkpoint.canopy_gate_open(args.config)
        print(info if ok else f"CANOPY GATE CLOSED: {info}")
        return 0 if ok else 2
    cfg = settings.load(args.config)
    if args.step == "baseline":
        from . import baseline
        if args.refresh or not (cfg["_paths"]["baseline"] / "tables2013.parquet").exists():
            print(json.dumps(baseline.fetch(cfg), indent=2))
        res = baseline.reconstruct(cfg, refresh=args.refresh)
        print(json.dumps(res, indent=2))
    elif args.step == "data":
        from . import data
        print(json.dumps(data.run(cfg, refresh=args.refresh), indent=2, default=str))
    elif args.step == "pilot":
        from . import pilot
        print(json.dumps(pilot.run(cfg), indent=2, default=str))
    elif args.step == "checkpoint":
        from . import pilot
        if not (cfg["_paths"]["pilot"] / "viewer_parcels.parquet").exists() or args.refresh:
            pilot.viewer_compare(cfg)
        print(json.dumps(pilot.checkpoint_tables(cfg)["bridge"], indent=2, default=str))
    elif args.step == "production":
        from . import production
        res = production.run(cfg, args.extent, args.workers, args.limit)
        print(json.dumps(res, indent=2, default=str))
        if not args.skip_mosaic and not args.limit:
            print(json.dumps(production.mosaic(cfg, args.extent), indent=2))
            chk = production.checks(cfg, args.extent)
            print(json.dumps({k: chk[k] for k in ("tiles_ok", "tiles_missing", "missing_land_km2", "seams",
                                                   "reproducibility", "map_totals_unadjusted")}, indent=2, default=str))
    elif args.step == "accuracy":
        from . import accuracy
        if args.action == "sample":
            if (cfg["_paths"]["accuracy"] / "sample.gpkg").exists() and not args.refresh:
                raise SystemExit("sample.gpkg exists; the sample is drawn once (use --refresh only before labelling)")
            counts = accuracy.stratum_counts(cfg)
            design = accuracy.allocate(cfg, counts)
            accuracy.draw_sample(cfg, counts, design)
            print(json.dumps(design, indent=2))
        elif args.action == "chips":
            print(json.dumps({**accuracy.make_chips(cfg), **accuracy.sheets(cfg)}, indent=2))
        elif args.action == "audit":
            print(json.dumps(accuracy.audit_set(cfg), indent=2))
        elif args.action == "estimate":
            print(json.dumps(accuracy.estimate(cfg)["by_extent"], indent=2, default=str))
    elif args.step == "labels":
        from . import pilot
        print(json.dumps(pilot.accuracy_report(cfg)["by_threshold"], indent=2, default=str))
    write_manifest(cfg, f"canopy_{args.step}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
