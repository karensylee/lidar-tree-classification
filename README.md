# Oahu 3DEP lidar: acquisition, data checkpoint and classification on Google Colab

A modular goal prompt and a working Colab pipeline for downloading USGS 3D Elevation Program (3DEP)
airborne lidar for Oahu, assessing it at a hard checkpoint, and then classifying it (semantic classes,
individual trees, and species or functional groups where labels allow).

| Start here | What it is |
|---|---|
| [`GOAL_PROMPT.md`](GOAL_PROMPT.md) | Master prompt: mission, verified facts, rules, module order, definition of done |
| [`prompts/M0`](prompts/M0_environment.md) to [`M8`](prompts/M8_report.md) | One prompt per module, each runnable on its own |
| [`docs/TECHNIQUES.md`](docs/TECHNIQUES.md) | Every technique and setting, with the reason for each value |
| [`docs/LABELED_DATA.md`](docs/LABELED_DATA.md) | Candidate labels, reference data and pretrained models |
| [`config/oahu.yaml`](config/oahu.yaml), [`config/phase_b.yaml`](config/phase_b.yaml) | All settings, machine-readable |
| [`notebooks/`](notebooks/) | Colab notebooks for Phase A |

## Second goal: Honolulu tree canopy update

[`CANOPY_GOAL.md`](CANOPY_GOAL.md) and modules [`prompts/canopy/C1`](prompts/canopy/C1_baseline.md)
to [`C9`](prompts/canopy/C9_report.md) set out a workflow to update the City's tree canopy assessments
(UVM 2010: 20% of the urban zone; 2013: 19%, and 23% of the whole study area) using the 2023 QL1 lidar
and 2021-2023 NAIP imagery.

- **Comparable:** the update uses the same extents and denominators as the 2010 and 2013
  assessments.
- **Bridged:** the method is rerun on the 2013 lidar, so method change is separated from real change.
- **Accuracy-assessed:** results come with area-adjusted 95% confidence intervals.
- **Checkpoint:** a hard stop (C-G, `python -m oahu_lidar.cli canopy-gate`) comes before the
  island-wide run.
- **Settings:** [`config/canopy.yaml`](config/canopy.yaml).
- **Reproduce:** [`REPLICATION.md`](REPLICATION.md).

**Status (2026-12-05): stopped at Checkpoint C-G.**
- **C1 baseline:** [`reports/canopy/BASELINE.md`](reports/canopy/BASELINE.md).
  - The urban zone is confirmed as the State Land Use Urban district.
  - The hub's 2013 parcel `TC_ID` join is broken; fixed by joining to the 2010 geometry with area
    checks.
- **C4 pilot (16 blocks):** [`reports/canopy_checkpoint/CHECKPOINT.md`](reports/canopy_checkpoint/CHECKPOINT.md).
  - On 7,015 bridge parcels, UVM 2013 maps 14.8% canopy. Our 2013 lidar method maps 10.1% and the
    Hawaiʻi Tree Canopy Viewer 9.6%.
  - With the method held constant, canopy on these parcels changed by only about −0.3 to +0.2
    percentage points from 2013 to 2023.
  - The 800 pilot points are labelled, provisionally, by two independent AI interpreters (97.8%
    agreement on tree-or-not), pending a human audit
    ([`labels/PROTOCOL.md`](reports/canopy_checkpoint/labels/PROTOCOL.md)).
    - The production map is precise (97% user's accuracy) but misses about a fifth of the canopy
      (79% producer's accuracy at 3 m).
    - Lidar at 2013 density misses more, which may explain part of the gap to UVM.
  - Waiting for the decision file.

## Workflow

```
Phase A (implemented)                                    Phase B (specified; built after G1)
M0 Colab env -> M1 discovery -> M2 acquisition -> M3 QC  ||  M4 labels+models -> M5 preprocess -> M6 classify -> M7 validate -> M8 report
                                                   Checkpoint G1: STOP
                                     config/decision.yaml with approved: true opens the gate
```

## Data (verified 2026-12-04)

| Work unit | Flown | QL | Tiles over Oahu | Size | Points |
|---|---|---|---|---|---|
| `HI_NOAAMauiOahu_2_B20` | 2023-01-11 to 2023-07-07 | QL1 | 5,724 | 532 GB | 45.4 billion |
| `HI_Oahu_2012` | 2013-06-01 to 2013-08-09 | QL3 (fails 2 pts/m² per USGS) | 695 | 38.6 GB | 3.6 billion |

The project names say 2020 and 2012; the flights were in 2023 and 2013.

## Run Phase A in Colab

1. Open `notebooks/01_discover_acquire.ipynb` in Colab (File > Open notebook > GitHub). Runtime: CPU, High-RAM.
2. Run all cells, then `notebooks/02_checkpoint.ipynb`. Review `reports/checkpoint/CHECKPOINT.md`.
3. Copy `config/decision.template.yaml` to `config/decision.yaml`, fill it in, set `approved: true`, commit.

Or from any shell:

```bash
pip install -e .
export OAHU_LIDAR_ROOT=/path/to/storage
python -m oahu_lidar.cli phase-a      # discover, inventory, ept, acquire, qc, checkpoint
python -m oahu_lidar.cli gate         # exit 0 only after the decision is approved
```

## What Phase A measures

- **Island-wide, without downloading points:** per-tile point counts and density for all 6,419 tiles
  (USGS VPC/STAC index), and an EPT preview of the whole island for an acquisition-date map.
- **In detail, on a stratified sample** (one tile per ~6 km cell, 59 tiles from 2023, 60 from 2013):
  pulse, point and ground density; share of cells meeting each quality level; flight days from GPS
  time; class shares (LAS-version aware); withheld and overlap flags; flight lines; scan angle;
  intensity range; canopy cover and height; first-return density inside canopy, which places the
  data in a model-suitability band.
- Sample tiles are rebuilt at full resolution from EPT on AWS (fast) and returned to their native CRS;
  tested identical to the original LAZ. The original LAZ from rockyweb is an option (`acquire.source: laz`).

## Pilot run (2 x 2 grid, 8 tiles; not the checkpoint)

A small end-to-end test on 2026-12-04 already showed what the checkpoint will need to weigh:

- 2023 (4 tiles): median pulse density 12.2 pts/m² on land, 90% of 5 m cells at or above QL1's
  8 pts/m²; canopy first-return density 9.5 pts/m², on the low edge of the 8-30 band; flown on at
  least 27 days island-wide (EPT preview), mostly January to March with July reflights.
- 2013 (4 tiles): median pulse density 1.6 pts/m², ground missing in 46% of 5 m cells; area-based
  work only.
- Neither delivery has vegetation or building classes (2023: unclassified, ground, noise, water only),
  so all vegetation classification is new work.
- The 2023 vertical CRS is labelled NAVD88, which does not exist in Hawaii; the 2013 data use a
  different horizontal frame (NAD83(2011) vs NAD83(PA11)) and LAS 1.2 project-specific class codes.

## Repository layout

```
GOAL_PROMPT.md            master prompt (lidar classification)
CANOPY_GOAL.md            master prompt (Honolulu canopy update)
prompts/                  module prompts M0-M8; prompts/canopy/ C1-C9
config/                   oahu.yaml, phase_b.yaml, canopy.yaml, decision templates
src/oahu_lidar/           discover, acquire, qc, checkpoint, cli, config (manifests)
notebooks/                01_discover_acquire, 02_checkpoint
docs/                     TECHNIQUES.md, LABELED_DATA.md
reports/templates/        FINAL_REPORT_TEMPLATE.md, CANOPY_REPORT_TEMPLATE.md
tests/                    unit tests (pytest)
```

Point clouds, rasters and model weights stay in `OAHU_LIDAR_ROOT` (Drive or Cloud Storage), never in git.

## Data citation

U.S. Geological Survey, 3D Elevation Program lidar point cloud data, work units
`HI_NOAAMauiOahu_2_B20` and `HI_Oahu_2012`, accessed via The National Map and the USGS 3DEP
Entwine Point Tile collection on AWS. USGS data are public domain.
