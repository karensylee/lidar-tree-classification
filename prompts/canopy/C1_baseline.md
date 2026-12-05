# C1: Reconstruct the 2010 and 2013 baseline

**Purpose:** pin down exactly what the City's numbers measured (extent, denominator, definitions), so
the 2023 estimate answers the same question.

## Inputs

- `config/canopy.yaml` `baseline.*` (hub service URLs, report URLs).
- [`CANOPY_GOAL.md`](../../CANOPY_GOAL.md) section 2.

## Tasks

1. **Download the City's canopy layers** through the ArcGIS REST query API, paging with
   `resultOffset`. Read `maxRecordCount` from the layer and page by that amount. Save as GeoParquet in
   EPSG:6634 (NAD83(PA11) / UTM 4N), keeping the source CRS in metadata.
   - 2010: Existing Tree Canopy, Possible Tree Canopy, Impervious Surfaces (126,137 parcels each).
   - 2013: Parcels with TC_ID (127,234), Tree Canopy Metrics table and Landcover Metrics table
     (127,216 rows each).
   - Check the counts against `returnCountOnly`; report any parcel without a match.
   - **Verify every join by area** (table `Total_A` against polygon area, within 5%). As of
     2026-12-04 the 2013 parcel layer's `TC_ID` is renumbered: only 6.6% of joins agree. The 2010
     layer's `TC_ID` agrees for 99.3%, so 2013 values go on 2010 geometry, verified joins only.
     2010 area fields are in ft². See [`reports/canopy/BASELINE.md`](../../reports/canopy/BASELINE.md).

2. **Reproduce the published totals from the tables:**
   - 2013: total, canopy and water area. Expect 519.2 km², 119.4 km² and 10.7 km², so 23.5% canopy
     of parcel land.
   - 2010: the same from the 2010 parcel layers.
   - Compare with the reports: 2013 gives 31,168 ac (23%) for the study area and 15,239 ac (19%) for
     the urban zone; 2010 gives 15,274 ac (20%) for the urban zone.
   - Explain the gap, for example road rights-of-way missing from the parcels. Area units: confirm
     that `*_A` fields are m² by comparing with `Shape__Area` on a sample.

3. **Request the originals.** Draft (do not send) a short request to the City Department of Planning
   and Permitting / HoLIS, DLNR Kaulunani and UVM SAL for:
   - the 2010 and 2013 land cover rasters;
   - the study-area and urban-zone boundaries;
   - the inputs used: lidar, the 2013 imagery source, and any minimum height or minimum mapping unit.
   The user decides whether and to whom to send it.

4. **Reconstruct the boundaries if the originals are not available:**
   - `S13` = dissolved 2013 `TC_ID` parcels plus the road rights-of-way enclosed by them. Fill
     interior gaps up to `baseline.row_fill_m`, then check the result visually against Figure 1 of
     the 2013 report.
   - `U13` = `S13` ∩ State Land Use District "Urban" (current layer). Check State Land Use boundary
     amendments since 2013 and list any that change `U13` by more than 0.5%.
   - **Acceptance test:** the land area of `U13` must be within 3% of the area implied by the report,
     15,239 ac / 0.19, which is about 80,200 ac. Because the report rounds to whole percent, the
     implied range is 78,150 to 82,370 ac. If it fails, test the alternatives (zoning classes,
     2010-era State Land Use layer) and report which one fits.
   - Do the same for 2010 (urban zone land about 76,400 ac).

5. **Record what is still unknown.** List, as open items for the checkpoint: the canopy height
   threshold used by UVM, the 2013 imagery source, the minimum mapping unit, and the treatment of
   canopy over buildings and roads (UVM land cover gives canopy precedence; confirm in their
   rasters if obtained).

## Outputs

- `baseline/uvm2010_parcels.parquet`, `baseline/uvm2013_parcels.parquet` (joined), `baseline/totals.json`
- `boundaries/S13.gpkg`, `boundaries/U13.gpkg` (+ 2010 equivalents), with provenance fields
- `reports/canopy/BASELINE.md`: reproduced numbers, gaps explained, the open items, the draft data request

## Acceptance criteria

- Table totals reproduced; differences from the reports explained or listed as unexplained.
- `U13` passes the area test, or the failure and the best alternative are documented.
- No assumption about UVM's method is presented as fact unless a source says it.
