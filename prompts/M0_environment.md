# M0: Colab environment

**Purpose:** a reproducible Colab runtime with persistent storage, the right hardware for each phase,
and a recorded environment.

## Inputs

- This repository (GitHub), a Google account with Colab compute units, Google Drive (or a Cloud
  Storage bucket for island-scale data).

## Tasks

1. **Pick the runtime for the phase.**

   | Work | Runtime | Why |
   |---|---|---|
   | Phase A (M1 to M3) | CPU, High-RAM | Network- and I/O-bound; tile QC is per-process CPU work. A GPU wastes credits here. |
   | M5 preprocessing, feature ML | CPU High-RAM, or TPU v2 runtime used as a large-RAM CPU VM | PDAL and feature computation are CPU work. |
   | M6 deep learning | A100 (40/80 GB) for training; L4 for inference | Point transformers and KPConv need large GPU memory for 50 m blocks. |

2. **Clone and install.**

   ```python
   !git clone https://github.com/<owner>/lidar-tree-classification.git /content/repo
   %cd /content/repo
   !pip install -q -e .
   ```

3. **Persistent storage.** Mount Drive and point the pipeline at it:

   ```python
   from google.colab import drive; drive.mount('/content/drive')
   import os; os.environ['OAHU_LIDAR_ROOT'] = '/content/drive/MyDrive/oahu_lidar'
   ```

   For island-scale downloads (about 532 GB for the 2023 collection), use a Cloud Storage bucket in a
   US region instead of Drive: authenticate with `google.colab.auth.authenticate_user()`, mount it with
   `gcsfuse --implicit-dirs <bucket> /content/gcs`, and set `OAHU_LIDAR_ROOT=/content/gcs/oahu_lidar`.
   Write large intermediates to local `/content` first and copy finished files to the bucket.

4. **PDAL (needed from M5).** PDAL has no pip wheels. Use conda in Colab:

   ```python
   !pip install -q condacolab
   import condacolab; condacolab.install()      # restarts the kernel
   # after restart:
   !mamba install -q -y -c conda-forge pdal python-pdal gdal
   ```

   Re-run the clone and `pip install -e .` after the restart. Record `pdal --version`.

5. **Secrets.** USGS needs none. Store any Hugging Face or GitHub token in Colab Secrets
   (`google.colab.userdata.get`), never in a notebook cell or config file.

6. **Record the environment.** `python -m oahu_lidar.cli gate` is not needed yet; the first CLI call in
   M1 writes a manifest. Also save `pip freeze > $OAHU_LIDAR_ROOT/metadata/pip_freeze_<date>.txt`.

## Outputs

- Mounted storage root with `metadata/`, `raw/`, `ept_preview/`, `qc/`, `reports/`.
- `metadata/pip_freeze_*.txt`, GPU and RAM recorded in the first manifest.

## Acceptance criteria

- `import oahu_lidar, laspy` works and `laspy` reads LAZ (the `lazrs` backend is installed).
- The storage root survives a runtime restart.

## Failure handling

- Drive I/O errors on many small files: write locally and copy in batches, or move to a bucket.
- Runtime disconnects: every CLI step is resumable; re-run the same step.
