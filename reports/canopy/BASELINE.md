# C1 baseline: what the 2010 and 2013 Honolulu canopy numbers measured

Run on 2026-12-04 with `python -m oahu_lidar.canopy.cli baseline`. Numbers are from
`OAHU_LIDAR_ROOT/canopy/baseline/totals.json`. Areas are in acres; "land" excludes mapped water.

## Results

| Check | Reported (UVM) | Reconstructed here | Verdict |
|---|---|---|---|
| Urban zone 2013 (`U13` = S13 ∩ State Land Use Urban) | 15,239 ac canopy = 19%, so about 80,205 ac of land | 79,944 ac of land (−0.3%) | **Pass**: the "urban zone" is the State Land Use Urban district |
| Urban canopy 2013, parcels only | 19% | 19.8% of parcel land in the Urban district (area-verified parcels) | Consistent; parcels exclude road rights-of-way |
| Urban zone 2010 (`U10`) | 15,274 ac = 20%, so about 76,370 ac | 77,706 ac (+1.7%) | **Pass** |
| Urban canopy 2010, parcels only | 20% | 20.6% | Consistent |
| Study area 2013 (`S13`) | 31,168 ac = 23%, so 132,630 to 138,524 ac | 133,622 ac | **Pass** |
| Canopy in the 2013 parcel tables | 31,168 ac in the full study area | 29,516 ac on parcels, 23.5% of parcel land | About 1,650 ac of canopy lies outside parcels (mostly road rights-of-way) |

## Problems found in the published layers

1. **The 2013 "Parcels with TC_ID" layer does not join to the 2013 tables.**
   - The layer's `TC_ID` runs 1 to 127,234; the tables' `TC_ID` runs 2 to 167,118.
   - Joined on `TC_ID` (the hub's documented key), only 6,402 of 96,767 matches (6.6%) agree on area
     within 5%. Most 2013 values on the hub would land on the wrong parcels.
   - The 2010 parcel layers keep the original `TC_ID`: 116,611 of 117,408 joins (99.3%) agree on area
     within 5%.
   - This pipeline attaches 2013 values to the 2010 geometry and keeps only area-verified joins. That
     covers 75% of the 2013 table area; the rest has no matching geometry on the hub.
2. **The 2010 layers store areas in square feet.** `TC_Land_A` is 10.77 times the polygon area in
   m², and 1 m² is 10.764 ft². The 2013 tables use m².
3. **Not published:** the land cover rasters, the study-area and urban-zone boundaries, the 2013
   imagery source, UVM's canopy height threshold and minimum mapping unit. The boundaries are
   rebuilt here: parcels dissolved, gaps up to 40 m (road rights-of-way) closed, the result clipped to
   the State Land Use districts. The rest stay open items for the checkpoint.

## Reporting extents produced

| Extent | Land area (ac) | Source |
|---|---|---|
| `S13` | 133,622 | 2013 parcel layer, closed over rights-of-way |
| `U13` | 79,944 | `S13` ∩ State Land Use Urban (current layer) |
| `S10`, `U10` | 147,449; 77,706 | the same from the 2010 parcel layer |
| Oahu land | 383,063 | union of State Land Use districts |
| State Land Use Urban, island-wide | 104,048 | `lud_code` 1 |

The State Land Use layer is current, so boundary amendments since 2013 are included. The 0.3% match
for `U13` suggests they are small inside the study area.

![baseline](figures/c1_baseline_map.png)

## Draft data request (not sent; the user decides)

> To: City DPP / HoLIS GIS, DLNR Kaulunani, UVM Spatial Analysis Lab
>
> We are updating Honolulu's tree canopy assessment with the 2023 USGS lidar and 2021-2023 NAIP
> imagery, and want the update to be directly comparable with the 2010 and 2013 assessments. Could you
> share:
> - the 2010 and 2013 land cover rasters;
> - the study-area and urban-zone boundaries;
> - the 2013 imagery source;
> - any canopy height threshold or minimum mapping unit used?
>
> We also noticed that the hub's 2013 "Parcels with TC_ID" layer appears to carry renumbered
> `TC_ID`s: only about 7% of joins to the 2013 tables agree on parcel area, while the 2010 layer's
> `TC_ID`s agree for 99%. Details are available on request.
