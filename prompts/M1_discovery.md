# M1: Discovery

**Purpose:** list every 3DEP lidar work unit and tile that covers Oahu, with authoritative project metadata.

## Inputs

- `config/oahu.yaml`: `aoi.bbox`, `sources.*`, `datasets` (pinned work units).

## Tasks

1. Run `python -m oahu_lidar.cli discover`. It:
   - pages through the TNM Access API (`datasets=Lidar Point Cloud (LPC)`, AOI bbox, 1,000 per page)
     until `total` is reached, and parses project and work unit from each download URL;
   - joins work units to the USGS Work Unit Extent Spatial Metadata (WESM) CSV for collection dates,
     quality level, specification, horizontal and vertical CRS, geoid and the USGS LPC acceptance category;
   - lists the Entwine Point Tile (EPT) datasets on AWS whose boundaries intersect the AOI.
2. Compare discovered work units to the pinned `datasets`. If there is a new one, stop and report it:
   it may be a newer or better collection. Add it to the config only with the user's agreement.
3. Check that the TNM item count equals the number of unique tiles read (logged as a warning otherwise).
4. Note non-3DEP lidar that also covers Oahu (for example NOAA Digital Coast topobathymetric or USACE
   coastal collections) in a short list with links, without downloading. These may matter for
   shoreline or change work but are outside this pipeline unless the user adds them.

## Outputs (in `$OAHU_LIDAR_ROOT/metadata/`)

- `tnm_tiles.parquet`: one row per tile (URL, work unit, size, lon/lat bbox, publication date, metadata URL).
- `wesm_workunits.csv`: full WESM rows for the work units found.
- `ept_resources.csv`: intersecting EPT datasets and point counts.
- `discovery_summary.csv`: per work unit tile count, GB, WESM dates, QL, CRS, acceptance category.
- `manifest_discover.json`.

## Acceptance criteria

- Every work unit in `discovery_summary.csv` has a WESM row (no blank `ql` or `collect_start`).
- Every pinned dataset has a matching EPT name in `ept_resources.csv`, or the gap is reported.

## Failure handling

- TNM API errors or timeouts: retry; the API is occasionally slow. Do not reduce the page size below 100.
- WESM schema changes: print the header and update `discover.py` column names; do not guess.
