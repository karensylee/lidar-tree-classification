# M3: Data assessment and Checkpoint G1 (hard stop)

**Purpose:** measure what was delivered, so a person can choose models and look for labeled data
before any classification work is done.

## Inputs

- M1 and M2 outputs; `config/oahu.yaml` `qc.*`.

## Tasks

1. `python -m oahu_lidar.cli qc` computes per-tile statistics on every downloaded tile, in parallel:

   | Metric | Definition |
   |---|---|
   | Pulse density (p05, p50, p95, mean) | First returns per m² on `qc.density_cell_m` (5 m) cells, excluding classes 7, 9, 18 and withheld points; only cells with at least one valid point ("land cells") count. First returns stand in for pulses. |
   | Point density | All valid returns per m², same cells. |
   | Ground density, ground void fraction | Class 2 points per m²; share of land cells with no ground point. Drives DTM quality under canopy. |
   | Share of cells meeting QL thresholds | Share of land cells whose pulse density is at least 8 (QL0/QL1), 2 (QL2), 0.5 (QL3) pts/m². |
   | Acquisition dates | Distinct UTC days from adjusted standard GPS time (`GPS epoch 1980-01-06 + t + 1e9 s`). Not derivable when the file stores GPS week time. |
   | Classes | Share of points per ASPRS class code. |
   | Flags | Withheld, overlap (LAS 1.4), flight lines (point source IDs), scanner channels. |
   | Returns | Share of pulses with more than one return; maximum returns per pulse. |
   | Geometry | 95th percentile absolute scan angle. |
   | Intensity | Median, 99th percentile, maximum (reveals 8-, 12- or 16-bit scaling). |
   | Canopy structure (provisional) | Height above ground from a 1 m minimum-of-ground grid filled by nearest neighbour; canopy cover (share of first returns above 2 m), CHM p50/p95/max, first-return density inside canopy cells, all-return points per m² of canopy. |

2. `python -m oahu_lidar.cli checkpoint` assembles `reports/checkpoint/CHECKPOINT.md`,
   `checkpoint.json` and figures:
   - map of all-return density for every tile (from the inventory);
   - pooled histograms of cell pulse density and canopy height per work unit;
   - EPT preview map coloured by acquisition day, and class fractions;
   - automatic findings: vertical datum problems, missing vegetation or building classes, density below
     the stated QL, multi-day acquisition, multi-year collections;
   - a heuristic model-suitability band from canopy first-return density (see
     [`docs/TECHNIQUES.md`](../docs/TECHNIQUES.md) section 4).

3. Check the numbers before you present them:
   - inventory density (whole tile area, including water) should be at or below the measured land-cell
     density; a large gap means many coastal or void tiles;
   - measured dates should fall inside the WESM collection window;
   - if a tile errored, read the error and say whether it is a data or a code problem.

4. **Present the checkpoint and stop.** Post in chat:
   - one table per work unit: collection window (WESM) and measured flight days, QL stated and measured
     pulse density (median, p05), point density, ground density and void share, classes present,
     CRS, flags, canopy cover and height;
   - the automatic findings and anything you noticed yourself;
   - a **preliminary** recommendation: which classification targets the data support, which model
     tracks fit the density band, and which label sources in
     [`docs/LABELED_DATA.md`](../docs/LABELED_DATA.md) look worth checking;
   - the decisions the user must make (listed at the end of `CHECKPOINT.md`).

   Then wait. Do not start M4. The user (or you, on the user's explicit instruction) copies
   `config/decision.template.yaml` to `config/decision.yaml`, fills it in and sets `approved: true`.

## Known limitations (state them in the checkpoint)

- Height above ground here is provisional: it trusts the vendor ground class and a 1 m minimum grid.
  M5 recomputes it properly.
- The default sample is about 1% of 2023 tiles. Island-wide statements about density come from the
  inventory (counts only); detailed statements come from the sample and carry sampling error.
- First returns approximate pulses; multi-channel sensors and overlap make this imperfect.

## Outputs

- `qc/tile_stats.parquet`, `qc/histograms.npz`
- `reports/checkpoint/CHECKPOINT.md`, `checkpoint.json`, `figures/*.png`
- Copy `CHECKPOINT.md` and figures into the repository under `reports/checkpoint/` and commit.

## Acceptance criteria

- Every downloaded tile has a QC row (or a reported error).
- Each work unit has measured density, classes, dates (or the reason they are unavailable) and canopy metrics.
- `python -m oahu_lidar.cli gate` exits 2 (closed) until the decision file is approved.
