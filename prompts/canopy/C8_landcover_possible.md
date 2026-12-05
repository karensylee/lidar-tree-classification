# C8 (optional): Land cover and Possible Tree Canopy

**Purpose:** reproduce the second half of the UVM product, the 7-class land cover and the "Possible
Tree Canopy" split, which the City uses to target planting. Run only if the C4 decision says so.

## Classes (as in the 2013 Landcover Metrics table)

Tree canopy, grass/shrub, bare soil, water, buildings, roads/railroads, other paved.

- Possible Tree Canopy, vegetated = grass/shrub.
- Possible Tree Canopy, impervious = other paved.
- Not suitable = buildings and roads.
- Bare soil and water are reported but not counted as possible. Confirm this treatment against the
  2013 table: `TC_P_A` should equal `TC_Pv_A + TC_Pi_A`; check on the C1 tables before assuming.

## Method

1. Start from the C5 canopy layer, which takes precedence: canopy over anything is canopy.
2. **Buildings:** CCH footprints, updated with C3 lidar roofs; remove demolished footprints where
   the lidar shows no structure.
3. **Water:** C2 water mask plus lidar class 9.
4. **Roads and railroads:** City street centerlines buffered by the mapped pavement width, cut to
   pavement pixels. Rail includes the guideway footprint at ground level. If the City has
   edge-of-pavement polygons, use them instead.
5. **Remaining pixels:**
   - vegetation: NAIP NDVI ≥ `landcover.ndvi_veg` and HAG < `h_min` → grass/shrub;
   - bare soil: low NDVI, non-planar and rough, high red and brightness;
   - other paved: low NDVI, flat, smooth, lidar intensity in the pavement range.
   Tune on 300 or more C4-style development points. If rules confuse soil and pavement on the dry
   leeward side, train LightGBM on NAIP bands, NDVI, lidar intensity, roughness and HAG.
6. Accuracy: extend the C6 response design with the land cover class (already recorded as cover
   type) and report a 7-class error matrix for `U13`.

## Outputs

- `landcover/oahu_landcover_2023_05m.tif` (uint8, classes 1-7 as above), with a class table
- `TC_P*` fields added to the C7 City-schema tables; a 1,000 ft grid with the opportunity index
  (Possible minus Existing, as in the 2012 report)

## Acceptance criteria

- 7-class error matrix with area-adjusted accuracies.
- Possible canopy totals for `U13` and the comparison with 2013 (59% of the urban zone) reported
  with the same caveats as C7.
