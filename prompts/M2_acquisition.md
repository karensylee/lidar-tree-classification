# M2: Acquisition

**Purpose:** get enough of the data, the right way, to measure it island-wide and in detail, without
downloading 532 GB before anyone has decided it is worth it.

## Three acquisition tiers

| Tier | What | Source | Cost | Used for |
|---|---|---|---|---|
| 1. Inventory | Point count, area, CRS, z range for **every** tile | USGS `.vpc` STAC index on S3 (falls back to LAS header range-reads) | Seconds, about 35 MB | Island-wide density map, gaps, totals |
| 2. EPT preview | Coarse, spatially even subsample of the whole island | EPT octree nodes down to the shallowest depth that reaches `acquire.ept_preview.target_points` | Minutes, tens of MB | Island-wide acquisition-date map |
| 3. LAZ tiles | Full-resolution original tiles | `rockyweb.usgs.gov` (rate-limited) | ~93 MB per 2023 tile | Detailed QC (M3) and, after G1, processing |

Use the original LAZ, not EPT, for analysis: LAZ keeps the native CRS (EPSG:6634) and every
attribute as delivered; EPT is reprojected to EPSG:3857.

## Inputs

- `metadata/tnm_tiles.parquet` from M1; `config/oahu.yaml` `acquire.*`.

## Tasks

1. `python -m oahu_lidar.cli inventory` (tier 1).
2. `python -m oahu_lidar.cli ept` (tier 2). Raise `target_points` if the date map in M3 looks patchy.
3. `python -m oahu_lidar.cli acquire` (tier 3). Source (`acquire.source`):
   - `ept` (default): each tile is rebuilt at full resolution from EPT on S3 and written back in its
     native CRS as LAS 1.4. Tested identical to the original LAZ in point count, bounds, classes,
     withheld flags and GPS times (method in `docs/TECHNIQUES.md` section 1).
   - `laz`: the original delivered files from rockyweb. Measured at about 120 KB/s per connection
     on 2026-12-04, with HTTP 429 above a few parallel connections.

   Scopes (`acquire.scope`):
   - `sample` (default): a stratified spatial sample. The AOI bbox is divided into a `grid` of cells
     (12 x 8 by default) and one random tile (fixed `seed`) is taken from each cell that has tiles,
     separately per work unit. This covers coast to ridge, windward and leeward, urban and forest.
     With the defaults this is 59 tiles (5.1 GB) from 2023 and 60 tiles (3.1 GB) from 2013.
   - `aoi`: every tile intersecting `aoi_boxes` (lon/lat), for named study areas.
   - `island`: every tile. Do this only after G1, to a Cloud Storage bucket, or stream it in M5
     (download, process, keep derived products, delete the LAZ).
4. Downloads are resumable: a `.part` file is continued with an HTTP Range request, the size is checked
   against the TNM size, and the file is renamed only when complete. HTTP 429/503 responses honour
   `Retry-After` and back off exponentially.
5. Report failures (status `error: ...` in `downloads.parquet`) and re-run until none remain or the
   remaining ones are explained.

## Settings that matter

| Key | Default | Reason |
|---|---|---|
| `acquire.workers` | 3 | rockyweb throttles parallel downloads with HTTP 429 |
| `acquire.retries` | 8 | Throttling waits can be long; this keeps a tile in play for several minutes |
| `acquire.sample.grid` | [12, 8] | About 6 km cells over the AOI bbox; about 60 of them contain tiles |
| `acquire.ept_preview.target_points` | 3,000,000 | Picked per dataset, because the octrees differ: over Oahu, depth 5 holds 1.0 M points in the 2023 EPT but 47.7 M in the 2013 EPT |

## Outputs

- `metadata/tile_inventory.parquet`, `metadata/ept_preview.json`, `ept_preview/*.npz`
- `raw/<workunit>/*.laz`, `metadata/selected_tiles.parquet`, `metadata/downloads.parquet`
- `manifest_inventory.json`, `manifest_ept.json`, `manifest_acquire.json`

## Acceptance criteria

- Inventory covers 100% of discovered tiles (or missing tiles are listed).
- Every selected tile is downloaded with the expected byte size.
- The sample includes tiles from each work unit and from every occupied grid cell.
