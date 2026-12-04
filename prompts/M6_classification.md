# M6: Classification

**Purpose:** produce the classifications approved at G1, each with a transparent baseline and a main model.

## Preconditions

- Gate open; M4 plan and M5 products exist. Settings in `config/phase_b.yaml`; reasons and alternatives
  in [`docs/TECHNIQUES.md`](../docs/TECHNIQUES.md) section 5.

## 6a. Semantic segmentation (point level)

1. **Rule baseline.** Ground from M5; vegetation by HAG bands (`semantic.veg_height_bands`, defaults
   low 0.5-2 m, medium 2-5 m, high above 5 m); building where points are planar at 2 m radius
   (planarity above `semantic.rules.planarity_min`), mostly single-return, above 2.5 m, and inside an
   up-to-date footprint buffered by 1 m; water kept from vendor class 9. This is the comparison point
   for every learned model.
2. **Feature model.** LightGBM (or random forest) on the M5 point features. Class weights inverse to
   frequency, capped at 10. Hyperparameters tuned with spatial block cross-validation on the training
   blocks only (`semantic.lgbm.*`). Report feature importance (gain and permutation).
3. **Deep model.** Fine-tune the FRACTAL RandLA-Net (Myria3D), or train Point Transformer V3 or
   KPConv (Pointcept framework) if M4 chose them. Defaults: grid subsampling 0.25 m, 50 m blocks,
   AdamW, cosine schedule with warm-up, mixed precision, random z-rotation, scaling 0.9 to 1.1,
   jitter 0.01 m, class-balanced loss (cross-entropy plus Lovász). Map the model's classes to ours
   before training. Checkpoint every epoch to storage. Early-stop on validation mIoU.
4. **Inference** over the approved extent with overlapping blocks; average logits in overlaps; write
   the predicted class to an extra dimension `pred_class` and a confidence `pred_conf`; never overwrite
   the vendor `Classification`.

## 6b. Individual trees (instance level)

1. **CHM baseline.** Local-maximum tree tops on the smoothed CHM with a height-dependent window
   (`itd.lmf.ws = a*h + b`, start a = 0.07, b = 2 m, calibrated on training blocks), then
   marker-controlled watershed or Dalponte 2016 region growing (`itd.dalponte`: th_tree 2 m,
   th_seed 0.45, th_cr 0.55, max_cr 40 px = 20 m at 0.5 m resolution, raised from the lidR default of
   10 px because monkeypod, banyan and albizia crowns exceed 20 m). Minimum tree height
   `itd.min_height_m` (default 3 m).
2. **Point-based alternative.** Li et al. 2012 (dt1 1.5, dt2 2, R 2, Zu 15, hmin 3) on high-vegetation
   points, if G1 canopy density is in the 8 pts/m² band or above.
3. **Deep alternative.** SegmentAnyTree (or SegmentAnyTreeV2 if released) on high-vegetation points,
   only if M4 showed it runs and the density band supports it.
4. Calibrate on training blocks with the matching rules in M7. Expect under-segmentation in closed
   canopy (strawberry guava thickets, albizia, *hau*), in very large spreading crowns (monkeypod,
   banyan), and on steep slopes; report these strata separately.
5. Per tree: ID, top position and height, crown polygon and area, crown base height estimate, point
   count, and per-tree structural and intensity features for 6c.

## 6c. Species or functional groups (object level, only if labels allow)

1. Match labels to segmented crowns (label point inside crown polygon, one label per crown; discard
   ambiguous matches and report how many).
2. Features per crown: height percentiles, crown area and shape (convexity, crown ratio), vertical
   density profile (L-moments, gap fraction per 1 m layer), intensity statistics by return, share of
   multi-return pulses; plus NAIP spectral statistics (mean and percentiles of R, G, B, NIR, NDVI)
   inside the crown after checking co-registration.
3. LightGBM or random forest with spatially blocked cross-validation; hierarchical classification
   (functional group first, then genus or species) when classes are imbalanced. Report per-class
   precision, recall and F1, and which classes had to be merged.

## Outputs

- `predictions/semantic/<tile>.laz` (extra dims), `predictions/trees/<tile>.gpkg` (crowns, tops),
  `predictions/species/<tile>.gpkg`
- `models/<target>/<run_id>/` with config, weights, training curves, and manifest
- `reports/training_log.md`: every run with its settings, duration, GPU, and validation score

## Acceptance criteria

- Each target has baseline and main-model results on the same validation blocks.
- No test-block data were used for training, tuning or early stopping.
- Inference outputs cover the approved extent with no missing tiles (or missing tiles are listed).
