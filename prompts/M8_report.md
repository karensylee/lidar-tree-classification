# M8: Full report

**Purpose:** one document that lets a reader understand, trust and reproduce everything.

## Tasks

1. Write `reports/FINAL_REPORT.md` from [`reports/templates/FINAL_REPORT_TEMPLATE.md`](../reports/templates/FINAL_REPORT_TEMPLATE.md).
   Every number must come from a file produced by the pipeline; cite the file path in a comment or
   table note. Mark estimates and heuristics as such.
2. Build the reproducibility appendix from the manifests: for each step, the date, commit, runtime
   (CPU/GPU type), package versions and the config values used. Include the PDAL pipeline JSON and the
   final `config/*.yaml` verbatim.
3. Export to PDF (`pandoc reports/FINAL_REPORT.md -o reports/FINAL_REPORT.pdf --toc`), check that every
   figure renders, and commit both.
4. Data citation: cite each 3DEP work unit as USGS asks (U.S. Geological Survey, 3D Elevation Program
   lidar point cloud, project name, work unit, access date, URL), plus every label source, model and
   library with versions.
5. Tag a release (`git tag v1.0-report`) whose commit matches the manifests in the appendix.

## Acceptance criteria

- Every template section is filled or explicitly marked "not applicable" with the reason.
- A reader can rerun any module from the report alone plus the repository.
