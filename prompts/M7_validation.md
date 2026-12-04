# M7: Validation

**Purpose:** an honest, spatially sound measure of how well each classification works, and where it fails.

## Tasks

1. **Test data.** Use only the test blocks fixed in M4, labeled before any model was evaluated on them.
   For island-wide area estimates, add a stratified random sample of points or crowns drawn from the
   final map (strata = predicted classes), interpreted independently, following Olofsson et al. (2014).
2. **Semantic metrics.** Confusion matrix (counts and row/column-normalized), overall accuracy,
   per-class precision, recall, F1 and IoU, mean IoU. Bootstrap by block (1,000 resamples) for 95%
   intervals. Compare: vendor classes, rule baseline, feature model, deep model.
3. **Tree metrics.** Match predicted to reference trees one to one: a pair matches if crown IoU is at
   least 0.5, or, for top-only references, if the tops are within `validation.match_radius_m`
   (default 2 m, or 0.5 x crown radius if larger) and heights differ by under 20%. Report detection
   rate (recall), commission (1 - precision), F1, and height RMSE and bias for matched trees, by
   height class, canopy cover class and slope class.
4. **Species metrics.** Per-class precision, recall, F1, and macro F1; confusion matrix; accuracy by
   crown size, so small-crown errors are visible.
5. **Area estimates.** For mapped quantities (canopy cover, tree counts, class area), give
   area-adjusted estimates with confidence intervals from the stratified sample.
6. **Error analysis.** Maps of errors; 10 worked examples of typical failures with screenshots; results
   by stratum (terrain, land cover, density band, flight-day, urban vs forest); sensitivity of
   tree detection to the window parameters.
7. **Robustness.** Run the main models on at least two blocks from strata not used in training and
   report the drop.

## Outputs

- `reports/validation/` with tables (CSV and Markdown), figures, and `validation.json`

## Acceptance criteria

- All metrics come from test blocks or the independent sample, with intervals.
- Every model compared on identical test data.
- Failure modes are documented with examples, not just numbers.
