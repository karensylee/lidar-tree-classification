# C2: Assemble the inputs

**Purpose:** have every input addressable and checked before mapping, without storing the full
island point cloud.

## Inputs

- `config/canopy.yaml` `data.*`; `config/oahu.yaml` (sources, datasets, EPT settings).
- `boundaries/S13.gpkg` from C1.

## Tasks

1. **Lidar tile lists.**
   - Run `python -m oahu_lidar.cli discover` and `inventory` (Phase A code) and select the 2023 tiles
     that intersect `S13` buffered by 30 m, then all Oahu tiles. Report tile counts, points and an
     estimate of the LAZ volume.
   - Do the same for 2013 tiles inside `S13`, which C4 and C7 use.
   - Do not download whole collections. C3 and C5 fetch one tile at a time through `ept_tile()`
     (tested identical to the original LAZ), with a `data.tile_buffer_m` buffer, and discard the
     points after rasterizing.

2. **NAIP 2021-2023 (NOAA Digital Coast 9668).**
   - Read the STAC item collection and the tile index; list the Oahu quarter-quads (78 in UTM zone
     4, names `m_21157*` / `m_21158*`).
   - Record acquisition dates per tile. Expect 2021-11 to 2023-01, mostly 2022-02 and 2022-12. Map
     them; C6 uses the dates per sample point.
   - Use the published `HI_NAIP_2021_EPSG-26904.vrt` remotely (`/vsicurl/`) or copy the Oahu
     GeoTIFFs to storage (about 30 GB). Check band order (R, G, B, NIR), bit depth (8-bit) and the
     CRS (NAD83 / UTM 4N, EPSG:26904).
   - Measure the NAIP to lidar horizontal offset on 30 or more road markings and roof corners.
     Accept up to 1 m RMSE; above that, co-register NAIP to the lidar intensity image with a
     per-tile shift.
   - Note cloud: NAIP allows up to 10% cloud per tile. Build a cloud and shadow mask: high blue,
     low NDVI, bright, inside a NAIP tile but not a lidar roof.

3. **Masks and ancillary layers** (all saved in EPSG:6634):
   - CCH Building Footprints (239,588). Record the source year field, if any, and the last edit date.
     Footprints miss buildings built after the source years, so C3 adds lidar-detected roofs.
   - Elevated rail guideway (Skyline) alignment and other elevated structures (H-1 viaducts, bridges)
     from City or State data or OpenStreetMap. These are tall, flat and non-vegetated, a known false
     canopy source.
   - Water: coastline, harbours, reservoirs and wide channels from the City hydrography layers, plus
     lidar class 9 (water) for 2023. Keep mangroves: water under canopy is canopy.
   - Optional global references for comparison only: Hawaiʻi Tree Canopy Viewer 1 m raster
     (download from the USFS page; record its metadata dates), Meta/WRI 1 m global canopy height.

4. **Reporting geographies** (current versions, plus the 2013 `TC_ID` parcels from C1):
   - State Land Use Districts, Zoning, Council Districts (current and, if available, the 2013 set);
   - Neighborhood Board areas, parks, watersheds;
   - Census tracts and block groups (2020) with ACS income and the urban heat layers used in the
     Tree Canopy Viewer;
   - Parcels - Tax (2020).
   - Record the service URL, query date and record count for each.

5. **Data inventory.** Write `inputs/INVENTORY.md`: every input with source, date range, CRS,
   resolution, licence and citation, record or tile count, and checks done.

## Outputs

- `inputs/tiles_2023.parquet`, `inputs/tiles_2013.parquet`
- `inputs/naip_oahu.parquet` (tile, date, URL) and `inputs/naip_oahu.vrt`, plus the co-registration table
- `masks/*.gpkg` (buildings, elevated structures, water) and `geo/*.gpkg` (reporting units)
- `inputs/INVENTORY.md`, `metadata/manifest_c2.json`

## Acceptance criteria

- Every `S13` tile has 2023 lidar and NAIP coverage, or the gaps are mapped and their area reported.
- NAIP to lidar offset measured and within tolerance (after correction if needed).
- Every reporting layer has a stated version date and count.
