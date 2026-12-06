# Replicating this work

Everything here uses public data and open-source code. This file lists the exact environment, data
versions, commands and decisions needed to reproduce each result, and where results are written.

## 1. Environment

| Item | Version used |
|---|---|
| Python | 3.11.15 |
| GDAL / PROJ (via rasterio / pyproj wheels) | 3.10.3 / 9.5.1 |
| numpy, scipy, pandas | 2.4.6, 1.17.1, 3.1.2 |
| geopandas, shapely, pyogrio, pyproj, rasterio | 1.2.1, 2.2.0, 0.13.0, 3.7.2, 1.4.4 |
| laspy, lazrs | 2.7.0, 0.8.2 |
| scikit-learn, lightgbm, matplotlib, pyarrow | 1.9.1, 4.7.0, 3.11.2, 26.0.1 |

```bash
git clone https://github.com/karensylee/lidar-tree-classification.git
cd lidar-tree-classification
python -m venv .venv && . .venv/bin/activate      # or: uv venv && uv pip install -e ".[canopy,dev]"
pip install -e ".[canopy,dev]"
pytest -q                                          # unit tests, including a synthetic canopy scene
export OAHU_LIDAR_ROOT=/path/with/50GB/free        # all downloaded and derived data go here, never into git
```

In Google Colab: `!git clone` the repository, `!pip install -e ".[canopy]"`, mount Drive, and set
`OAHU_LIDAR_ROOT` to a Drive folder. A CPU High-RAM runtime is enough; no GPU is used.

Every step writes `OAHU_LIDAR_ROOT/canopy/metadata/manifest_<step>.json` with the git commit, UTC
time, platform, package versions (including GDAL and PROJ) and the full configuration.

## 2. Data sources and versions

All inputs are read from public services at run time. Services change, so each step records record
counts and dates; compare yours with the values below.

| Input | Where | Checked on 2026-12-04 |
|---|---|---|
| UVM 2013 parcel canopy (`Parcels_with_TC_ID`, `Tree_Canopy_Metrics_Table`, `Landcover_MetricsTaxP`) | Honolulu open data, ArcGIS REST (`config/canopy.yaml` `baseline`) | 127,234 parcels; 127,216 rows in each table |
| UVM 2010 parcel canopy (`ExistingTree_Canopy`) | same | 126,137 parcels |
| State Land Use Districts | same (`Zoning_Reg/FeatureServer/5`; `lud_code` 1 Urban, 3 Agricultural, 4 Conservation) | 204 polygons; Urban 104,098 ac |
| Building Footprints (CCH) | same (`Structures_Facilities/FeatureServer/0`) | 239,588 polygons |
| 3DEP lidar 2023 (`HI_NOAAMauiOahu_2_B20`) | USGS EPT on AWS, `s3-us-west-2.amazonaws.com/usgs-lidar-public` | see `GOAL_PROMPT.md` |
| 3DEP lidar 2013 (`USGS_LPC_HI_Oahu_2012_LAS_2015`) | same | see `GOAL_PROMPT.md` |
| NAIP Hawaii 2021-2023, 0.6 m RGBN COGs | NOAA Digital Coast dataset 9668 (`HI_NAIP_2021_EPSG-26904.vrt`) | 78 Oahu quarter-quads, 2021-11-17 to 2023-01-19 |

### Coordinate frames

The work CRS is EPSG:6634 (NAD83(PA11) / UTM 4N), the native CRS of the 2023 lidar. The City
layers are fetched in EPSG:26904 (NAD83 / UTM 4N), NAIP is EPSG:26904, and the 2013 lidar is
EPSG:6333 (NAD83(2011) / UTM 4N).

- PROJ's default transformation between these frames is a zero-shift "ballpark" offset. The NADCON5
  Hawaii grids that would give real shifts are not downloaded by default.
- This pipeline therefore uses the coordinates of all three frames as given, and **measures** the
  actual offsets instead of assuming them. C4 measures NAIP against lidar intensity and 2013
  against 2023 lidar, by cross-correlation in every pilot block (`pilot/results.json`).
- If you enable PROJ network grids (`PROJ_NETWORK=ON`), results will differ by the NADCON5 shift.
  Keep the default to reproduce these numbers.

### 2013 lidar class codes

The 2013 delivery is LAS 1.2 with project-defined classes 17 and 18. Measured in Kaimukī:
- class 18 has a height above ground of −0.11 to 0.84 m (5th to 95th percentile), so it is ground;
- class 17 has a median of 8 m, so it is non-ground;
- flight line 1015 appears only in these two classes, so they look like the overlap copies of
  classes 2 and 1.

The pipeline treats 2 and 18 as ground and keeps 17 (`config/canopy.yaml` `epochs`).

## 3. Commands, in order

| Step | Command | Runtime (16-core WSL2, 23 GB RAM) | Outputs |
|---|---|---|---|
| C1 baseline | `python -m oahu_lidar.canopy.cli baseline` | about 35 min the first time (parcel union), then cached | `canopy/baseline/`, `canopy/boundaries/`, `reports/canopy/figures/c1_baseline_map.png` |
| C2 inputs | `python -m oahu_lidar.canopy.cli data` | a few minutes | `canopy/masks/buildings_cch.parquet`, `canopy/inputs/` |
| C4 pilot | `python -m oahu_lidar.canopy.cli pilot` | about 45 min for 16 blocks (100-230 s each) | `canopy/pilot/<block>/` rasters, figures, parcels, interpretation chips |
| C4 tables | `python -m oahu_lidar.canopy.cli checkpoint` | under 1 min | `reports/canopy_checkpoint/TABLES.md`, CSV, figures; `canopy/pilot/chips_all/` |
| C4 labels | open `tools/label_points.html` in a browser, pick `canopy/pilot/chips_all/`, label, export | people | `reports/canopy_checkpoint/labels/labels_<initials>.csv` |
| C4 accuracy | `python -m oahu_lidar.canopy.cli labels` | under 1 min | `reports/canopy_checkpoint/ACCURACY_TABLES.md`, `accuracy_pilot.json`, `points_labelled.csv` |
| Gate | `python -m oahu_lidar.canopy.cli gate` | instant | exit 0 only after `config/canopy_decision.yaml` is approved |

Steps are resumable: rerunning skips finished pilot blocks and existing downloads (`--refresh`
forces a new download).

- **Point cache.** `pilot.cache_points: true` keeps the fetched EPT points as `.npz` in
  `canopy/cache/`, about 1.7 GB per block for 2023 and 0.1 GB for 2013 (about 28 GB for 16 blocks).
  Delete it freely; it is rebuilt from AWS.
- **Viewer comparison.** The `checkpoint` step also reads the Hawaiʻi Tree Canopy Viewer's cached
  tiles (zoom 17, about 1.1 m) for each block (`src/oahu_lidar/canopy/viewer.py`). No raster
  download is offered for that layer.

## 4. Decisions a replicator must take or copy

- **Checkpoint C-G:** `h_min`, rule or LightGBM, extents, whether to run C8. They are recorded in
  `config/canopy_decision.yaml`, which is committed once approved. To reproduce the published numbers,
  use that file unchanged.
- **Interpretation labels** (C4 development points, C6 accuracy sample) are committed under
  `reports/canopy*/labels/`, so anyone can recompute the estimates without relabelling.
  - The C4 pilot labels were made by an AI interpreter (`labels_claude.csv`).
  - [`labels/PROTOCOL.md`](reports/canopy_checkpoint/labels/PROTOCOL.md) gives the rules and the
    human audit set.
  - A person's labels take precedence where both exist.
- **Random seeds:** pilot `seed: 7`, accuracy `seed: 20260101`. Do not change them to reproduce.

## 5. What is not in git

Point clouds, rasters and downloaded layers stay in `OAHU_LIDAR_ROOT`; all of them can be
regenerated with the commands above. Reports, small tables, figures and decisions are committed.
