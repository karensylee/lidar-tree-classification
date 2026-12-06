# Checkpoint C-G: Honolulu canopy pilot and 2013 bridge

Run 2026-12-05 (`python -m oahu_lidar.canopy.cli pilot`, then `checkpoint`). Every number is from
[`TABLES.md`](TABLES.md), `bridge.json` and `blocks_summary.csv` in this folder. The pilot covers 16
blocks of 1 km² across ten landscape strata inside the 2013 study area (`S13`).

**Status: stopped at the gate.**
- All 800 development points are labelled. A person audited 111 of them on 2026-12-06
  ([`labels/PROTOCOL.md`](labels/PROTOCOL.md)).
  - **Who labelled what:** two independent AI interpreters labelled all 800. The person labelled
    every disputed point: all 44 where map and AI disagreed, all 11 where the two AIs disagreed, and
    56 random others.
  - **Which labels count:** the person's labels are used wherever they exist, so every disputed
    point carries a human label.
  - **Agreement:** on the random points, the person agrees with the AI labels on tree-or-not 96% of
    the time. On disputed points the person mostly sided with the map (section 1, finding 5).
- Accuracy results: [`ACCURACY_TABLES.md`](ACCURACY_TABLES.md) (section 1, finding 5).
- The island-wide run waits for `config/canopy_decision.yaml`.

## 1. Headline findings

1. **UVM's 2013 canopy cannot be reproduced by two independent methods.**
   - On the 7,015 parcels with full 2013 lidar coverage, UVM 2013 reports **14.8%** canopy.
   - Our method on the 2013 lidar gives **10.1%** at a 2 m threshold. Per parcel, r = 0.83: high
     agreement on *where* canopy is, but about 4.7 percentage points (pp) less of it.
   - The Hawaiʻi Tree Canopy Viewer (EarthDefine, imagery to 2020), a third method, gives **9.6%**
     on the same parcels.
   - UVM's land cover maps more canopy than both. Its height threshold and minimum mapping unit were
     never published.
   - **Revised after the labels (finding 5):** our lidar maps also under-map canopy somewhat. At
     2 m, the 2023 lidar thinned to 2013 density (B, the same rule as the 2013 map) finds 77% of the
     canopy and maps 19.0% against a reference of 21.8%.
   - If the 2013 map (C) misses as much, the true 2013 canopy on these parcels is nearer 11.5%. That
     would close about a third of the 4.7 pp gap to UVM. This is an inference: the 2013 map itself
     cannot be checked against 2023 labels.
   - Most of the gap therefore remains UVM's method: more generous mapping of crowns, shrubs and edges,
     which the C1 data request could confirm.
   - **Consequence:** a new estimate compared directly with "19% in 2013" will show a fall of about
     a third that is mostly method, not trees.
2. **With the method held constant, canopy on these parcels barely changed from 2013 to 2023.**
   - Same-method change is **+0.2 pp at 2 m and −0.3 pp at 3 m**. That compares 2013 lidar with 2023
     lidar thinned to the 2013 density, using the same height-and-cover rule.
   - This is on the bridge parcels only, not yet a city-wide figure.
   - It varies by place:
     - **Gains** in new subdivisions as street trees grow: Ewa Gentry +3.9 pp, Hoʻopili +1.9 pp at
       2 m.
     - **Large apparent gains** on dry leeward and steep slopes: Makakilo +8.9, Diamond Head +12.2,
       Pālolo +10.2 pp. These need caution. The 2013 lidar was flown in June to August (dry season)
       and the 2023 lidar mostly January to March (wet season). Drought-deciduous kiawe and haole koa
       carry fewer leaves in summer, so part of this is phenology.
3. **Density alone moves the numbers.**
   - Full-density 2023 lidar maps **3.7 pp more** canopy than the same data thinned to 2013 density
     (2 m threshold; 2.7 pp at 3 m).
   - Any change estimate must be density-matched, as here.
4. **The production method (A) is more conservative than height alone.**
   - At 2 m, A maps 3.0 pp less than the 2023 height-and-cover rule (D). A requires NDVI or
     structural evidence, so height-only false positives (roof edges, poles, structures) are removed,
     but so may be some real trees.
   - The labels (finding 5) say A is the more accurate map point by point: at 3 m, user's accuracy
     99% against 88%, and producer's 86% against 88%.
   - D's total is close to the reference only because its false positives and misses cancel.
5. **Accuracy at the labelled points** (794 points; human labels on all 111 audited points).
   - Method: stratified by block and map class, weighted by land area, 95% CI. Details in
     [`ACCURACY_TABLES.md`](ACCURACY_TABLES.md).

   | Map at 3 m | Map canopy | Reference canopy | User's | Producer's |
   |---|---|---|---|---|
   | A, production | 16.5% | 19.1 ± 1.5% | 99 ± 1% | 86 ± 7% |
   | D, height rule, full density | 19.0% | 19.1% | 88 ± 6% | 88 ± 5% |
   | B, height rule, 2013 density | 17.0% | 19.1% | 92 ± 6% | 82 ± 6% |

   - **A is precise and moderately conservative.** At 3 m it finds 86% of the canopy, at 2 m 83%,
     at 5 m 80%. False canopy is rare: user's accuracy is 96-100% at every threshold.
   - **The human audit corrected a shared AI bias.** Both AI interpreters called crowns overhanging a
     roof "building". The person labelled 19 of those 22 points tree or palm: seen from above, an
     overhanging crown is canopy.
     - The map was right on those points.
     - The person also judged 6 points the AIs called tree to be tall herbaceous cover: tall grass or
       cane in Kalihi Valley, Makakilo, Diamond Head and Waipahu.
     - Before the audit, the AI-only figures were user's 97% and producer's 80%.
   - **Omission (13 points at 3 m):**
     - NDVI failed in 8, 5 of them with lidar structure present. Three are tall trees in lower Mānoa
       under very dark NAIP that the dark-imagery test (RGB ≤ 45) did not flag.
     - NDVI and structure both passed in 4 more, which were removed by the crown-edge filters.
   - **Commission (6 points):** 3 roofs, 2 tall herbaceous, 1 structure.
   - **Accepting structure without NDVI off roofs:** rejected. At the labelled points it would add 8
     non-trees for 5 trees.
   - **Possible fix still worth testing:** a per-block, or looser, dark-imagery threshold, which would
     let structure count under shadowed NAIP.
   - **Consequence for the headline number:** report the C6 stratified estimate (Olofsson), not the
     raw map count. On these blocks the map count is 2.6 pp below the reference at 3 m, and 2.9 pp
     below at 2 m.

## 2. What the pilot fixed along the way (all in `method.py`, with tests)

| Problem found | Evidence | Fix |
|---|---|---|
| A fixed NDVI cut-off (0.20) rejected most trees | Lidar-certain tree cells: median NDVI 0.16-0.19; only 41-47% passed 0.20 | Per-block threshold from lidar-certain trees vs roofs (Youden's J): −0.08 to 0.08 in the pilot; 82-94% of tree cells and 1-3% of roof cells pass |
| Utility wires and roof edges mapped as canopy | Thin straight lines along streets in every block | First-return cover ≥ 0.5 in a 3 × 3 neighbourhood; thin-and-elongated object filter; 1 m roof buffer; structure alone not accepted where NAIP is present and bright |
| NAIP misregistered | NIR vs lidar intensity offsets 0.1-1.2 m, consistent direction | Per-block shift applied when the correlation peak is ≥ 0.3 and the shift ≤ 2 m. Rejected in Kalihi (r = 0.06), Diamond Head (r = 0.20) and Pālolo (r = 0.23), where NAIP was left as published |
| 2013 coverage gaps counted as "no canopy" | Kalihi block only 53% covered by 2013 lidar; lower Mānoa 78% | Per-epoch data mask; bridge parcels need ≥ 95% 2013 coverage (138 parcels dropped) |
| 2013 structure evidence not comparable | Persistent tree cells passed the structure test 41-48% of the time in 2013 against 100% in 2023 (fewer multi-return pulses) | Bridge variants use one identical rule: height + first-return cover, roofs excluded |
| 2013 classes 17/18 undefined (LAS 1.2) | Class 18 at ground level, 17 above; flight line only in 17/18 | 18 treated as ground, 17 kept |
| 2023 class 18 is 39% of points in Kakaʻako | Median 139 m above sea level over 2 m ground, low intensity, all withheld | Correctly excluded as high noise |
| Point TIN took hours on 1 km blocks | SciPy brute-force search outside the hull | Perimeter ring and local coordinates: 37 s per block |

## 3. Registration (every block)

- **2013 vs 2023 horizontally:** −0.2 to +0.2 m, so the frames agree.
- **Vertically:** 2023 is **0.58 to 0.76 m higher** on open ground (interquartile range about 0.05 m
  per block). Canopy height is computed within each epoch, so this does not affect canopy.
- **NAIP:** sits up to 1.2 m from the lidar. The shift is corrected where it is reliably measured.

## 4. Block results (2023 production method, % of land)

| Stratum | Block | 2 m | 3 m | 5 m | Viewer (≤2020) |
|---|---|---|---|---|---|
| dense core | Kakaʻako / Mōʻiliʻili-McCully | 5.3 / 6.6 | 5.2 / 5.9 | 4.7 / 4.5 | 6.9 / 5.5 |
| older residential | Kaimukī / Pearl City Heights | 10.3 / 7.8 | 8.6 / 6.2 | 5.6 / 3.8 | 8.6 / 6.8 |
| newer residential | Hoʻopili / Ewa Gentry | 12.8 / 12.1 | 11.5 / 11.1 | 8.7 / 8.5 | 11.4 / 9.0 |
| valley | lower Mānoa / Kalihi Valley | 19.1 / 78.3 | 17.7 / 73.6 | 14.6 / 58.8 | 23.4 / 81.0 |
| dry leeward | Makakilo / Diamond Head | 20.9 / 36.1 | 14.7 / 27.2 | 8.8 / 16.2 | 12.9 / 23.4 |
| wetland | Waiawa / Kawainui | 10.9 / 8.2 | 9.6 / 6.2 | 7.0 / 3.2 | 11.0 / 6.2 |
| industrial | Māpunapuna | 10.4 | 10.2 | 9.2 | 10.7 |
| rail corridor | Waipahu | 11.6 | 10.4 | 8.1 | 10.1 |
| park | Kapiʻolani Park | 26.8 | 26.1 | 24.3 | 32.6 |
| steep slope | Pālolo | 29.3 | 20.3 | 11.3 | 17.2 |

- **Dry shrubland is very sensitive to the threshold.** In Makakilo and Diamond Head, 2 m and 3 m
  differ by 6-9 pp: the haole koa and kiawe layer sits at 2-4 m.
- **Urban blocks are not.** They differ by under 2 pp between 2 m and 3 m.

Block figures (NAIP, CHM, canopy 2023 and 2013): [`figures/blocks/`](figures/blocks/). Bridge:
[`figures/bridge_by_threshold.png`](figures/bridge_by_threshold.png),
[`figures/bridge_parcels_scatter.png`](figures/bridge_parcels_scatter.png).

## 5. Cost

- Each block takes 100-330 s on one machine (16 cores, WSL2) for all four variants.
- Production runs only variant A. Measured per km²: 2023 EPT fetch median 31 s (18-85), variant A
  median 61 s (39-131), so about **90 s per km²**.
- `S13` (541 km²) needs about 14 hours single-session.
- Oahu (1,550 km²) needs about 40 hours single-session, or about 5 hours across 8 parallel Colab
  sessions with tile sharding (`production.sessions`).

## 6. Still open before a final decision

1. **Human audit: done (2026-12-06).** The labels in `labels/labels_anon.csv` take precedence
   (section 1, finding 5).
   - A second person auditing a random subset would give an interpreter-agreement figure for the
     human reference itself, but nothing in the decisions depends on it.
2. **UVM originals.** The C1 data request (rasters, threshold, minimum mapping unit) would explain the
   4.7 pp method gap directly. It is drafted in [`../canopy/BASELINE.md`](../canopy/BASELINE.md) and
   has not been sent.
3. **Phenology.** The dry-site gains need checking against NAIP (December 2022) and season-matched
   imagery before they are reported as change.

## 7. Decisions for `config/canopy_decision.yaml`

| Decision | Options | Recommendation |
|---|---|---|
| `h_min` (primary) | 2, 2.5, 3, 4, 5 m | **3 m** for the headline: insensitive in urban areas, excludes most hedges and the haole koa understory, and accuracy is flat across thresholds (finding 5), so nothing argues for another. Report 2 m alongside as the closest to UVM (`h_cmp` = 2 m), and 5 m as a sensitivity |
| Classifier | rules (A) or LightGBM on the evidence layers | **Keep rules A.** User's 99% and producer's 86% at 3 m. Producer's is below the 90% target, but the remaining misses are few and specific. Optionally test a looser dark-imagery threshold on the pilot first (about 20 min). The headline uses the C6 stratified estimate, which corrects the omission. LightGBM is not justified by 13 omission points |
| Extents | `S13`, `OAHU` | Both: `S13`/`U13` for continuity, Oahu because the City and County is the whole island |
| How to report against 19% / 20% / 35% | as published, or bridge-adjusted | Report the 2023 estimate **and** the same-method change. Never subtract 19% from a lidar number without the method gap beside it |
| C8 Possible canopy | yes / no | Yes if the City wants the planting-opportunity product; it is not needed for the canopy number |
| Send the C1 data request | yes / no | Yes. It is the cheapest way to close the method gap |
