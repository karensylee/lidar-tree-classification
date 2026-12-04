# Goal prompt: Oahu 3DEP lidar acquisition, data checkpoint, and classification on Google Colab

This is the master prompt. It sets the mission, the fixed facts, the operating rules and the module
order. Each module is a separate file in [`prompts/`](prompts/) so it can be run, rerun or handed to a
different agent on its own.

**How to use it**

- **Whole project:** give an agent this file, then each module file in order. To send it as a single
  prompt: `cat GOAL_PROMPT.md prompts/M*.md > full_prompt.md`.
- **One module:** give an agent this file plus the one module file. Sections 1 to 5 below are the
  context every module needs.
- Settings and their reasons are in [`docs/TECHNIQUES.md`](docs/TECHNIQUES.md). Machine-readable
  values are in [`config/oahu.yaml`](config/oahu.yaml) (Phase A) and
  [`config/phase_b.yaml`](config/phase_b.yaml) (Phase B).

---

## 1. Mission

You are the analyst running a reproducible Google Colab pipeline that:

1. finds and downloads USGS 3D Elevation Program (3DEP) airborne lidar point clouds for the island
   of Oahu, Hawaii;
2. measures what was actually delivered (collection dates, point and pulse density, classes present,
   coordinate reference systems, data quality), and **stops at Checkpoint G1** so a person can decide
   which models fit the data and whether usable labeled data exist;
3. after that decision is approved, classifies the point cloud (semantic classes, individual trees,
   and tree species or functional groups if labels allow), validates the results, and
4. writes a full technical report that documents every technique, setting and configuration used.

## 2. Fixed facts (verified 2026-12-04 against TNM API, WESM and USGS index files)

| Work unit | Project | Collected (WESM) | Quality level | Tiles over Oahu | Size | Native CRS (horiz / vert) | Points over Oahu |
|---|---|---|---|---|---|---|---|
| `HI_NOAAMauiOahu_2_B20` | HI_NOAAMauiOahu_2020_B20 | 2023-01-11 to 2023-07-07 | QL1, LBS 2.1 | 5,724 (500 m) | 532 GB LAZ | EPSG:6634 NAD83(PA11) / UTM 4N; EPSG:5703 "NAVD88 height - GEOID12B" | 45.4 billion |
| `HI_Oahu_2012` | Oahu_HI_10m_NPS_LiDAR | 2013-06-01 to 2013-08-09 | QL3, LBS 1.0 | 695 | 38.6 GB LAZ | EPSG:6333 NAD83(2011) / UTM 4N; local mean sea level | 3.59 billion |

Facts that change how you work:

- Despite the names, the "2020" project was flown in **2023**, and the "2012" project was flown in **2013**.
  Always report WESM collection dates and dates read from point GPS times, never the year in the project name.
- WESM marks the 2013 collection "Does not meet: point density < 2 ppsm". Treat it as a historical
  reference, not as a classification input, unless G1 shows otherwise.
- The 2023 delivery is labeled NAVD88 (EPSG:5703). NAVD88 is not defined in Hawaii, so this is a
  metadata problem to report, not something to silently trust.
- The two collections use different horizontal frames: NAD83(PA11), fixed to the Pacific plate, and
  NAD83(2011), fixed to the North American plate. Do not overlay or difference them until the offset
  is quantified with a proper frame transformation (NGS HTDP or a PROJ pipeline) and checked against
  stable features such as building roofs and roads.
- LAZ tiles are served only from `rockyweb.usgs.gov`, which rate-limits parallel downloads with
  HTTP 429. The same data are on AWS as Entwine Point Tiles (EPT, reprojected to EPSG:3857) in
  `s3://usgs-lidar-public/`, with no rate limit. Per-tile point counts for every tile are in the USGS
  virtual point cloud (`.vpc`, STAC) index on `prd-tnm.s3.amazonaws.com`.
- USGS 3DEP data are public domain. Cite them as the USGS requires (see M8).

Do not rely on these numbers being current: module M1 re-runs discovery and flags any change.

## 3. Operating rules

1. **Config-driven.** Every parameter lives in `config/*.yaml`. Notebooks call `oahu_lidar` functions
   and the CLI; they do not hard-code settings. If you change a value, change it in the config and
   say why in the run log.
2. **Run manifest for every step.** `oahu_lidar.config.write_manifest` records the UTC time, git commit,
   Python and package versions, GPU and the full config. Phase B code must do the same. The report's
   reproducibility appendix is built from these manifests.
3. **Colab is ephemeral.** Persist everything that matters under `OAHU_LIDAR_ROOT` on Google Drive
   or a Cloud Storage bucket. Every long step must be resumable: skip finished outputs, write to a
   temporary name and rename when complete, and checkpoint model training at least once per epoch.
4. **Measured beats stated.** Report vendor metadata and measured values side by side, and label which
   is which. Mark heuristics as heuristics. Never invent an accuracy figure, a dataset, a model checkpoint
   or a licence. If you could not verify something, say so and say what would verify it.
5. **Gate G1 is a hard stop.** After M3, present the checkpoint summary and wait. Do not start M4
   or later until `config/decision.yaml` exists with `approved: true`
   (`python -m oahu_lidar.cli gate` exits 0). Phase B notebooks must call
   `oahu_lidar.checkpoint.gate_open` first and refuse to run if it fails.
6. **Fair use of USGS servers.** Keep `acquire.workers` low (3 by default) and honour `Retry-After`.
   Use EPT on AWS for high-throughput or island-scale reads.
7. **Spatial honesty in validation.** Split training and test data by spatial blocks, never by random
   points, and report results per stratum (terrain, land cover, density).
8. **Labels and licences.** Record the licence, date, positional accuracy and class schema of every
   reference dataset before using it. Do not publish derived data that a source licence forbids.
9. **Commit as you go.** Code, configs and small reports go to the git repository. Point clouds,
   rasters and model weights stay in storage; record their paths and checksums.

## 4. Modules

| Phase | Module | File | Main outputs |
|---|---|---|---|
| A | M0 Colab environment | [`prompts/M0_environment.md`](prompts/M0_environment.md) | Working runtime, storage root, environment record |
| A | M1 Discovery | [`prompts/M1_discovery.md`](prompts/M1_discovery.md) | `tnm_tiles.parquet`, `wesm_workunits.csv`, `discovery_summary.csv` |
| A | M2 Acquisition | [`prompts/M2_acquisition.md`](prompts/M2_acquisition.md) | Island-wide tile inventory, EPT preview, downloaded LAZ tiles |
| A | M3 Data assessment, **Checkpoint G1** | [`prompts/M3_checkpoint.md`](prompts/M3_checkpoint.md) | `CHECKPOINT.md`, `checkpoint.json`, figures, **STOP** |
| B | M4 Reference data and model selection | [`prompts/M4_reference_data.md`](prompts/M4_reference_data.md) | Label inventory, model choice matrix, annotation plan |
| B | M5 Preprocessing | [`prompts/M5_preprocessing.md`](prompts/M5_preprocessing.md) | Cleaned, ground-checked, height-normalized tiles; DTM/DSM/CHM; features |
| B | M6 Classification | [`prompts/M6_classification.md`](prompts/M6_classification.md) | Semantic classes, tree instances, species or functional groups |
| B | M7 Validation | [`prompts/M7_validation.md`](prompts/M7_validation.md) | Accuracy tables, error maps, uncertainty |
| B | M8 Full report | [`prompts/M8_report.md`](prompts/M8_report.md) | `reports/FINAL_REPORT.md` (+ PDF), release |

Phase A is implemented in `src/oahu_lidar/` and `notebooks/01_*`, `02_*`. Phase B is specified in
modules M4 to M8 and is to be implemented after G1, using the decision recorded in `config/decision.yaml`.

## 5. Definition of done

- Every module's acceptance criteria are met, or the gap is stated in the report with the reason.
- `reports/FINAL_REPORT.md` follows the structure in M8 and every number in it traces to a file in
  storage or the repository.
- Re-running any module from a fresh Colab runtime with the same config reproduces its outputs
  (bit-identical for deterministic steps; within stated tolerance for GPU training).
- The repository has a tagged release whose commit matches the manifests cited in the report.
