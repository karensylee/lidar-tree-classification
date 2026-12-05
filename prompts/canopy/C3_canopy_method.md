# C3: Canopy mapping method (per tile)

**Purpose:** one function, `canopy_tile(tile, cfg)`, that turns a buffered lidar tile plus NAIP into a
canopy map with the evidence behind every pixel. Settings and reasons are in `config/canopy.yaml`
`method.*`.

## Inputs

- A 2023 (or 2013, for C4) tile streamed through `ept_tile()` with a `data.tile_buffer_m` buffer.
- NAIP window for the tile, the building, elevated-structure and water masks from C2.

## Steps

1. **Points.** Drop noise (classes 7 and 18) and withheld points. Keep overlap points: they add
   density and the canopy surface is a maximum, so duplicates do no harm.

2. **Height above ground (HAG).**
   - Build a TIN of delivered ground (class 2) and interpolate a height for every point.
   - Check the ground: where ground density is below `method.min_ground_per_m2` across 10 m cells,
     flag the cells (`flag_sparse_ground`). Under dense forest or on steep slopes HAG is less
     reliable, and C6 checks those strata.
   - For 2013 tiles, use the same steps on that delivery's ground classes. Its LAS 1.2 project codes
     17 and 18 behave as overlap copies of classes 1 and 2 (measured: class 18 sits at ground level,
     class 17 above it), so ground is classes 2 and 18 (`config/canopy.yaml` `epochs`).

3. **Canopy height model (CHM)** at `method.cell_m` (0.5 m), built from first returns.
   - Primary: highest point in each cell, with empty cells filled by a 3 × 3 max then linear
     interpolation, limited to 1 m gaps.
   - Pit-free variant (Khosravipour et al. 2014) for crown-level work; `method.chm` selects which
     one feeds canopy.
   - The ORNL comparison in this repository showed why a first-return TIN alone is not used: it dips
     into gaps and shrinks crown edges.
   - Clamp HAG to [0, `method.max_hag_m`] (60 m). Higher values are noise; log their count.

4. **Vegetation evidence**, per 0.5 m cell:
   - `ndvi`: from NAIP, bilinear to the 0.5 m grid.
   - `multi`: share of first returns in the 1 m neighbourhood whose pulse has more than one return.
     Roofs and pavement are near zero; crowns are high.
   - `scatter`: eigenvalue scattering, λ3/λ1, of points above `h_min` in a 1 m column. Leaves are
     scattered; roofs, walls and rails are planar or linear.
   - `roof`: inside a CCH footprint, or a lidar-detected roof (a planar segment of 10 m² or more with
     at least 95% single returns and NDVI below threshold).

5. **Decision rule** (canopy = 1 when all hold):
   - `chm >= h_min`;
   - vegetation evidence:
     - `ndvi >= method.ndvi_min`, or
     - (`multi >= method.multi_min` and `scatter >= method.scatter_min`).
     The second route covers trees removed or planted between the NAIP date and the lidar date, and
     NAIP cloud or shadow. Lidar decides whether something tall is there; either source can confirm
     that it is vegetation;
   - not on an elevated structure, unless the vegetation evidence passes both routes;
   - inside a footprint or detected roof only when both routes pass and the point heights sit at
     least `method.above_roof_m` above the roof surface. This keeps trees overhanging roofs and
     rejects rooftop structures.

   Keep the rule simple and readable. If C4 shows systematic errors, replace it with a LightGBM
   pixel classifier trained on the C4 interpretation points using the same evidence layers, and
   document the switch.

6. **Cleanup.**
   - Morphological opening with a 1-cell kernel.
   - Remove canopy objects smaller than `method.min_patch_m2` (2 m²), unless they are taller than
     5 m, which keeps small-crowned palms.
   - Fill holes smaller than `method.fill_hole_m2` (2 m²) inside crowns.

7. **Outputs per tile:**
   - Clip to the tile core (no buffer). Write Cloud Optimized GeoTIFFs in EPSG:6634:
     - `canopy` (uint8: 0 no, 1 yes, 255 nodata);
     - `chm` (0.1 m units, uint16);
     - `evidence` (bit flags: ndvi pass, structure pass, roof, elevated, sparse ground, NAIP cloud);
     - `hag_nodata`.
   - Aggregate canopy to 1 m by majority for comparison with 1 m products. Keep 0.5 m as the master.
   - Per-tile stats row: land cells, canopy cells at each candidate `h_min`, evidence counts, timing.
     Computing all candidate thresholds in one pass costs little, and C4 needs them.

## Tests (tests/test_canopy.py)

- Synthetic tile: a flat roof, a tree overhanging the roof, a pole, a hedge at 1.5 m and a crown at
  10 m. Check the expected canopy mask at `h_min` of 2 and 3 m.
- The decision rule truth table, NAIP nodata handling, and clipping to the tile core leaving no
  seams. Run neighbouring tiles and compare the overlap.

## Acceptance criteria

- `canopy_tile()` is deterministic. Rerunning a tile gives identical rasters.
- Mosaic of 4 neighbouring tiles shows no seam (difference along shared edges is 0).
- Runtime and memory per tile logged; one tile fits comfortably in Colab High-RAM.
