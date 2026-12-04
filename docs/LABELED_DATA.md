# Reference data, labels and pretrained models: candidates

Status as of 2026-12-04. **Nothing here has been checked for fitness yet.** M4 checks each candidate
for licence, date, positional accuracy and class schema before use. "Seen" means the dataset or page
was found by web search, not that its contents were inspected.

## A. Oahu and Hawaii labels

| Source | What it gives | Status | Main caveats |
|---|---|---|---|
| [Exceptional Trees on Oahu](https://catalog.data.gov/dataset/exceptional-trees-on-oahu) and [mapped version](https://catalog.data.gov/dataset/exceptional-trees-on-oahu-mapped) (data.honolulu.gov) | Species and location of protected trees; public domain | Seen | Few, large, non-representative trees; geocoded positions may be addresses, not crowns |
| Honolulu DPR Division of Urban Forestry tree inventory ([Community Viewer](https://www.honolulu.gov/dpr/division-of-urban-forestry/)) | Street and park trees with species | Seen; access route unclear | City says it "may contain outdated or missing information"; ask oahutrees@honolulu.gov for an export and licence |
| [Citizen Forester Program](https://dlnr.hawaii.gov/forestry/?p=4407) (Tree Plotter) | Volunteer-measured right-of-way trees with species, size, condition | Seen | Free for non-commercial use on request; check positional method |
| [Honolulu tree records CSV, Zenodo 2022](https://zenodo.org/records/6726506) | Coordinates and species names | Seen | Provenance and licence must be read from the Zenodo record |
| [Honolulu Municipal Forest Resource Analysis](https://smarttreespacific.org/s/Honolulu-Municipal-Forest-Resource-Analysis.pdf) | Inventory-based species composition (43,817 trees) | Seen | Report, not point data; useful for class priors |
| NOAA C-CAP high-resolution land cover for Oahu ([2005](https://catalog.data.gov/dataset/2005-c-cap-land-cover-of-oahu-hawaii), [2011](https://fisheries.noaa.gov/inport/item/48356/printable-form)) | Island-wide land cover from QuickBird/WorldView-2 | Seen | 2011 is 12 years before the lidar; use only for stratification and weak labels; check [Digital Coast](https://coast.noaa.gov/digitalcoast/data/ccaphighres.html) for a newer 1 m release |
| [NAIP 4-band imagery, Hawaii 2021-2023](https://coast.noaa.gov/htdata/raster7/imagery/HI_NAIP_2021_9668) | RGB + NIR orthoimagery close in time to the 2023 lidar | Seen | Oahu tiles mostly 2022 with some 2023; read per-tile dates; 8-bit |
| Building footprints (City and County of Honolulu GIS; Microsoft or Google open footprints; OpenStreetMap) | Building labels for the semantic model | Not yet searched | Check date and roof-vs-footprint offset |
| iNaturalist research-grade observations | Species points | Not yet searched | Positional error often tens of metres; only for species presence by area, not per crown |
| Hawaii-focused airborne studies (Asner et al., Carnegie Airborne Observatory; Seeley et al. 2023; Jarvis thesis on strawberry guava) | Methods and possibly labeled crowns | Seen | Mostly Hawaii Island, not Oahu; data availability per paper |
| Manual annotation of study blocks (recommended in every scenario) | Point-level semantic and tree-instance labels in the 2023 data itself | To plan in M4 | Costs time; gives the only labels that exactly match the data |

## B. Pretrained models and benchmark datasets (general, not Hawaii)

| Model or dataset | Task | Training data density | Status | Fit for Oahu 2023 QL1 |
|---|---|---|---|---|
| [IGNF/FRACTAL-LidarHD_7cl_randlanet](https://huggingface.co/IGNF/FRACTAL-LidarHD_7cl_randlanet) via [Myria3D](https://pypi.org/project/myria3d/) | Semantic: other, ground, vegetation, building, water, bridge, permanent structure | ~37-40 pts/m², French Lidar HD | Seen (model card self-reports vegetation IoU 93.8, building 90.4) | Strong candidate for semantic segmentation; needs fine-tuning for tropical vegetation, steep terrain and US sensor differences |
| [FRACTAL dataset](https://arxiv.org/abs/2405.04634) | 100,000 labeled 50 x 50 m ALS patches | 37 pts/m² | Seen | Pretraining or mixed training |
| [SegmentAnyTree](https://arxiv.org/abs/2401.15739) | Tree instance segmentation, sensor-agnostic | Trained to include sparser ALS | Seen | Test if canopy density from G1 is high enough; check released weights and licence |
| [ForAINet](https://arxiv.org/abs/2312.15084) | Tree instance + semantic segmentation | High-density ALS | Seen | Likely needs denser data than QL1 |
| [ForestFormer3D](https://arxiv.org/abs/2506.16991) and FOR-instanceV2 | Unified forest segmentation | TLS, PLS, ULS (not clearly ALS) | Seen | Low priority for ALS |
| [SegmentAnyTreeV2](https://arxiv.org/abs/2606.08206) | Successor to SegmentAnyTree | Unknown | Seen; release not verified | Check at M4 |
| TreeLearn | Tree instance segmentation | Pretrained on PLS | Seen (via search summary) | Low priority for ALS |
| DALES, ISPRS Vaihingen, Hessigheim | Semantic ALS benchmarks | Varies (DALES ~50 pts/m²) | Not checked | Pretraining alternatives |

## C. What M4 must record for each source used

Licence and citation, acquisition date and gap to 2023, positional accuracy (how points were located),
class schema and mapping to ours, count per class, spatial coverage, and whether it can be redistributed.
