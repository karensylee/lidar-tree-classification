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

4. **Evidence layers**, per cell (implemented in `src/oahu_lidar/canopy/method.py`):
   - `cover[h]`: share of first returns at or above `h` in the 3 × 3 neighbourhood (first-return
     canopy cover). A highest-point CHM marks a cell tall if a single return is tall, so utility wires
     and roof edges look like canopy; they intercept few pulses and fail `cover >= cover_min` (0.5).
   - `ndvi`: from NAIP, bilinear to the grid, **after co-registration**. The NAIP offset against
     lidar first-return intensity (both near-infrared) is measured per block by cross-correlation and
     removed. Kakaʻako measured 0.78 m before and under 0.1 m after correction.
   - `dark`: NAIP mean RGB below `dark_rgb_max` (deep shadow from towers).
   - `multi`: share of first returns in the 3 × 3 neighbourhood whose pulse had more than one return.
     Roofs and pavement are near zero; crowns are high.
   - `spread`: largest within-cell vertical spread of returns 1 m or more above ground, over 3 × 3
     cells. A roof stays under 1 m: a 60° roof spans 0.87 m within a 0.5 m cell. This replaces the
     eigenvalue measure first planned because it is cheaper and transparent.
   - `structure` = `multi >= multi_min` and `spread >= spread_min`.
   - `roof`: CCH footprint, or a lidar roof (10 m² or more of cells 2 m or more above ground, under
     10% multi-return, under 0.3 m spread, not NDVI-vegetated). Both are grown by `roof_buffer_m`
     (1 m), so walls and eaves count as roof.

5. **Decision rule** (canopy at threshold `h` when all hold):
   - `chm >= h` and `cover[h] >= cover_min`;
   - vegetation evidence:
     - `ndvi >= ndvi_min`; or
     - `structure`, but only where NAIP cannot judge the cell (no imagery, or `dark`). Where NAIP is
       present and bright, a low NDVI overrules lidar structure. Without this rule, wires and roof
       edges passed on structure alone in Kakaʻako.
   - on or within `roof_buffer_m` of a roof: both NDVI and structure must pass. Lidar-only variants
     therefore map no canopy on roofs; this is consistent across the 2013 bridge variants.

   If C4 shows systematic errors, replace the rule with a LightGBM pixel classifier trained on the
   C4 interpretation points using the same evidence layers, and document the switch.

6. **Cleanup.**
   - Opening with a 4-connected 3 × 3 element.
   - Remove objects smaller than `min_patch_m2` (2 m²), unless taller than 5 m (small-crowned palms).
   - Remove **thin, elongated objects**: half-width (maximum distance to the edge) at most
     `thin_halfwidth_m` (1 m), and area more than `thin_elongation` (4) times a disc of that
     half-width. These are lines such as wires and edges; small round crowns are kept.
   - Fill holes smaller than `fill_hole_m2` (2 m²).

7. **Outputs per tile:**
   - Clip to the tile core (no buffer). Write Cloud Optimized GeoTIFFs in EPSG:6634:
     - `canopy` (uint8: 0 no, 1 yes, 255 nodata);
     - `chm` (0.1 m units, uint16);
     - `evidence` (bit flags: ndvi pass, structure pass, footprint, lidar roof, sparse ground, no
       imagery, water return, dark imagery; `method.EVIDENCE_BITS`);
     - `hag_nodata`.
   - Aggregate canopy to 1 m by majority for comparison with 1 m products. Keep 0.5 m as the master.
   - Per-tile stats row: land cells, canopy cells at each candidate `h_min`, evidence counts, timing.
     Computing all candidate thresholds in one pass costs little, and C4 needs them.

## Tests (tests/test_canopy.py)

- Synthetic tile: a flat roof, a tree overhanging the roof, a pole, a hedge at 1.5 m, a crown at
  10 m and two utility wires that 15% of pulses hit. Check the expected canopy mask at `h_min` of 2
  and 3 m, with and without imagery.
- The decision rule truth table, NAIP nodata handling, and clipping to the tile core leaving no
  seams. Run neighbouring tiles and compare the overlap.

## Acceptance criteria

- `canopy_tile()` is deterministic. Rerunning a tile gives identical rasters.
- Mosaic of 4 neighbouring tiles shows no seam (difference along shared edges is 0).
- Runtime and memory per tile logged; one tile fits comfortably in Colab High-RAM.
