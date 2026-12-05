# C9: Report and handover

**Purpose:** a full report a City planner and a remote-sensing reviewer can both use, and a data
package ready to replace the 2013 layers.

## Tasks

1. Fill [`reports/templates/CANOPY_REPORT_TEMPLATE.md`](../../reports/templates/CANOPY_REPORT_TEMPLATE.md)
   into `reports/canopy/REPORT.md`. Every number cites its source file in a table note.
2. Write a two-page plain-language summary (`reports/canopy/SUMMARY.md`):
   - the headline sentence from the definition of done;
   - a map;
   - the change since 2013, with what is and is not known;
   - the gap to 35%;
   - three findings by geography;
   - the limitations in plain words.
3. Data package (`OAHU_LIDAR_ROOT/canopy/package/`):
   - the COG rasters (canopy 0.5 m and 1 m, CHM, change, land cover if C8 was run);
   - the summary GeoPackages and the City-schema tables with `FIELDS.md`;
   - metadata following the ISO 19115 / FGDC fields the City hub uses;
   - `LICENSE_AND_CITATION.md`.
4. Render the report to PDF (pandoc or Quarto). Copy the Markdown, figures and small tables into the
   repository; rasters stay in storage.
5. List what would make the next update cheaper and more comparable:
   - keep this pipeline;
   - rerun on the next 3DEP or City lidar;
   - keep the C6 sample points and relabel them, which gives a paired change estimate.

## Acceptance criteria

- The report and summary build from repository files alone.
- The handover package opens in ArcGIS Pro and QGIS; the City-schema table joins to the hub's
  2013 parcel layer on `TC_ID`.
- Nothing is uploaded to the City hub or ArcGIS Online without the user's explicit instruction in
  that turn (private-first).
