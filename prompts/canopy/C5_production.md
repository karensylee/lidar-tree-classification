# C5: Production run

**Purpose:** map canopy over `S13`, then the whole island, with the approved settings, resumably and
with a complete log.

## Inputs

- `config/canopy_decision.yaml` (approved), `config/canopy.yaml` `production.*`, the C2 tile lists.

## Tasks

1. **Gate.** Exit unless `canopy-gate` passes. Copy the decided `h_min` and rule into the run
   manifest.

2. **Run tile by tile**, with `production.workers` processes per Colab session:
   - stream the tile through `ept_tile()`, run `canopy_tile()`, write the COGs to
     `OAHU_LIDAR_ROOT/canopy/tiles/`, append a stats row, then delete the points;
   - skip tiles whose outputs and stats row exist (resumable);
   - retry failed tiles up to `production.retries` times, then log and continue;
   - order: all `S13` tiles first, then the rest of Oahu. When `production.sessions` is above 1,
     sessions take disjoint tile shards (`shard = tile_index % sessions`).

3. **Mosaic.** Build VRTs, then COG mosaics at 0.5 m (canopy, chm, evidence) and 1 m (canopy
   majority), each with overviews.

4. **Run checks:**
   - every tile has outputs or a logged error; list the missing area in km²;
   - no seams: sample 200 random tile edges and compare across them;
   - re-run 1% of tiles chosen at random from scratch and confirm identical output;
   - compare canopy % in the pilot blocks with the C4 pilot run (must match exactly with the same
     settings).

5. **Quick totals (map counts only, not the final estimate):** canopy % of land for `S13`, `U13`,
   `OAHU` and `URBAN_ALL`, at `h_min` and at 2 m and 5 m. Mark them "unadjusted map proportion".
   C6 turns them into estimates.

## Outputs

- `canopy/oahu_canopy_2023_05m.tif`, `canopy/oahu_canopy_2023_1m.tif`, `canopy/oahu_chm_2023_05m.tif`,
  `canopy/oahu_evidence_2023_05m.tif` (COG, EPSG:6634)
- `canopy/tile_stats.parquet`, `canopy/run_log.jsonl`, `metadata/manifest_c5.json`

## Acceptance criteria

- `S13` coverage complete or gaps reported in km² with reasons.
- Reproducibility and seam checks passed.
- Map-proportion totals written with the settings that produced them.
