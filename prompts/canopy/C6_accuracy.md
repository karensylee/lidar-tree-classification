# C6: Accuracy assessment and area-adjusted canopy estimates

**Purpose:** turn the map into an estimate with a confidence interval, following the good-practice
design of Olofsson et al. (2014), so the headline number does not depend on trusting the map.

## Inputs

- C5 mosaics; `config/canopy.yaml` `accuracy.*`; NAIP; 2023 lidar (cross-sections); the reporting
  extents from C1.

## Design

1. **Domains** (sampled separately, so each gets its own estimate):
   - `U13`;
   - `S13` minus `U13`;
   - Oahu outside `S13`.

   `URBAN_ALL` is reported by post-stratification, flagged as such.

2. **Strata within each domain:** map canopy, map non-canopy, and a canopy-edge stratum (non-canopy
   pixels within 2 m of canopy plus canopy pixels within 1 m of the edge). Errors concentrate at the
   edge, so sampling it separately improves precision.

3. **Sample size.**
   - Total `accuracy.n_total` (default 2,400): 1,200 in `U13`, 600 in each other domain. Allocate
     within domains at no fewer than `accuracy.n_min_stratum` (100) per stratum, the rest in
     proportion to area.
   - Check: with an expected canopy user's accuracy of 0.92 and non-canopy 0.97, 1,200 points give a
     standard error under about 1 percentage point for the `U13` canopy proportion. Recompute with
     the C4 pilot accuracies before drawing the sample, and record the calculation.
   - The sample unit is a 0.5 m pixel centre. Draw it with a fixed seed, after C5 and before anyone
     looks at map errors.

4. **Response design (reference labels).**
   - Each point is labelled from:
     - NAIP (record its date);
     - a lidar cross-section 10 m wide through the point, with HAG;
     - street-level imagery where available and dated within 2022 to 2023.
   - Classes:
     - tree canopy at or above `h_min` (yes/no);
     - the cover type: tree, palm, shrub, tall herbaceous, building, other structure,
       pavement/ground, water;
     - a confidence level (high, medium, low).
   - Lidar decides the height and NAIP the vegetation. When they disagree because of the date gap
     (a tree cut between NAIP and lidar), the lidar epoch (2023) is the truth and the case is flagged.
   - Two interpreters label every point blind to the map. Report agreement (percent and Cohen's
     kappa); a third person resolves disagreements. Keep both original labels.
   - Also label each point for **2013**, from the 2013 lidar cross-section and dated 2013 imagery if
     C1 or C2 found it. C7 uses this for a sample-based change estimate.

## Analysis

- Error matrix per domain, in estimated area proportions (not counts).
- Overall accuracy, canopy user's and producer's accuracy, each with a 95% confidence interval.
- **Area-adjusted canopy proportion** and acres, with a 95% confidence interval per domain, using the
  stratified estimator. Combine domains for `S13` and `OAHU`.
- The same at the 2 m and 5 m thresholds, from the recorded height of each point.
- Errors by cover type and stratum (haole koa, palms, guinea grass, guideway, mangroves, steep
  slopes, sparse ground).
- Compare the map proportion (C5) with the area-adjusted proportion and explain the difference: it
  is the map's net bias.

## Outputs

- `accuracy/sample.gpkg`, `accuracy/labels.parquet` (both interpreters, final, 2013 label)
- `accuracy/results.json`, `accuracy/error_matrices.md`
- `reports/canopy/figures/accuracy_*.png`

## Acceptance criteria

- Sample drawn by the documented design and seed; no point moved or dropped without a logged reason.
- Interpreter agreement reported; adjudication complete.
- Every headline canopy percentage in later modules comes from `accuracy/results.json`.
