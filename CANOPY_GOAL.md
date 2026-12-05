# Goal prompt: an updated tree canopy estimate for Honolulu from 2023 lidar and 2021-2023 imagery

This is the master prompt for the canopy update. It sets the mission, the verified baseline, the
definitions that keep a new estimate comparable with the City's earlier assessments, the rules, and
the module order. Modules are in [`prompts/canopy/`](prompts/canopy/); settings are in
[`config/canopy.yaml`](config/canopy.yaml). It reuses the Phase A acquisition code in `src/oahu_lidar/`.

**How to use it:** give an agent this file plus one module file, in order C1 to C9. To send everything
at once: `cat CANOPY_GOAL.md prompts/canopy/C*.md > canopy_prompt.md`.

---

## 1. Mission

Produce a defensible, reproducible estimate of tree canopy cover for Honolulu as of 2023, which:

1. answers the question the City actually tracks: **canopy as a percentage of land in the urban
   zone**, the metric behind Council Resolution 18-55 (35% by 2035);
2. is comparable with the 2010 and 2013 University of Vermont (UVM) assessments, so the change since
   2013 can be separated into real change and change caused by a different method;
3. comes with an accuracy assessment and confidence intervals, not just a map;
4. is summarized for the same geographies the City already uses (parcels with `TC_ID`, council
   districts, zoning, State Land Use districts, parks, watersheds) plus census tracts for equity work;
5. extends island-wide (the City and County of Honolulu is all of Oahu), which the 2010 and 2013
   studies did not cover;
6. is delivered in the City's existing table schema so it can replace the 2013 layers on the open data
   hub, and documented in a full report.

## 2. Verified baseline (checked 2026-12-04)

### 2.1 Earlier Honolulu assessments

| | 2010 assessment | 2013 assessment |
|---|---|---|
| Report | *A Report on Honolulu's Existing and Possible Tree Canopy*, UVM Spatial Analysis Lab, 2012-04-12 | *Tree Canopy Report: Honolulu, HI, 2013*, UVM SAL (MacFaden, Engel, O'Neil-Dunne), distributed by DLNR in 2016 |
| Inputs | 2009 lidar (1 m), 2010 WorldView-2 (0.5 m) | 2013 high-resolution aerial imagery and lidar (sources not named in the report) |
| Method | USDA Forest Service Tree Canopy Assessment protocol (object-based land cover, 7 classes) | Same protocol; 2010 map updated and change mapped |
| Study area | Southern Oahu, Kāneʻohe and Waimānalo to Kalaeloa and Makakilo | Same, slightly larger |
| Full study area | not reported | **31,168 ac canopy, 23% of land** |
| Urban zone | **15,274 ac, 20% of land**; Possible canopy 53% | **15,239 ac, 19% of land**; Possible canopy 59% |
| Change | n/a | 2010 to 2013: net loss 3.1% of canopy (study area), 4.8% (urban land use) |

- "Urban zone" is almost certainly the State Land Use **Urban** district: the 2013 change section
  reports by land use with classes "Urban" and "Conservation". C1 must confirm this by area.
- Resolution 18-55 (adopted 2018-03-28) cites the 2012 report's "about 20 percent of the land
  categorized as an urban land use". **The 35% target uses the urban-zone denominator.** The 23%
  full-study-area figure is a different metric and must never be compared with 35%.
- UVM noted that "a slight offset in the input datasets" meant tree growth was not mapped in the
  2010 to 2013 change. Only large or isolated additions were counted as gains.

### 2.2 What the City publishes (Honolulu open data hub, search "tree canopy": 6 items)

| Item | Content | Records |
|---|---|---|
| Existing / Possible Tree Canopy, Impervious Surfaces (2010) | Parcel polygons with `TC_E_P`, `TC_P_P`, `TC_Pv_P`, `TC_Pi_P` (existing, possible, possible-vegetated, possible-impervious percent) | 126,137 each |
| Parcels with TC_ID (2013) | Parcel polygons, EPSG:26904, join key `TC_ID` | 127,234 |
| Tree Canopy Metrics table (2013) | Existing and Possible canopy area and percent per `TC_ID` | 127,216 |
| Landcover Metrics table (2013) | Area and percent of canopy, grass/shrub, bare soil, water, buildings, roads/railroads, other paved, pervious, impervious | 127,216 |

- Summing the 2013 land cover table: 519.2 km² of parcels, 119.4 km² canopy (29,516 ac), 10.7 km²
  water, so canopy is 23.5% of parcel land. The report's 31,168 ac is about 1,650 ac more; road
  rights-of-way are not parcels, which probably explains the gap (unverified).
- **Not published:** the land cover raster, the study-area boundary and the urban-zone boundary.
  C1 requests them and reconstructs them if they cannot be obtained.

### 2.3 Newer and available data

| Source | What | Date | Use here |
|---|---|---|---|
| 3DEP `HI_NOAAMauiOahu_2_B20` | Lidar, QL1, measured pulse density about 12 /m² on land; classes 1, 2, 7, 9, 18, 20 only (no vegetation or building class) | Flown 2023-01-11 to 2023-07-07 | Primary input: canopy height |
| 3DEP `HI_Oahu_2012` (EPT `USGS_LPC_HI_Oahu_2012_LAS_2015`) | Lidar, QL3, about 1.6 pulses/m² | Flown 2013-06-01 to 2013-08-09 | Method bridge to the 2013 assessment |
| USDA NAIP Hawaii (NOAA Digital Coast id 9668) | 0.6 m, 4-band (RGB + near infrared), first NAIP coverage of Hawaii; 78 Oahu quarter-quads in UTM 4N | Oahu flown 2021-11 to 2023-01, mostly Feb 2022 and Dec 2022 | NDVI to separate vegetation from buildings, poles, rail guideway; photo-interpretation |
| Hawaiʻi Tree Canopy Viewer raster (Kaulunani / USFS, made by EarthDefine) | 1 m canopy, neural network on Maxar Vivid imagery and lidar | Imagery 2013-2020 (sources disagree on the exact range) | Independent intermediate comparison, not a baseline |
| Building Footprints (CCH) | 239,588 polygons compiled from 2004-2010 sources, maintained since (last edit Dec 2026) | Mixed | Building mask, with lidar roof detection for new buildings |
| City boundaries | State Land Use Districts, Zoning, Council Districts, Parcels - Tax (2020), Census tracts and block groups (2020), parks | Current | Reporting units |

Other facts from earlier work in this repository that matter here:

- The 2023 lidar was flown on at least 27 days from January to July 2023. Treat it as one epoch, "2023".
- At the Kaimukī test site the 2013 lidar sits 0.74 m lower than the 2023 lidar, with no measurable
  horizontal shift. Re-measure across the study area before any differencing.
- The 2023 vertical CRS is mislabelled NAVD88. Canopy height is a difference within one epoch, so it
  is unaffected; only cross-epoch work needs the offset.
- Optional: a privately held labelled tile of the 2013 lidar (urban Kaimukī; classes ground,
  vegetation, building) can check the 2013 bridge. It is not redistributed here; the workflow runs
  without it (`config/canopy.yaml` `pilot.labelled_2013_tile`).

## 3. Definitions (fixed before any mapping)

- **Tree canopy:** the layer of leaves, branches and stems of trees that covers the ground when viewed
  from above (the UVM and Resolution 18-55 wording). Operationally: a pixel whose top surface is
  vegetation at or above the height threshold `h_min`. Canopy over roads, pavement, water (mangroves)
  and roofs counts as canopy, because it is seen from above.
- **Height threshold `h_min`:** not fixed in advance. UVM did not publish theirs. C4 picks it from
  candidates (2, 2.5, 3, 4, 5 m) using the 2013 bridge, and every headline number is repeated at
  2 m and 5 m as a sensitivity check.
- **Land:** the reporting unit minus permanent open water (ocean, harbours, reservoirs, wide
  channels). Canopy percentages always use land area as the denominator, as UVM did.
- **Reporting extents:**
  - `S13`: the 2013 study area;
  - `U13`: the urban zone inside `S13`, which is the extent that answers Resolution 18-55;
  - `OAHU`: the whole island;
  - `URBAN_ALL`: the State Land Use Urban district island-wide.
- **Epoch:** the 2023 lidar date range. Imagery dates are reported separately.

## 4. Operating rules

1. **Comparability first.** Every comparison names its extent, its denominator, its `h_min` and its
   method. A difference between our 2023 number and UVM's 2013 number is reported as three parts:
   - total difference;
   - the method effect, which is our method on 2013 data minus UVM 2013;
   - the change effect, which is our 2023 estimate minus our 2013 estimate, with density matched.
2. **Hard stop at Checkpoint C-G (end of C4).** Do not run the full study area or the island until a
   person has approved `h_min`, the masks and the bridge results in `config/canopy_decision.yaml`.
3. **Numbers come from files.** Every figure in the report traces to an output table or JSON. Write a
   manifest for each step: git commit, runtime, package versions, config.
4. **Measured over stated.** Trust what the data show over metadata and project names, and say which
   one you used.
5. **Accuracy is part of the estimate.** Report a canopy percentage only with its area-adjusted 95%
   confidence interval from C6.
6. **Data handling:**
   - stream lidar tile by tile and keep only rasters (the full island is 532 GB of LAZ);
   - USGS and NAIP data are public domain;
   - cite the City data and the Kaulunani raster as their providers ask;
   - nothing is published outside the private repository without the user's say-so.
7. **Ask, don't guess, about the City's intent.** Whether the update should replace the hub layers,
   and which extent the City wants as its new baseline, are decisions for the user at Checkpoint C-G.

## 5. Modules

| Module | Purpose | Main output |
|---|---|---|
| [C1](prompts/canopy/C1_baseline.md) | Reconstruct the 2010 and 2013 baseline: numbers, boundaries, definitions | `baseline/` tables, `S13` and `U13` boundaries, baseline note |
| [C2](prompts/canopy/C2_data.md) | Assemble inputs: lidar (streamed), NAIP, footprints, masks, boundaries | Input inventory, NAIP mosaic VRT, mask layers |
| [C3](prompts/canopy/C3_canopy_method.md) | Per-tile canopy mapping: height above ground, CHM, vegetation evidence, cleanup | `canopy_tile()` and per-tile COGs |
| [C4](prompts/canopy/C4_pilot_bridge_checkpoint.md) | Pilot blocks, 2013 method bridge, threshold choice, **Checkpoint C-G** | `reports/canopy_checkpoint/` |
| [C5](prompts/canopy/C5_production.md) | Production run over `S13`, then the whole island | Canopy, CHM and evidence rasters (COG), run log |
| [C6](prompts/canopy/C6_accuracy.md) | Stratified accuracy assessment and area-adjusted estimates | Error matrices, canopy % with 95% CI |
| [C7](prompts/canopy/C7_change_and_summaries.md) | 2013 to 2023 change, summaries by geography, City-schema tables | Change raster, summary tables, `TC_ID` tables |
| [C8](prompts/canopy/C8_landcover_possible.md) | Optional: 7-class land cover and Possible Tree Canopy, as UVM delivered | Land cover raster, Possible canopy tables |
| [C9](prompts/canopy/C9_report.md) | Full report and handover package | `reports/canopy/REPORT.md`, data package |

## 6. Definition of done

- One headline sentence the City can use:
  - "In 2023, tree canopy covered X% (95% CI a to b) of land in the urban zone of the 2013 study area,
    against 19% in 2013 and 20% in 2010";
  - plus the same figure island-wide;
  - plus the gap to 35%, in acres.
- The 2013 to 2023 change, split into a method effect and a real change, with its uncertainty.
- Canopy user's and producer's accuracy of at least 90% in the C6 sample, or an explanation of where
  and why the map falls short.
- Parcel and geography tables in the 2013 schema, joinable on `TC_ID`, plus current-parcel tables.
- Reproducible from a fresh Colab session with the config, the code and the decision file alone.
- [`reports/templates/CANOPY_REPORT_TEMPLATE.md`](reports/templates/CANOPY_REPORT_TEMPLATE.md) filled in.

## 7. Sources

- UVM SAL, *A Report on Honolulu's Existing and Possible Tree Canopy* (2012):
  https://dlnr.hawaii.gov/forestry/files/2013/03/TreeCanopy_Report_Honolulu-4-12-2012.pdf
- UVM SAL, *Tree Canopy Report: Honolulu, HI, 2013*:
  https://dlnr.hawaii.gov/forestry/files/2020/04/Tree-Canopy-Report-Honolulu-2016.pdf
- Honolulu City Council Resolution 18-55: https://www.honolulu.gov/tod/wp-content/uploads/sites/73/2025/02/Reso_18_55.pdf
- Honolulu open data, tree canopy items: https://honolulu-cchnl.opendata.arcgis.com/search?tags=tree%20canopy
- NAIP Hawaii 2021-2023 (NOAA Digital Coast 9668): https://coast.noaa.gov/htdata/raster7/imagery/HI_NAIP_2021_9668/
- Hawaiʻi Tree Canopy Viewer: https://dlnr.hawaii.gov/forestry/?p=8461 and
  https://www.fs.usda.gov/r05/state-tribal-forestry/hawaiis-urban-tree-canopy
