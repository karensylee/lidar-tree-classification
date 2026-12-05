# C4: Pilot, 2013 method bridge, and Checkpoint C-G (hard stop)

**Purpose:** before spending compute on the island, show that the method works across Honolulu's
landscapes, measure how much of any difference from UVM 2013 comes from method rather than time,
and let a person fix `h_min` and the rules.

## Inputs

- C1 baseline and boundaries, C2 inputs, C3 `canopy_tile()`.
- `config/canopy.yaml` `pilot.*`.

## Tasks

1. **Pilot blocks.** Choose about 16 blocks of 1 km² inside `S13`, at least one per stratum in
   `pilot.strata`:
   - dense core: Kakaʻako, Mōʻiliʻili-McCully;
   - older residential: Kaimukī;
   - newer residential: Ewa, Hoʻopili;
   - valley forest: Mānoa, Kalihi;
   - dry leeward with haole koa and kiawe: Makakilo, Diamond Head slopes;
   - mangrove and wetland edge: Pearl Harbor, Heʻeia;
   - industrial and airport: Māpunapuna;
   - the rail guideway corridor: Waipahu, Pearl City;
   - large parks: Kapiʻolani Park;
   - steep upper slopes.

   Record the selection reasons. The block set is fixed before any results are seen.

2. **Run 2023** on every block, computing all candidate `h_min` values (2, 2.5, 3, 4, 5 m).
   Produce maps: NAIP false colour, CHM, canopy, and the evidence flags side by side.

3. **Pilot interpretation (development set, not the final accuracy).**
   - Place `pilot.points_per_block` stratified random points per block (canopy and non-canopy, by the
     3 m map).
   - Label each point blind to the map, from NAIP plus a lidar cross-section, as one of: tree,
     shrub under 2 m, tall herbaceous (guinea grass, cane), building, other structure, ground or
     pavement, water.
   - Record the tree height class where clear.
   - Use these points to tune `ndvi_min`, `multi_min`, `spread_min` and `cover_min`, and to decide whether the
     rule is enough or the LightGBM fallback (C3 step 5) is needed.
   - These points are not used in C6.

4. **Method bridge to UVM 2013.** Four variants per block (`pilot._variants`):

   | Variant | Lidar | Grid | Vegetation evidence |
   |---|---|---|---|
   | A | 2023, full density | 0.5 m | calibrated NAIP NDVI, structure where NAIP cannot judge (production rule) |
   | D | 2023, full density | 1 m | height + first-return cover only, roofs excluded |
   | B | 2023 thinned to the 2013 first-return density **measured in the same block** | 1 m | as D |
   | C | 2013 | 1 m | as D |

   - D, B and C use the same height rule because the structure test cannot be applied fairly across
     epochs. The 2013 sensor recorded far fewer multi-return pulses: on cells that are clearly trees
     in 2023, only 41-48% passed the structure test in 2013, against 100% in 2023.
   - Effects (area-weighted, percentage points): evidence route A − D, density D − B, same-method
     change B − C, method C − UVM.
   1. Mask cells without returns in each epoch (`has_data`), so missing coverage is not counted as
      "no canopy". Compare parcels only where 2013 data cover at least 95% of the parcel land.
   2. For every `TC_ID` parcel fully inside a block, compare canopy percentage with UVM's
      (`Can_A / (Total_A − Water_A)`) at each threshold. Report bias, mean absolute error, the
      correlation and area-weighted totals.
   3. Choose the **comparability threshold** `h_cmp`: the candidate with the smallest area-weighted
      bias of C against UVM.
   4. **Co-registration:**
      - NAIP against lidar intensity, applied only when the correlation peak is at least 0.3 and the
        shift at most 2 m;
      - 2013 against 2023 on the CHM;
      - the vertical offset on open ground.
   5. **Labelled 2013 tile (optional):** if `pilot.labelled_2013_tile` points to a labelled 2013 LAS,
      compare the 2013-lidar canopy mask with its vegetation and building labels. Skip and say so if
      it is not available.
   6. Compare with the Hawaiʻi Tree Canopy Viewer raster on the blocks, if downloaded.

5. **Timing and cost.** Measure the seconds per tile for fetch, process and write, and the bytes
   written. Extrapolate to `S13` and to Oahu for one CPU High-RAM session and for N parallel
   sessions. Compare the per-block canopy percentage at each `h_min` with the 2013 report's
   neighbourhood values where those exist.

6. **Write the checkpoint** in `reports/canopy_checkpoint/CHECKPOINT.md`:
   - pilot maps (one figure per block);
   - pilot error matrix by stratum and the failure modes with examples, such as haole koa, guinea
     grass, palms, guideway and new buildings;
   - bridge results: per-`h_min` bias against UVM, the density effect, labelled-tile agreement (if run) and
     Viewer agreement;
   - the recommended `h_min` (primary), with `h_cmp` if it differs, and the reason;
   - the runtime estimate;
   - the open items from C1.

7. **Present and stop.** Post the summary in chat and wait. The user (or you, on explicit
   instruction) copies `config/canopy_decision.template.yaml` to `config/canopy_decision.yaml` and
   sets:
   - `h_min`;
   - rule or LightGBM;
   - extents to run (`S13`, `OAHU`);
   - whether to do C8;
   - whether to send the C1 data request;
   - `approved: true`.

   `python -m oahu_lidar.cli canopy-gate` must exit 2 until then.

## Outputs

- `pilot/blocks.gpkg`, `pilot/points.parquet`, `pilot/bridge.json`, `pilot/timing.json`
- `reports/canopy_checkpoint/` (Markdown, JSON, figures); committed to the repository

## Acceptance criteria

- Every stratum has at least one block; every block has all candidate thresholds computed.
- The bridge reports bias at each `h_min`, the density effect, and the parcels used (count and area).
- The canopy gate stays closed until the decision file is approved.
