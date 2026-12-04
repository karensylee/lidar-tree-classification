# M4: Reference data and model selection (after G1)

**Purpose:** turn the checkpoint decision into a concrete plan: which labels, which models, which
study blocks, which splits.

## Preconditions

- `python -m oahu_lidar.cli gate` exits 0. Read `config/decision.yaml`; it overrides defaults here.

## Inputs

- `reports/checkpoint/checkpoint.json`, `config/decision.yaml`, [`docs/LABELED_DATA.md`](../docs/LABELED_DATA.md).

## Tasks

1. **Fix the class schema** for each target the decision approved:
   - Semantic (point level): ground (2), low vegetation (3), medium vegetation (4), high vegetation (5),
     building (6), water (9), bridge deck (17), noise (7/18), other (1). Height bands for 3/4/5 are in
     `config/phase_b.yaml` (`semantic.veg_height_bands`).
   - Trees (instance level): tree ID per point and crown polygon per tree, for trees at least
     `itd.min_height_m` tall.
   - Species or functional groups (object level): agree a hierarchical scheme, for example
     native vs non-native, then genus or species where labels exist (for instance *Metrosideros*,
     *Acacia koa*, *Falcataria moluccana*, *Psidium cattleianum*, *Eucalyptus*, *Samanea saman*,
     *Prosopis pallida*, *Leucaena leucocephala*). Classes with too few labels merge upward.
2. **Assess every candidate label source** in `docs/LABELED_DATA.md` that the decision names. For each:
   download or request it, record the fields listed in section C there, overlay a sample on the 2023
   CHM and NAIP to measure positional offset, and count labels per class inside the lidar footprint.
   Write `reports/reference_data_assessment.md`.
3. **Select study blocks.** Stratify Oahu by land cover (C-CAP or a G1 CHM/cover map), terrain (slope
   bins, Koʻolau vs Waiʻanae vs central plain), rainfall zone (windward/leeward) and density band.
   Choose blocks of `blocks.size_m` (default 250 m) for annotation and testing. Assign whole blocks to
   train, validation or test; buffer test blocks by `blocks.buffer_m` from training blocks.
4. **Annotation plan.** Points to label per block and class, tools (CloudCompare, or a web labeller
   that reads LAZ), annotator instructions with examples, a 10% double-labelled subset to measure
   agreement. Labels are stored as LAZ with an extra dimension, never by overwriting `Classification`.
5. **Model choice matrix.** For each target, choose a baseline and a main model from
   [`docs/TECHNIQUES.md`](../docs/TECHNIQUES.md) section 5, justified by the G1 density band, label
   count and compute. For any pretrained model, confirm the weights download, the licence, and that
   inference runs on one Oahu block before committing.
6. **Compute budget.** Estimate GPU hours for training and island-wide inference from a timed run on
   one block; record it in the plan.

## Outputs

- `reports/reference_data_assessment.md`, `reports/model_plan.md`
- `config/phase_b.yaml` updated (schema, blocks, model choices), `metadata/blocks.gpkg` (or parquet)
- Annotation guide `docs/ANNOTATION_GUIDE.md`

## Acceptance criteria

- Every label source used has licence, date, accuracy and schema recorded.
- Train, validation and test blocks are spatially disjoint and cover every stratum.
- Each target has a baseline model and a main model with a stated reason.
