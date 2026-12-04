# Techniques, settings and configuration

The reference for every method and parameter in the pipeline. Values live in
[`config/oahu.yaml`](../config/oahu.yaml) (Phase A) and [`config/phase_b.yaml`](../config/phase_b.yaml)
(Phase B); this document says why. "Default" means the library default; anything else is a choice
made here and is a candidate for tuning.

## 1. Data access

| Method | Endpoint | Used for | Why |
|---|---|---|---|
| TNM Access API | `tnmaccess.nationalmap.gov/api/v1/products`, dataset `Lidar Point Cloud (LPC)` | Tile list over the AOI | Authoritative list of delivered tiles with sizes and URLs. Paged at 1,000. |
| WESM CSV | `prd-tnm.s3.amazonaws.com/StagedProducts/Elevation/metadata/WESM.csv` | Collection dates, QL, spec, CRS, USGS acceptance | Work-unit metadata in 2 MB, instead of the 3.8 GB WESM GeoPackage. |
| VPC (STAC) index | `.../LPC/Projects/<project>/<workunit>/<workunit>.vpc` | Per-tile point count, exact native bounds, CRS WKT | One request per work unit, on S3, no throttling. Its `datetime` is a processing date, not the flight date. |
| EPT on AWS | `s3-us-west-2.amazonaws.com/usgs-lidar-public/<name>/ept.json` | Island-wide preview; fast full-resolution tile rebuilds | Octree on S3: any area at any density, no throttling. Stored in EPSG:3857. |
| Original LAZ | `rockyweb.usgs.gov/vdelivery/...` | Exact delivered files | The record of what USGS delivered; slow and rate-limited (HTTP 429). |

**EPT tile rebuild (`acquire.source: ept`).** For each selected tile the native 500 m bounds (from the
VPC) are projected to EPSG:3857 with edge densification, every intersecting EPT node at every depth is
fetched in parallel, points are projected back to the native CRS, rounded to the 1 cm scale and clipped
to the bounds with a 5 mm tolerance, and written as LAS 1.4 point format 6. EPT `ClassFlags` bit 2 maps
to withheld and bit 3 to overlap; `ScanAngleRank` (degrees) maps to the PF6 `scan_angle` (0.006°
units). Tested on tile `4QEJ960895`: 7,550,565 points, identical to the original LAZ in count, bounds,
class counts, withheld count and GPS time range. The rebuilt header carries only the horizontal CRS
(EPSG:6634); the delivered vertical CRS label is recorded from the VPC.

Use `acquire.source: laz` when the exact delivered file matters (for example archiving or comparing
with vendor reports). Both sources are resumable.

**Stratified sample (`acquire.scope: sample`).** The AOI bbox is split into a 12 x 8 grid
(about 5.8 km x 6.7 km cells). One tile per occupied cell per work unit is drawn with a fixed seed.
With the defaults: 59 tiles from 2023 (5.1 GB as LAZ) and 60 from 2013 (3.1 GB). Spatially even
sampling covers coast, ridges, windward and leeward slopes, urban and forest without needing a land
cover map first. Its limit: about 1% of 2023 tiles, so detailed statistics carry sampling error,
which is why island-wide counts come from the VPC inventory.

## 2. Checkpoint metrics (M3)

Definitions are in [`prompts/M3_checkpoint.md`](../prompts/M3_checkpoint.md). Settings:

| Key | Value | Reason |
|---|---|---|
| `qc.density_cell_m` | 5 m | 25 m² cells give a stable count at QL1 (about 200 first returns expected), and still resolve swath edges and voids. USGS assesses density on a grid tied to nominal pulse spacing; this is a practical stand-in, not the formal LBS test. |
| `qc.exclude_classes` | 7, 9, 18 | Noise and water are not pulses that sample land surface or vegetation. |
| Land cells | cells with at least one valid point | Excludes ocean and voids so coastal tiles don't drag density down. |
| `qc.ql_thresholds` | QL0/QL1 8, QL2 2, QL3 0.5 pts/m² | Minimum aggregate nominal pulse density by quality level in the USGS Lidar Base Specification. |
| `qc.ground_cell_m` | 1 m | Minimum-z of vendor ground per cell, voids filled by nearest neighbour, for a quick height above ground. |
| `qc.canopy_height_m` | 2 m | Common canopy cut-off; separates shrubs and grass from trees. |
| GPS time to date | `t > 1e9`: GPS seconds; `604,800 < t ≤ 1e9`: adjusted standard (`+1e9`); otherwise week time, no date | Header flags are not always right; the value range tells the encoding apart. Leap seconds (18 s) are ignored. |

## 3. Preprocessing (M5)

| Step | Method and setting | Reason |
|---|---|---|
| Noise | Drop classes 7 and 18 and withheld points. Statistical outlier filter only if G1 shows noise left elsewhere: PDAL `filters.outlier` statistical, `mean_k` 12, `multiplier` 2.2 (default 8 / 2.0) | Vendor noise classification is usually good; an extra filter risks deleting thin branches and wires. The slightly larger neighbourhood is gentler on sparse canopy points. |
| Ground check | PDAL SMRF with defaults (cell 1 m, slope 0.15, window 18 m, threshold 0.5 m, scalar 1.25) on the QC sample, compared to the vendor DTM by slope class | An independent check before trusting vendor ground. SMRF is robust in urban and mixed terrain. |
| Ground fallback on steep slopes | CSF, cloth resolution 0.5 m, rigidness 1, threshold 0.5 m, 500 iterations, slope smoothing on | Rigidness 1 is the CSF setting for steep slopes (Koʻolau and Waiʻanae ridges and valley walls). |
| Height above ground | `filters.hag_delaunay`, 10 neighbours (default) | Interpolates between ground points rather than using the nearest one, which matters on steep slopes. |
| Rasters | 0.5 m, EPSG:6634, Cloud-Optimized GeoTIFF | QL1 has about 8 or more pulses/m², so 0.5 m cells average 2 or more first returns. |
| DTM | TIN of ground points, fill voids up to 10 m, mask larger | Large voids under dense canopy are reported, not invented. |
| CHM | Pit-free (Khosravipour et al. 2014) with height thresholds 0, 2, 5 ... 35 m; Gaussian σ = 1 px for tree-top detection only | Pits from first returns that penetrate deep into crowns break tree detection; smoothing reduces false tops; heights come from the unsmoothed CHM. |
| Intensity | Per-flight-line percentile normalization | No trajectory data for range normalization; this removes flight-line gain differences for features. |
| Point features | Eigenvalue features at 0.5, 1, 2 and 4 m radii (linearity, planarity, scattering, omnivariance, anisotropy, eigenentropy, change of curvature, verticality), plus HAG, intensity, return ratios, local density, 1 m column height percentiles | Multi-scale geometry separates leaves and branches (scattered), roofs (planar), wires and trunks (linear). |
| Deep-learning blocks | 50 m blocks, 10 m overlap, 0.25 m grid subsampling | Matches FRACTAL's 50 m patches; 0.25 m keeps crown detail at QL1 densities. |
| Tiling | 20 m buffer around each tile | Large crowns and ground interpolation need neighbours across tile edges. |

## 4. Density bands and model suitability (heuristic)

Bands on **first-return density inside canopy**, which is what limits how well single crowns are seen.
They are rules of thumb drawn from the ALS literature, not fixed thresholds; confirm them on Oahu
blocks in M4.

| Canopy first-return density | What the data support |
|---|---|
| below 2 pts/m² | Area-based work only: grid metrics (height percentiles, cover) and regression against plots or labels. Individual tree detection is unreliable. |
| 2 to 8 | CHM-based tree detection (local maxima plus watershed or Dalponte). Semantic segmentation with feature-based models, or models pretrained on similar ALS (Myria3D/FRACTAL, about 37-40 pts/m² all returns) after fine-tuning. |
| 8 to 30 | Above, plus point-based segmentation (Li 2012) and deep semantic segmentation (KPConv, Point Transformer V3, RandLA-Net). Test SegmentAnyTree on held-out blocks. |
| 30 and above | Point-based deep instance segmentation (SegmentAnyTree, ForAINet) becomes realistic; keep CHM methods as baselines. |

The 2013 QL3 collection is below 2 pts/m² by WESM's own assessment, so it supports only area-based
comparison at best.

## 5. Classification techniques (M6)

### 5a. Semantic (point level)

| Track | Method | Key settings | Use when |
|---|---|---|---|
| Rules (baseline) | Vendor ground; vegetation by HAG bands; buildings by planarity, return count, height and footprint overlay | Low 0.5-2 m, medium 2-5 m, high above 5 m; planarity ≥ 0.7 at 2 m; HAG ≥ 2.5 m; ≥ 80% single returns; footprint +1 m | Always, as the comparison point. The 2023 delivery has no vegetation or building classes (classes 1, 2, 7 and 18 only in the tested tile), so even the baseline adds information. |
| Feature ML | LightGBM on M5 point features | 63 leaves, learning rate 0.05, up to 3,000 trees with early stopping at 100, feature and bagging fraction 0.8, class weights inverse to frequency capped at 10; tuned by spatial block CV | Few thousand to a few million labeled points; needs interpretable feature importance. |
| Deep, pretrained | Myria3D RandLA-Net trained on FRACTAL (7 classes), fine-tuned | AdamW, lr 1e-3, weight decay 0.01, cosine with 5 warm-up epochs, up to 100 epochs, early stop after 10 without validation mIoU gain, mixed precision, weighted cross-entropy + Lovász, z-rotation, xy flips, scale 0.9-1.1, 1 cm jitter | Enough labeled blocks to fine-tune (tens of blocks), A100 time available. FRACTAL classes map: vegetation → split by HAG into 3/4/5; permanent structure → other. |
| Deep, trained | Point Transformer V3 or KPConv in Pointcept | Same optimisation defaults, framework-specific voxel size 0.1-0.25 m | Pretrained model fails to transfer and labels are plentiful. |

### 5b. Individual trees

| Track | Method | Key settings | Notes |
|---|---|---|---|
| CHM (baseline) | Local-maximum tops with variable window, then Dalponte 2016 region growing or marker-controlled watershed | Window diameter = 0.07 × height + 2 m; th_tree 2 m, th_seed 0.45, th_cr 0.55 (lidR defaults); max_cr 40 px (20 m) | Calibrate a and b on training blocks. Python: scikit-image `peak_local_max` + `watershed`; R: lidR `locate_trees(lmf())`, `dalponte2016()`. |
| Point-based | Li et al. 2012 | dt1 1.5, dt2 2, R 2, Zu 15 (lidR defaults), hmin 3 m | Better on isolated trees; tends to over-segment big spreading crowns. |
| Deep | SegmentAnyTree (or V2) | Released weights | Only if M4 shows it runs and the density band allows. |

Oahu-specific failure modes to stratify by: closed canopies of strawberry guava, albizia and *hau*;
very wide crowns of monkeypod and banyan; steep slopes where HAG errors leak into crowns; urban trees
touching roofs.

### 5c. Species or functional groups

Object-level features per crown (height percentiles, crown area and shape, vertical density profile,
intensity by return, multi-return share) plus NAIP 4-band statistics inside the crown (after checking
co-registration within 1 m). LightGBM or random forest, hierarchical (functional group, then genus or
species), classes with fewer than 30 labels merged upward, spatial block cross-validation.

## 6. Validation (M7)

Spatial blocks, never random points. Semantic: confusion matrix, per-class precision/recall/F1/IoU,
mIoU, block bootstrap (1,000) for 95% intervals. Trees: one-to-one matching at crown IoU ≥ 0.5, or tops
within 2 m (or half the crown radius) and height within 20%; detection rate, commission, F1, height
RMSE and bias by stratum. Area estimates: stratified sample and area-adjusted accuracy
(Olofsson et al. 2014).

## 7. Colab configuration

| Topic | Setting |
|---|---|
| Phase A runtime | CPU High-RAM. No GPU needed. |
| Phase B runtime | A100 for training, L4 for inference, CPU High-RAM for PDAL and features. |
| Storage | `OAHU_LIDAR_ROOT` on Drive for samples; a Cloud Storage bucket (gcsfuse) for island scale. |
| PDAL | conda-forge via `condacolab` (no pip wheels). |
| Reproducibility | Fixed seeds (`acquire.sample.seed`, `blocks.seed`); a manifest per step with commit, versions, GPU and full config; PDAL pipeline JSON saved with outputs. |
| Resumability | Downloads continue from `.part` files; finished outputs are skipped; training checkpoints every epoch. |
| Fair use | `acquire.workers` 3 for rockyweb; EPT on S3 for volume. |

## 8. Key references

- U.S. Geological Survey. Lidar Base Specification (current version 2.1 for the 2023 data).
- Pingel, T. et al. (2013). SMRF ground filter.
- Zhang, W. et al. (2016). Cloth Simulation Filter (CSF).
- Khosravipour, A. et al. (2014). Pit-free canopy height models.
- Dalponte, M. & Coomes, D. (2016). Tree-centric mapping of forest carbon density from airborne laser scanning and hyperspectral data.
- Li, W. et al. (2012). A new method for segmenting individual trees from the lidar point cloud.
- Hu, Q. et al. (2020). RandLA-Net. Gaydon, C. et al. (2024). FRACTAL dataset.
- Wielgosz, M. et al. (2024). SegmentAnyTree. Xiang, B. et al. (2024). ForAINet.
- Olofsson, P. et al. (2014). Good practices for estimating area and assessing accuracy of land change.

Check each citation's details at M8; this list is a starting point, not a verified bibliography.
