# Tree canopy in Honolulu, 2023: an update to the 2010 and 2013 assessments

<!-- Every number must trace to a pipeline output: cite the file in a table note or comment. -->

## Summary

The headline sentence (urban-zone canopy % with 95% CI, against 20% in 2010 and 19% in 2013), the
island-wide figure, change since 2013 split into method and real change, the gap to 35% in acres,
and the main limitations.

## 1. Background

The 2010 and 2013 UVM assessments; Resolution 18-55 and the metric it uses; why an update now.

## 2. Study area and reporting extents

`S13`, `U13`, `OAHU`, `URBAN_ALL`: how each was obtained or reconstructed (C1), land area, map.

## 3. Data

Lidar 2023 and 2013 (dates, density, CRS); NAIP 2021-2023 (dates per area, co-registration);
building, water and structure masks; reporting geographies with version dates.

## 4. Methods

### 4.1 Canopy definition and threshold
Definition, candidates, the pilot and bridge evidence, the chosen `h_min`.

### 4.2 Canopy mapping
CHM, vegetation evidence, decision rule or classifier, cleanup. Settings table from `config/canopy.yaml`.

### 4.3 Method bridge to 2013
2013 lidar run, parcel comparison with UVM, density effect, labelled 2013 tile (if used), Tree Canopy Viewer.

### 4.4 Accuracy assessment
Domains, strata, sample size calculation, response design, interpreters, estimators.

### 4.5 Change analysis
The three estimates, registration, minimum mapping unit, size classes, loss attribution.

### 4.6 Land cover and Possible Tree Canopy (if run)

## 5. Results

### 5.1 Canopy cover in 2023
Area-adjusted estimates with CI per extent; map; sensitivity at 2 m and 5 m.

### 5.2 Accuracy
Error matrices (area proportions), user's and producer's accuracy, errors by cover type.

### 5.3 Change since 2013
Estimates A, B, C; gains and losses by size class; attribution; maps.

### 5.4 By geography
Council districts, State Land Use districts and zoning, neighborhood boards, parks, ownership, watersheds.

### 5.5 Equity
Canopy by census tract against income and heat; population below 30% canopy.

### 5.6 Progress toward 35% by 2035
Acres needed; Possible Tree Canopy if available.

## 6. Discussion

Comparability with 2010 and 2013; what lidar adds; failure modes (haole koa, guinea grass, palms,
guideway, new construction); transferability to future updates.

## 7. Limitations

Imagery-lidar date gap, 2013 density, reconstructed boundaries, threshold choice, interpreter error.

## 8. Recommendations

Monitoring cadence, keeping the sample for paired relabelling, data the City should retain.

## 9. Data and code availability

Repository and tag; package contents; licences and citations (USGS 3DEP, USDA NAIP via NOAA, City
and County of Honolulu, Kaulunani / USFS).

## Appendix A. Configuration
`config/canopy.yaml` and `config/canopy_decision.yaml` verbatim.

## Appendix B. Reproducibility
Per-module manifests: date, commit, runtime, package versions.

## Appendix C. Accuracy sample
Sample design, label protocol, adjudication log summary.
