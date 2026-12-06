# C6 reference labels: protocol

The sample is drawn once, by `python -m oahu_lidar.canopy.cli accuracy --action sample`, with seed
`accuracy.seed` = 20260101.
- **Domains:** U13, S13 minus U13, and Oahu outside S13.
- **Strata:** map canopy, edge, and non-canopy at h_min = 3 m.
- **Size:** 1,200, 600 and 600 points, with at least 100 per stratum.
- **Record:** `canopy/accuracy/design.json` holds the allocation and the expected SE.

## What each interpreter sees

One chip per point (`canopy/accuracy/chips/`), named by a random id that carries no stratum or domain.
- **Top row, 2023:** NAIP true colour and colour infrared (date in the title), the 2023 CHM, and a W-E
  lidar profile through the point (±0.75 m). Ground returns are brown and other returns green.
- **Bottom row, 2013:** the 2013 CHM and profile. No 2013 imagery was found (C1/C2), so 2013 is judged
  from lidar alone.
- **Title:** the CHM at the point for both years.
- **Not shown:** the map.

## Rules (from the pilot, including what the human audit corrected)

- **What to label:** what covers the point seen from above.
  - In 2023, NAIP decides what the object is and the lidar decides whether it is there. Where they
    disagree because of the date gap, 2023 lidar wins.
  - In 2013, the CHM and the profile decide.
- **A crown overhanging a roof is `tree`.** In the pilot, both AI interpreters wrongly called these
  "building", and the person corrected 19 of 22.
- **Tall grass, cane or reeds are `tall_herbaceous`**, even at 3-4 m (guinea grass and California
  grass in valleys and wetlands).
- **`tree`:** woody vegetation at least about 2 m tall, including hedges and dry or leaf-off scrub.
  **`palm`:** star-shaped crowns.
- **2013 classes:** `tree`, `palm`, `building`, `other_structure`, `low_or_ground`, `water`, `unsure`.
  - Use the profile shape: crowns are irregular and multi-layered; roofs are flat or pitched planes.
  - The 2023 row may help say what an object is, if the same object is clearly present in both years.
- **Confidence for each year:** high, medium or low.
- **Reference height:** the 2023 production CHM at the point gives the threshold for 2 / 3 / 5 m; the
  interpreter decides only what the object is.

## Who labels

1. **Two independent AI interpreters, `claude_a` and `claude_b`.** Each is a set of fresh Claude
   subagents with these rules and the chip sheets. Each labels every point blind to the map, to the
   other interpreter and to any result.
2. **A person audits, using `tools/label_points_c6.html`,** on `canopy/accuracy/chips_audit/` (built by
   `--action audit`). Their export is saved here as `labels_<initials>.csv`.
   - The audit set contains:
     - every point where the two AI interpreters disagree on tree-or-not in 2023 or 2013, or either
       marked `unsure`;
     - every point where both agree with each other but not with the map at 3 m;
     - a random 5% of the rest (seed 20261206).
   - The person is not told which group a point is in.
3. **Reference label:**
   - the person's label where they made one;
   - otherwise the agreed AI label (on the remaining points the two AIs agree by construction).
   - The random 5% estimates how often the agreed AI labels are wrong where nobody checked. The
     results report that residual rate and what it would do to the estimate.
