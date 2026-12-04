# Classification of Oahu 3DEP airborne lidar: methods, results and reproducibility

<!-- Every number must trace to a pipeline output: cite the file in a table note or comment. -->

## Summary

One page: what was classified, with which data, how well (headline metrics with intervals), main
limitations, and where the outputs are.

## 1. Introduction and objectives

Study purpose, targets approved at Checkpoint G1, and the questions each target answers.

## 2. Study area

Oahu: terrain (Koʻolau and Waiʻanae ranges, central plain), climate gradient (windward and leeward),
land cover and the vegetation types relevant to the targets. Map.

## 3. Data

### 3.1 Lidar
Per work unit: project, collection window (WESM) and measured flight days, quality level, sensor if
known, CRS (horizontal and vertical) and datum issues, tile count and volume, acquisition source
(EPT rebuild or original LAZ) and scope.

### 3.2 Checkpoint G1 results
Measured density (pulse, point, ground, canopy), classes delivered, flags, canopy structure, findings
and the decision taken (from `config/decision.yaml`), with the reasons.

### 3.3 Reference and auxiliary data
Each source: content, date, licence, positional accuracy, class mapping, counts, how used.

## 4. Methods

### 4.1 Computing environment
Colab runtimes, GPUs, storage, package versions (from manifests).

### 4.2 Acquisition
Discovery, inventory, sampling design, download method and integrity checks.

### 4.3 Preprocessing
Noise handling, ground check and any re-classification, HAG, rasters, features, tiling. Settings table.

### 4.4 Semantic classification
Class schema, baseline rules, feature model, deep model, training data, training settings, inference.

### 4.5 Individual tree segmentation
Methods, parameters, calibration.

### 4.6 Species or functional groups (if done)
Label matching, features, model, class merges.

### 4.7 Validation design
Blocks and splits, independent sample, metrics, matching rules, intervals.

## 5. Results

### 5.1 Semantic classification
Confusion matrices, per-class metrics, comparison of vendor, baseline and models, maps.

### 5.2 Individual trees
Detection metrics and height accuracy by stratum, examples.

### 5.3 Species or functional groups
Per-class metrics, confusion matrix, maps.

### 5.4 Island-wide products
Area-adjusted estimates with confidence intervals, maps.

## 6. Discussion

What worked and why; failure modes with examples; effect of density, terrain, canopy type and flight
date; comparison with other work; transferability.

## 7. Limitations

Data (datum labels, flight-date spread, density), labels (accuracy, date gap), methods, validation.

## 8. Conclusions and recommendations

## 9. Data and code availability

Repository URL and release tag; storage paths of products; licences.

## References

Including USGS 3DEP data citations per work unit.

## Appendix A. Configuration
`config/oahu.yaml`, `config/phase_b.yaml`, `config/decision.yaml` verbatim.

## Appendix B. Reproducibility
Per step: date, commit, runtime, GPU, package versions (from `metadata/manifest_*.json`); PDAL pipelines.

## Appendix C. Training logs
Every training run: settings, duration, hardware, validation curve, final scores.
