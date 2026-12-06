# Pilot interpretation labels: protocol and provenance

## Who labelled

`labels_claude.csv` (800 points) was labelled on 2026-12-05 by an AI interpreter, Claude Opus 5.5
(`claude-opus-5-5`), at the project owner's request, in place of the two human interpreters the protocol
asked for. **No person has labelled these points yet.** Treat the labels as provisional until the audit
below is done.

## What the interpreter saw

Only the chips in `canopy/pilot/chips_all/` (made by `pilot.interpretation_points`). Each chip is a 40 m
window around the point with three panels:
- NAIP true colour (December 2022 to January 2023 in these blocks);
- NAIP colour infrared;
- 2023 lidar canopy height model (0 to 20 m), plus the CHM value at the point in the title.

The interpreter did not see the canopy map, the sampling stratum (map canopy or not) or any other
variant. Chips were read in point-id order, six per sheet.

## Rules applied

- **What is labelled:** what covers the point when seen from above in 2023.
- **When NAIP and the CHM disagree:** for example a crown visible in NAIP with CHM 0, which happens
  through misregistration or change between the imagery and the flight. The 2023 lidar decides whether
  something is there. NAIP and the infrared decide what it is.

| Label | Used for |
|---|---|
| `tree` | Woody vegetation at the point with CHM ≥ about 2 m. Includes hedges and tree rows, dry thickets, and leaf-off kiawe and haole koa (grey in NAIP, woody in the CHM) |
| `palm` | Star-shaped crowns |
| `shrub_lt2m` | Woody or mixed low vegetation, CHM below 2 m |
| `tall_herbaceous` | Non-woody vegetation: wetland grass and marsh, open grassland |
| `ground_pavement` | Roads, parking (including parked cars), sidewalks, bare soil, lawns and low grass, shadowed ground |
| `building` | Roofs, including roof edges and eaves next to trees |
| `other_structure` | Utility and transmission wires, elevated freeway decks, lattice or frame structures, walls |
| `water` | Water |
| `unsure` | Not decidable from the chip (5 points); dropped from accuracy |

- **Height class:** recorded from the CHM value at the point. The accuracy step uses that CHM value
  directly, so the height bins do not matter.
- **Confidence:**
  - `high`: unambiguous.
  - `medium`: crown edges, small trees between houses, shadow.
  - `low`: the point sits on a boundary, or NAIP is too dark to tell.
- **Counts:** 455 high, 287 medium, 58 low.

## Limitations

1. The interpreter is a model, not a person, and has not been checked against field data.
2. The interpreter also wrote the canopy method. The labels were made blind to the map, but with
   knowledge of the method's typical failures (wires, roof edges, shadow).
3. The reference height is the same 2023 CHM the map uses. The labels test *what* the object is, not
   the lidar height itself.
4. Crown-edge points are judged at about 0.5 m from a 40 m window, so edge calls carry most of the
   uncertainty. Agreement with the map is 98% on high-confidence labels and 77% on low-confidence ones.

## Audit by a person (recommended before the labels are used for decisions)

`audit_points.csv` lists 100 points: all 44 where map and label disagree at 3 m, and 56 random
agreements (seed 20261205).

- **Chips:** copied, blind and sorted by id, to `canopy/pilot/chips_audit/`.
- **Labelling:** label them with `tools/label_points.html` and save the export here as
  `labels_<initials>.csv`.
- **Do not open `audit_points.csv` before labelling:** its `group` column says which points are
  disagreements.
- **Recompute:** `python -m oahu_lidar.canopy.cli labels`. Where a person and the AI both labelled a
  point, the person's label is used, and the report gives their agreement.
