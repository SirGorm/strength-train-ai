# Strength-RT — multi-task biosignal training

PyTorch Lightning pipeline that trains five architectures (CNN1D, LSTM, CNN-LSTM, TCN, MLP) on four tasks simultaneously: **exercise**, **phase**, **fatigue (RPE)** and **reps**. Driven by an OmegaConf config and Optuna HP search.

Two CLIs:
- `python -m src.pipeline.label` — offline labeling: raw recordings (`src/dataset/`) → `aligned_features.parquet`
- `python -m src.pipeline.train` — multi-task NN training on the labeled parquets

## Quick start

```
python -m src.pipeline.train --variant features --arch mlp --best-model
```

This runs full CV × seeds on the MLP architecture using pre-tuned hyperparameters from `src/best_model/`. Results are written to `runs/<timestamp>_src3_features_mlp/`.

---

## Setup

### Python environment
```
py -3.11 -m venv venv
venv\Scripts\activate
pip install -r src/requirements.txt
```

### Data

The project has two data folders:

**Raw recordings** — input to the labeling pipeline:
```
src/dataset/
├── participants.xlsx                   # set-info + RPE per recording
├── recording_001/
│   ├── ecg.csv, emg.csv, eda.csv
│   ├── ppg_green.csv, ppg_red.csv, ppg_ir.csv, ppg_blue.csv
│   ├── ax.csv, ay.csv, az.csv, temperature.csv
│   ├── markers.json, metadata.json, clock_alignment.json
│   └── recording_NN_joints.json        # Azure Kinect K4ABT frames
├── recording_002/
└── ... (recording_001 – recording_010)
```

**Labeled output** — input to the training pipeline:
```
src/data/labeled/
├── recording_003/
│   ├── aligned_features.parquet       # for --variant raw (per-sample, 100 Hz)
│   ├── window_features.parquet        # for --variant features (windowed)
│   └── quality_report.md
├── recording_004/
└── ...
```

If you only need to train: the `src/data/labeled/` folder is already populated.
If you want to (re)generate labels from raw: see [/label](#labeling-pipeline) below.

The default config ([src/config/config.yaml](src/config/config.yaml)) already points to these folders. Change `paths.labeled_dir` / `paths.raw_dataset_dir` if the data lives elsewhere.

---

## Labeling pipeline

The labeling stage takes raw recordings from `src/dataset/recording_NNN/` plus `participants.xlsx` and produces `src/data/labeled/recording_NNN/aligned_features.parquet` — a 100 Hz grid with per-sample labels for **exercise**, **RPE**, **phase**, **rep_count** and `in_active_set`. Driven by `src/labeling/` (align + markers + joint_angles + run) and called from [src/pipeline/label.py](src/pipeline/label.py).

```
python -m src.pipeline.label --all                    # label all recordings
python -m src.pipeline.label --recording 003          # one recording
python -m src.pipeline.label --recording 001 --recording 002
```

Optional flags:
| Flag | Default | Purpose |
|---|---|---|
| `--source-dir` | `src/dataset` | Raw recordings folder |
| `--out-dir` | `src/data/labeled` | Where parquets are written |
| `--participants-xlsx` | `src/dataset/participants.xlsx` | Set info + RPE |

Outputs per recording: `aligned_features.parquet` + `quality_report.md`. A combined `_summary.md` is written to `--out-dir`.

> The labeling pipeline uses zero-phase filters (`sosfiltfilt`, `filtfilt`) for EMG envelope — offline only. Joint-angle and participants data is **never** used in streaming/inference.

---

## Full offline preprocessing — order matters

If you start from raw recordings only (no `window_features.parquet` yet), run these three steps in order:

```
python -m src.pipeline.label        --all                  # 1. raw CSV → aligned_features.parquet (100 Hz, per-sample labels)
python -m src.pipeline.features     --all                  # 2. aligned_features → window_features.parquet (windowed features)
python -m src.pipeline.soft_overlap                        # 3. add soft_overlap_reps_<W>s columns from markers.json
```

After step 3, training can run with any `target_modes.reps` setting (`hard`, `soft_window`, `soft_overlap`).

### Feature extraction — `src.pipeline.features`

Windows the per-modality features (EMG, ACC, PPG, temp) from the 100 Hz aligned grid. Parallelizable.

| Flag | Default | Purpose |
|---|---|---|
| `--all` / `--recording NNN` | — | All recordings, or specific ones |
| `--labeled-dir` | `src/data/labeled` | Folder with `recording_*/aligned_features.parquet` |
| `--workers` | `cpu_count - 1` | Parallel worker processes |
| `--overwrite` | off | Re-extract even if `window_features.parquet` exists |

### Soft-overlap rep targets — `src.pipeline.soft_overlap`

Computes the Wang et al. 2026 soft-overlap rep count (Eq. 2) from per-rep markers in `src/dataset/recording_NNN/markers.json`. Adds columns to **both** `aligned_features.parquet` and `window_features.parquet`:

- `soft_overlap_reps_1s`, `soft_overlap_reps` (= 2 s legacy alias), `soft_overlap_reps_5s`
- `has_rep_intervals` (bool mask for rows inside a set with rep markers)

| Flag | Default | Purpose |
|---|---|---|
| `--all` / `--recording NNN` | `--all` | Which recordings to process |
| `--labeled-dir` | `src/data/labeled` | Where the parquets live |
| `--dataset-dir` | `src/dataset` | Where `markers.json` + `metadata.json` live |
| `--windows` | `1.0 2.0 5.0` | Window sizes (seconds) |

Idempotent — re-running overwrites the columns.

---

## CLI commands

### Standard training
```
python -m src.pipeline.train
```
Uses everything from [src/config/config.yaml](src/config/config.yaml): MLP on the features variant, 4 tasks, 5 folds × 3 seeds × 50 epochs.

### Choose architecture
```
python -m src.pipeline.train --arch mlp
python -m src.pipeline.train --arch lstm --variant features
python -m src.pipeline.train --arch tcn  --variant raw
python -m src.pipeline.train --arch all  --variant raw     # cnn1d + lstm + cnn_lstm + tcn
```

| Arch       | Variant   | Description                              |
|------------|-----------|------------------------------------------|
| `mlp`      | features  | MLP on pre-aggregated features (fast)    |
| `lstm`     | features  | LSTM on a sequence of feature vectors    |
| `cnn1d`    | raw       | 1D-CNN on raw multimodal signals         |
| `lstm`     | raw       | LSTM on raw signal windows               |
| `cnn_lstm` | raw       | CNN encoder + LSTM temporal stack        |
| `tcn`      | raw       | Temporal Convolutional Network           |

### Choose tasks
```
python -m src.pipeline.train --tasks fatigue                       # RPE only
python -m src.pipeline.train --tasks exercise phase               # two tasks
```

### Hyperparameter modes

**1) Use pre-tuned best HPs**:
```
python -m src.pipeline.train --arch mlp  --best-model              # uses w2s
python -m src.pipeline.train --arch lstm --best-model --window-s 5 # uses w5s
```
Picks from `src/best_model/<arch>/<arch>__multi__w<N>s/best_hps.json` based on `--arch` and `--window-s`. Available for `mlp` and `lstm` with window 1s, 2s, 5s.

**2) Run Optuna search (Phase 1) + full CV (Phase 2)**:
```
python -m src.pipeline.train --n-trials 20 --phase1-epochs 15
```
20 trials on fold 0, then full CV with the best HPs. Produces `<arch>_best_hp.json` in the run folder.

**3) Skip Phase 1, reuse HPs from a previous run**:
```
python -m src.pipeline.train --best-hp runs/<timestamp>_src3_features_mlp
```
Points either at a run directory or directly at a JSON file.

**4) No HP search** (defaults from config.yaml):
```
python -m src.pipeline.train --n-trials 0     # or simply pass no flag
```

### Window size
```
python -m src.pipeline.train --window-s 1.0   # 1-second windows (stride 50)
python -m src.pipeline.train --window-s 2.0   # default
python -m src.pipeline.train --window-s 5.0
```

### Quick sanity check
```
python -m src.pipeline.train --max-folds 1 --epochs 1 --seeds 1337
```

### Override config values directly
OmegaConf dotted overrides after all `--` flags:
```
python -m src.pipeline.train training.batch_size=8192 training.lr=2e-3 training.epochs=100
```

### Custom data folder / parquet
```
python -m src.pipeline.train --labeled-root path/to/recordings
python -m src.pipeline.train --features-parquet path/to/window_features.parquet
python -m src.pipeline.train --exclude-recordings recording_003 recording_005
```

### Custom config file
```
python -m src.pipeline.train --config path/to/custom.yaml
```

---

## Output

Each run creates:
```
runs/<YYYYMMDD_HHMMSS>_src3_<variant>_<arch>/
├── <arch>_best_hp.json              # HPs used (from Phase 1 or --best-model)
├── summary.json                     # all metrics per fold/seed
└── <arch>/
    ├── phase1/                      # Optuna trials (if --n-trials > 0)
    │   └── trial_NNN/
    └── phase2/
        └── fold0_seed42/
            ├── best.ckpt            # best checkpoint per (fold, seed)
            ├── metrics.json
            └── tb/                  # TensorBoard logs
```

### TensorBoard
```
tensorboard --logdir runs
```

---

## CLI reference (all flags)

| Flag                     | Default                       | Description                                    |
|--------------------------|-------------------------------|------------------------------------------------|
| `--arch`                 | `cfg.run.arch` (mlp)          | `cnn1d` / `lstm` / `cnn_lstm` / `tcn` / `mlp` / `all` |
| `--variant`              | `cfg.run.variant` (features)  | `raw` or `features`                            |
| `--tasks`                | all 4                         | Subset of `exercise phase fatigue reps`        |
| `--epochs`               | `cfg.training.epochs` (50)    | Phase-2 epochs per fold                        |
| `--seeds`                | `cfg.training.seeds`          | List, e.g. `--seeds 42 1337`                   |
| `--batch-size`           | `cfg.training.batch_size`     | Overridden by `--best-model`/`--best-hp` if the file contains `batch_size` |
| `--window-s`             | `cfg.windows.dataset.window_s`| Window size in seconds                         |
| `--max-folds`            | all folds                     | Cap number of folds (debug)                    |
| `--config`               | `src/config/config.yaml`      | Path to YAML config                            |
| `--out`                  | auto                          | Output directory                               |
| `--features-parquet`     | from config / auto            | One concatenated parquet                       |
| `--labeled-root`         | from config                   | Folder with `recording_*/window_features.parquet`|
| `--exclude-recordings`   | —                             | Filter out specific recordings                 |
| `--n-trials`             | `cfg.optuna.n_trials` (0)     | Number of Optuna trials (0 = skip Phase 1)     |
| `--phase1-epochs`        | `cfg.optuna.phase1_epochs`    | Epochs per Optuna trial                        |
| `--best-hp`              | —                             | Skip Phase 1, load HPs from a previous run     |
| `--best-model`           | —                             | Skip Phase 1, auto-pick from `src/best_model/` |

---

## Config reference

Main file: [src/config/config.yaml](src/config/config.yaml).

Important sections:
- `paths` — points to data and splits.csv
- `modalities.raw_channels` — `[emg, ppg_green, acc_mag, temp]` (ECG/EDA excluded)
- `windows.dataset.{window_s, hop_s}` — `2.0 / 1.0` default (50 % overlap)
- `windows.norm.mode` — `baseline` / `robust` / `percentile`
- `soft_targets.default_modes` — `reps: soft_overlap`, `phase: soft`
- `cv.{scheme, n_splits}` — `groupkfold` or `loso`
- `training.*` — batch size, lr, weight decay, grad clip, early-stopping patience, multi-task uncertainty weighting
- `losses.weights` — weights for fixed-weight mode (ignored when `uncertainty_weighting=true`)
- `models_nn.{raw,features}.<arch>` — architecture-specific kwargs (channels, repr_dim, dropout, …)
- `optuna.search_space` — Optuna search space, both shared (lr, dropout, repr_dim) and arch-specific

---

## Folder structure

```
strength_ai_final/
├── src/
│   ├── config/config.yaml          # default config
│   ├── pipeline/
│   │   ├── train.py               # main trainer       (python -m src.pipeline.train)
│   │   ├── label.py               # labeling CLI       (python -m src.pipeline.label)
│   │   ├── features.py            # feature-extraction (python -m src.pipeline.features)
│   │   └── soft_overlap.py        # rep-overlap labels (python -m src.pipeline.soft_overlap)
│   ├── dataset/                   # raw recordings + participants.xlsx
│   │   ├── recording_001/         # CSVs + markers.json + joints JSONs
│   │   └── ...
│   ├── data/
│   │   ├── feature_dataset.py     # features-variant input
│   │   ├── raw_window_dataset.py  # raw-variant input
│   │   ├── splits.py              # GroupKFold / LOSO via sklearn
│   │   ├── loaders.py             # CSV/metadata loaders for src/dataset
│   │   ├── participants.py        # parses participants.xlsx
│   │   └── labeled/               # /label output → /train input
│   ├── labeling/                  # offline label pipeline
│   │   ├── align.py               # 100 Hz grid + EMG envelope
│   │   ├── markers.py             # parse markers.json
│   │   ├── joint_angles.py        # Kinect angle → phase + reps
│   │   └── run.py                 # orchestrator (one recording)
│   ├── features/                  # per-modality feature extractors
│   ├── models/                    # encoders + multi-task heads
│   ├── training/                  # LightningModule + DataModule + losses
│   ├── eval/metrics.py            # torchmetrics MetricCollection
│   ├── best_model/                # pre-tuned HPs (mlp, lstm × w1s/w2s/w5s)
│   └── utils/device.py            # GPU detection
├── signal_recording/              # data-collection UI
├── depth_images/                  # Kinect SDK + ONNX models
└── runs/                          # training output (auto-generated)
```

---

## Acknowledgements & third-party components

This project redistributes binaries and models from several SDKs. All rights remain with their respective owners. Full license texts are in [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).

| Component | Owner | License | Bundled files |
|---|---|---|---|
| [Azure Kinect Sensor SDK](https://github.com/microsoft/Azure-Kinect-Sensor-SDK) | Microsoft Corporation | [MIT](https://github.com/microsoft/Azure-Kinect-Sensor-SDK/blob/develop/LICENSE) | `k4a.dll`, `k4arecord.dll`, `depthengine_2_0.dll` |
| [Azure Kinect Body Tracking SDK](https://learn.microsoft.com/azure/kinect-dk/body-sdk-download) | Microsoft Corporation | [Microsoft Software License Terms](https://www.microsoft.com/en-us/download/details.aspx?id=104221) (proprietary EULA) | `k4abt.dll`, `dnn_model_2_0_op11.onnx`, `dnn_model_2_0_lite_op11.onnx` |
| [ONNX Runtime](https://github.com/microsoft/onnxruntime) | Microsoft / LF AI & Data | [MIT](https://github.com/microsoft/onnxruntime/blob/main/LICENSE) | `onnxruntime.dll`, `onnxruntime_providers_cuda.dll`, `onnxruntime_providers_shared.dll`, `onnxruntime_providers_tensorrt.dll` |
| [DirectML](https://github.com/microsoft/DirectML) | Microsoft Corporation | [MIT](https://github.com/microsoft/DirectML/blob/master/LICENSE) | `directml.dll` |
| [Orbbec SDK](https://github.com/orbbec/OrbbecSDK) | Orbbec Inc. | [Apache 2.0](https://github.com/orbbec/OrbbecSDK/blob/main/LICENSE) | `OrbbecSDK.dll` |
| Sifi Bridge | Sifi Labs Inc. | Proprietary (see vendor docs) | `sifibridge.exe` |

### Citing this work in academic context

If you reference SDK-derived data (joint angles, skeleton tracking), cite the SDKs as software in your methods section. Example:

> Joint angles were extracted using the Azure Kinect Body Tracking SDK v1.1.2 (Microsoft Corporation, 2023). Skeleton inference ran via ONNX Runtime (Microsoft, 2023).

A machine-readable [CITATION.cff](CITATION.cff) is provided so GitHub's "Cite this repository" button works out of the box.
