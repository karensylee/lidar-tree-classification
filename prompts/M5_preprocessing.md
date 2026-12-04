# M5: Preprocessing

**Purpose:** clean, ground-checked, height-normalized point clouds and the rasters and features the
classifiers need, at the extent chosen in G1.

## Preconditions

- Gate open; PDAL installed (M0 step 4); `config/phase_b.yaml` reviewed.

## Tasks (settings in `config/phase_b.yaml` `preprocess.*`; reasons in `docs/TECHNIQUES.md` section 3)

1. **Extent and streaming.** For the island scope, process tile by tile: download (M2 code), run the
   PDAL pipeline, write products to storage, delete the raw LAZ unless `keep_raw: true`. Use a
   `buffer_m` (default 20 m) of neighbouring points so tree crowns and ground surfaces are continuous
   at tile edges; crop the buffer from outputs.
2. **Noise and withheld points.** Drop classes 7 and 18 and withheld points. Run a statistical outlier
   filter only if G1 shows noise left in classes 1 to 6 (PDAL `filters.outlier`, statistical,
   `mean_k` 12, `multiplier` 2.2), and record how many points it removed.
3. **Ground check.** Keep the vendor ground class if it passes: compare a vendor DTM with an independent
   SMRF ground run on the QC sample (`filters.smrf` slope 0.15, window 18 m, threshold 0.5 m,
   scalar 1.25, cell 1 m); report the elevation difference distribution by slope class. Re-classify ground
   only where the vendor surface is clearly wrong (for example missing ridge tops in the Koʻolau), and
   document which method and parameters you used there (SMRF, or CSF with `rigidness` 1 for steep terrain).
4. **Height above ground.** `filters.hag_delaunay` (or `hag_dem` against the DTM). Store as `HeightAboveGround`.
5. **Rasters** (`writers.gdal`, Cloud-Optimized GeoTIFF, EPSG:6634):
   - DTM 0.5 m from ground (TIN or IDW, fill voids up to `dtm.max_fill_m`, mask larger voids);
   - DSM 0.5 m from first returns (max);
   - CHM 0.5 m: pit-free method or max HAG of first returns, then a Gaussian smoothing
     (`chm.smooth_sigma_px`) for tree detection only; keep the unsmoothed CHM for heights.
6. **Point features** for feature-based models: covariance (eigenvalue) features at several neighbourhood
   radii (`features.radii_m`: 0.5, 1, 2, 4 m): linearity, planarity, scattering, omnivariance,
   anisotropy, eigenentropy, change of curvature, verticality; plus HAG, intensity (raw and normalized
   per flight line), return number ratio, number of returns, local point density, and height
   percentiles in a vertical column. Library: `jakteristics` or `pgeof`; record versions.
7. **Deep-learning blocks.** Cut annotated and inference areas into `dl.block_m` (50 m) blocks with
   overlap; store XYZ (re-centred), intensity, return information and HAG in the format the chosen
   framework reads.

## Outputs

- `processed/<tile>.laz` (or COPC) with HAG and cleaned classes, `rasters/{dtm,dsm,chm}/<tile>.tif`,
  island VRT mosaics, `features/<block>.parquet`, `dl_blocks/`
- `reports/preprocessing_qc.md`: points removed by each filter, ground check results, raster void maps
- Manifest per step with the exact PDAL pipeline JSON saved next to the outputs

## Acceptance criteria

- No seams at tile edges in DTM or CHM mosaics (check hillshades at tile boundaries).
- Ground check statistics reported by slope class; any re-classification is justified.
- HAG of ground points has median within ±0.05 m of zero and 99th percentile under 0.3 m.
