# Pilot interpretation labels: protocol and provenance

## Who labelled

`labels_claude.csv` (800 points) was labelled on 2026-12-05 by an AI interpreter, Claude Opus 5.5
(`claude-opus-5-5`), at the project owner's request, in place of the two human interpreters the protocol
asked for.

`labels_claude_b.csv` (800 points) is a second, independent AI interpretation.
- **Who:** a fresh Claude subagent that had not seen the first labels or any results.
- **Instructions:** the same rules and chip sheets. It was told not to open the report folder, the
  sampling strata or the rasters, and it reported opening only the chip sheets and its own output.
- **Agreement:** the two agree on the exact label at 92.1% of points, and on tree-or-not at 97.8%
  (Cohen's kappa 0.95). All 18 tree-or-not disagreements are points on a roof edge under or beside a
  crown.

`labels_anon.csv` (111 points) is the human audit, labelled on 2026-12-06 with
`tools/label_points.html`. Where it exists it is the reference.
- **Random points (55):** the person agrees with the AI labels on tree-or-not 96% of the time.
- **Points where map and AI disagreed (44):** the person sided with the map on 29.
  - The AIs had labelled crowns overhanging roofs as "building". The person labelled 19 of those 22
    as tree or palm.
  - The person labelled 6 AI "tree" points as tall herbaceous cover.
- **Where it leaves the AI labels:** on the points no person checked, they are a fair reference. On
  roof-and-crown edges they are biased toward "building".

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

## Audit by a person (done 2026-12-06, `labels_anon.csv`)

`audit_points.csv` lists 111 points (seed 20261205):
- all 44 where the map and the first labels disagree at 3 m;
- 11 more where the two AI interpreters disagree on tree-or-not (or one marked `unsure`);
- 56 random others.

- **Chips:** copied, blind and sorted by id, to `canopy/pilot/chips_audit/`.
- **Labelling:** label them with `tools/label_points.html` and save the export here as
  `labels_<initials>.csv`.
- **Do not open `audit_points.csv` or the AI label files before labelling:** the `group` column says
  which points are disagreements.
- **Recompute:** `python -m oahu_lidar.canopy.cli labels`.
  - Where a person labelled a point, their label is used. Otherwise `claude` is used, then `claude_b`.
  - The report gives every pairwise agreement and the accuracy against each interpreter and against
    the consensus.
