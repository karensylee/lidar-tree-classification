# C7: Change since 2013 and summaries by geography

**Purpose:** say how canopy changed since 2013, honestly separating method from time, and deliver
the numbers by the geographies the City uses, in the City's own table schema.

## Inputs

- C5 mosaics, C6 results, the C4 bridge, the 2013 lidar tiles in `S13`, C1 baseline tables and
  boundaries, C2 reporting geographies.

## Tasks

1. **Three change estimates for `S13` and `U13`**, each with its uncertainty:

   | Estimate | How | What it measures |
   |---|---|---|
   | A. Headline vs published | C6 area-adjusted 2023 minus UVM 2013 (23% `S13`, 19% `U13`) | Total difference, method plus time |
   | B. Same-method map change | Our method at `h_cmp` on 2013 lidar vs on 2023 lidar thinned to the 2013 density | Change with method and density held constant |
   | C. Sample-based change | C6 points labelled for 2013 and 2023 | Design-based change, paired, independent of both maps |

   Report B and C side by side. The method effect is A minus C, or A minus B where C is not
   available. Make no causal claims beyond what the data show.

2. **Map change (estimate B):**
   - Run C3 on all 2013 tiles in `S13`, and on 2023 tiles thinned to the 2013 density, with
     identical settings.
   - Bring 2013 from NAD83(2011) into NAD83(PA11) with a proper frame transformation. Check the
     residual horizontal offset on 50 or more roof corners and road markings across `S13`; Kaimukī
     showed none. The CHM is computed within each epoch, so the 0.74 m vertical offset does not
     enter it.
   - Classes:
     - persistent canopy;
     - loss;
     - gain;
     - crown growth: gain cells within 3 m of persistent canopy, which UVM did not map;
     - persistent non-canopy.
   - Minimum mapping unit `change.mmu_m2` (10 m²), so edge jitter is not counted.
   - Size classes as in the 2013 report: small under 0.25 ac, medium 0.25 to 5 ac, large 5 to 10 ac,
     very large 10 ac or more. Report counts and acres of gain and loss per class.
   - Attribute losses where possible: a new building footprint or lidar roof, a new impervious
     surface (NAIP NDVI and lidar intensity), the rail guideway corridor, otherwise "removal or
     dieback".

3. **Summaries (2023, area-adjusted where the domain allows, map proportions otherwise, labelled):**
   - Reporting units:
     - `S13`, `U13`, `OAHU`, `URBAN_ALL`;
     - council districts, current and 2013 boundaries;
     - State Land Use districts and zoning classes, as in 2012 Table 1;
     - Neighborhood Board areas, watersheds, parks (by type and individually), public ownership
       (City, State, Federal);
     - census tracts and block groups;
     - 1,000 ft grid cells, as in the 2012 opportunity index.
   - Per unit: land area, canopy acres and %, change (estimate B) acres and %, and confidence
     interval where available.
   - **Equity table:** canopy % by tract against median household income and urban heat severity,
     and the population living below 30% canopy. That figure was 92% of tracts in the 2022 Viewer
     presentation; recompute it with our data.
   - **Gap to 35%:** for `U13` and `URBAN_ALL`, the canopy acres needed to reach 35%, and the
     possible canopy area if C8 is run.

4. **City-schema tables** for a drop-in replacement on the hub:
   - `Tree_Canopy_Metrics_2023` with the same fields as the 2013 table (`TC_ID`, `TC_E_A`,
     `TC_Land_A`, `TC_E_P`, plus the `TC_P*` fields if C8 is run), keyed to the **2013 `TC_ID`
     parcels** so it joins to the existing layer;
   - the same metrics for current `Parcels - Tax` (2020), keyed on `TMK`;
   - a field description file stating the year, `h_min`, the method, and that values are map
     proportions (not area-adjusted).

## Outputs

- `change/change_2013_2023_05m.tif`, `change/patches.gpkg`, `change/estimates.json`
- `summaries/*.csv` and `summaries/*.gpkg`, `summaries/Tree_Canopy_Metrics_2023.csv`, `summaries/FIELDS.md`

## Acceptance criteria

- All three change estimates reported with intervals, or the reason one is unavailable.
- Parcel table sums agree with the raster totals for the same extent within 0.5%.
- Every summary row states whether it is area-adjusted or a map proportion.
