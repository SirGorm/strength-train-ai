# signal_recording — biosignal & depth recorder

PyQt5 desktop app for recording multimodal biosignals from a **SiFi Labs BioPoint v1.3** wearable (EMG / ECG / EDA / PPG / IMU / temperature) together with an optional **Azure Kinect** RGB + depth + joint-angle stream. Output goes to per-session CSV + MKV folders, ready for the labeling pipeline in `../src/`.

## Quick start

```
cd signal_recording
py -3.11 -m venv venv
venv\Scripts\activate
pip install -r requirements.txt
python main.py
```

Then in the UI:
1. Pair BioPoint via Bluetooth (sensor must be on)
2. **Connection → Connect to BioPoint**
3. (Optional) **Connection → Connect to Kinect** — launches `depth_images/pipe_streaming_example.exe` in the background
4. **Start Recording** → trains live to disk → **Stop Recording** → **Save Data**

---

## Setup

### Hardware
- **BioPoint v1.3** (SiFi Labs) — paired via Bluetooth
- **Azure Kinect** + drivers (only if you need depth/RGB/joint angles)

### Python environment
Python 3.11 works (3.10 also fine — earlier versions of `sifi-bridge-py` required 3.10 but 1.0.2+ is universal).

```
py -3.11 -m venv venv
venv\Scripts\activate
pip install -r requirements.txt
```

### One-time prep
- Create `signal_recording/memory_data/` (sifibridge.exe won't auto-create it):
  ```
  mkdir memory_data
  ```
- Verify the Kinect helper exe exists at `../depth_images/pipe_streaming_example.exe` (path is resolved relative to the project root, see [`ui/plot_window.py`](ui/plot_window.py)).

---

## Sampling rates

The BioPoint streams these per-modality rates:

| Modality   | Rate     |
|------------|----------|
| EMG        | 2000 Hz  |
| ECG        | 500 Hz   |
| PPG (R/G/B/IR) | 200 Hz |
| IMU (ax/ay/az) | 100 Hz |
| EDA        | 50 Hz    |
| Temperature| 1 Hz     |

Each modality lands in its own CSV with `"Time (s)"` as the first column (relative seconds since recording start).

---

## Architecture (don't break this)

### Dual-queue acquisition (`workers/sifi_worker.py`)
The BioPoint packet stream feeds two queues:
```
BioPoint → acquire_data()
    ├── _record_queue (unlimited, LOSSLESS) → CSV on disk
    └── _data_queue   (maxsize=1000, LOSSY) → live plots
```
- `_record_queue` is written first, **never drops**
- `_data_queue` is allowed to drop — display lags, recording is unaffected
- Both are drained every 50 ms by `update_plots()` in `ui/plot_window.py`

### Direct-to-disk writes (`ui/plot_window.py`)
Open file handles are kept for the entire recording — no in-memory accumulation. Designed for 1-hour sessions without memory issues.

```
Start Recording → open 11 CSV handles in recording_temp_<TIMESTAMP>/
Every 50 ms      → writerow() to each open handle
Stop Recording   → flush() + close()
Save Data        → rename temp dir → recording_NNN/, write metadata.json + markers.json
```

### Kinect via named pipe (`workers/kinect_worker.py`)
A separate C++ process (`pipe_streaming_example.exe`) handles depth/RGB/MKV. Python talks to it via `\\.\pipe\mynamedpipe`:
- `START_RECORDING|<path>|<set_num>` → C++ side writes `.mkv` and `_joints.json`
- `STOP_RECORDING` → close current file, return ACK

The UI auto-starts the C++ process if the pipe is not yet open ([`_ensure_streaming_exe_running()`](ui/plot_window.py)).

### ECG inversion
- **Display** (in `handle_data`): values are negated for visual clarity (R-peaks pointing up)
- **Storage** (in `_record_data`): raw, non-inverted values — ML pipeline needs the true sign

---

## CLI

### Start the app
```
python main.py
```

That's the only entry point — there are no command-line flags. Everything is driven from the UI.

### Useful in-app shortcuts (set in `ui/plot_window.py`)
- **Spacebar** → toggle Set marker (rep counting)
- **R** → mark a rep
- **S** → mark Set Start
- **E** → mark Set End
- **Connection menu** → Connect/Disconnect BioPoint, Kinect

---

## Output structure

```
recording_NNN/
├── emg.csv             # 2 kHz
├── ecg.csv             # 500 Hz, non-inverted
├── eda.csv             # 50 Hz
├── temperature.csv     # 1 Hz
├── ppg_blue.csv        # 200 Hz
├── ppg_green.csv       # 200 Hz
├── ppg_red.csv         # 200 Hz
├── ppg_ir.csv          # 200 Hz
├── ax.csv              # 100 Hz
├── ay.csv              # 100 Hz
├── az.csv              # 100 Hz
├── recording_NN.mkv          # one per kinect_set (if Kinect was connected)
├── recording_NN_joints.json  # joint angles per kinect_set
├── metadata.json       # kinect_sets[], sampling_rates, total_samples, recording_start_unix_time
└── markers.json        # Set:N_Start (green), Set:N_End (red), Set:N_Rep:M (blue), Rest:M (yellow)
```

### CSV header
First line: `"Time (s)", <signal_name>` — the ML pipeline reads with `skiprows=1`. Timestamps are relative seconds (`sample_index / fs`), zero at recording start.

### markers.json
Each marker is `{t_session_s, label, color}`. Used by the labeling pipeline in `../src/labeling/` to detect set/rep boundaries.

---

## Threading

```
Main thread (Qt event loop)
  └─ PlotWindow
       └─ update_plots() timer (50 ms): drain both queues, update plots, write CSV

SifiBridge thread (QThread)
  └─ acquire_data() loop: blocking get_data(), put to both queues

Kinect thread (QThread)
  └─ named-pipe commands (START/STOP_RECORDING, camera frames)
```

Cross-thread calls use Qt signals or `QMetaObject.invokeMethod(..., Qt.QueuedConnection)`.

---

## File reference

| File                          | Responsibility |
|-------------------------------|----------------|
| `main.py`                     | Entry point, logging, Qt thread lifecycle |
| `workers/sifi_worker.py`      | BioPoint acquisition, dual-queue, reconnect, memory download |
| `workers/kinect_worker.py`    | Kinect named-pipe control (Windows IPC) |
| `ui/plot_window.py`           | Main window: plots, recording, markers, save (~1330 lines) |
| `ui/camera_window.py`         | Kinect RGB stream viewer (MJPEG decode) |
| `ui/marker_editor.py`         | Modal marker-table editor |
| `utils/markers.py`            | `MarkerItem`: pyqtgraph `InfiniteLine` + label |
| `utils/saving.py`             | Legacy save helpers — superseded, do not extend |

---

## Common issues

| Symptom | Cause / fix |
|---|---|
| `ImportError: sifi_bridge_py` | venv not activated before `python main.py` |
| "All pipe instances busy" | Previous `pipe_streaming_example.exe` still running — kill it in Task Manager |
| "Named pipe not available" after 5 s timeout | Kinect helper exe path wrong — check `PIPE_STREAMING_EXE` in [`ui/plot_window.py`](ui/plot_window.py) |
| No BioPoint found | Bluetooth not paired, or the sensor is off / out of range |
| SifiBridge init error | Missing `signal_recording/memory_data/` folder — `mkdir memory_data` |
| `recorded_data` dict always empty | Dead code — `save_data()` uses `_temp_recording_dir`, not this dict |

---

## How it feeds the training pipeline

After saving a recording you have raw per-modality CSVs in `recording_NNN/`. To get from there to `aligned_features.parquet` + `window_features.parquet` (the inputs to `python -m src.pipeline.train`), you run the labeling step in the project root:

```
python -m src.pipeline.label  --input  signal_recording/recording_NNN  --output src/data/labeled/recording_NNN
python -m src.pipeline.features --input src/data/labeled/recording_NNN
```

See the project-root [README.md](../README.md) for the training side.

---

## Logs

Two log files in `../logs/`:
- `signalrecording.log` — app-level events (connect, start, errors)
- `sifibridge_raw.log` — raw JSON packets + commands sent to the BioPoint helper (debug only)

Filtered automatically by message-prefix in `main.py`.
