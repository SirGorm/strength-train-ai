# signal_recording — CLAUDE.md

Real-time biosignal recording UI for BioPoint (SiFi Labs) + Azure Kinect.
PyQt5 app: stream, display, and save EMG/ECG/EDA/PPG/IMU/Temperature.

Run from: `scr/signal_recording/` → `python main.py`

---

## Critical Architecture — DO NOT BREAK

### 1. Dual-Queue (sifi_worker.py)
Two queues share the same packet source. Never merge them or reorder logic.

```
BioPoint → acquire_data()
    ├── _record_queue (unlimited, LOSSLESS) → _record_data() → CSV on disk
    └── _data_queue   (maxsize=1000, LOSSY) → handle_data()  → display buffers
```

- `_record_queue` is written **first**, never drops
- `_data_queue` raises `queue.Full` when overloaded → display lags, recording unaffected
- Both drained every 50ms in `update_plots()`
- `_record_queue` is cleared on "Start Recording" to discard pre-recording data

### 2. Direct-to-Disk Recording (plot_window.py)
CSVs are written via open file handles in real-time — no in-memory accumulation.
Designed for 1-hour sessions without memory issues.

```
Start Recording → open 11 CSV handles in recording_temp_TIMESTAMP/
Every 50ms      → writerow() directly to handles
Stop Recording  → flush() + close() all handles
Save Data       → move recording_temp_TIMESTAMP/ → recording_NNN/
                → write metadata.json + markers.json
```

Key attributes: `_temp_recording_dir`, `_csv_files`, `_csv_sample_counts`

### 3. ECG Inversion — Display vs Storage
- **Display** (`handle_data`): `-val` inversion for visual clarity
- **Storage** (`_record_data`): raw values (non-inverted) — correct for ML
- Never invert stored values

### 4. Markers — Crash-Safety
`_flush_markers_to_disk()` rewrites `markers.json` to the temp folder on **every** marker event.
Do not batch or defer marker writes.

---

## File Responsibilities

| File | Responsibility |
|------|----------------|
| `main.py` | Entry point, logging, Qt thread lifecycle |
| `workers/sifi_worker.py` | BioPoint acquisition, dual-queue, reconnect, memory download |
| `workers/kinect_worker.py` | Kinect named pipe control (Windows IPC) |
| `ui/plot_window.py` | Main window: plots, recording, markers, save (~1330 lines) |
| `ui/camera_window.py` | Kinect RGB stream viewer (MJPEG decode) |
| `ui/marker_editor.py` | Modal marker table editor |
| `utils/markers.py` | `MarkerItem`: pyqtgraph InfiniteLine + label |
| `utils/saving.py` | Legacy save helpers — mostly superseded, do not extend |

---

## Sampling Rates

```python
"emg": 2000, "ecg": 500, "ppg": 200,
"imu": 100,  "eda": 50,  "temperature": 1   # Hz
```

---

## Key Gotchas

1. **`get_data(timeout)` returns `{}`** on timeout, NOT `None`. Use `if not packet:`.
2. **CSV header**: `"Time (s)"` (with space). ML pipeline uses `skiprows=1`.
3. **`recorded_data` dict**: initialized but never filled — dead code. `save_data()` uses `_temp_recording_dir`.
4. **`memory_data/` must exist** before `sb.start()` — sifibridge.exe won't create it.
5. **Kinect pipe**: `\\.\pipe\mynamedpipe`. "All pipe instances busy" = previous handle not closed.
6. **Hardcoded paths**: `PIPE_STREAMING_EXE` and `KINECT_MKV_SOURCE` in `kinect_worker.py`.

---

## Threading Model

```
Main thread (Qt event loop)
  └─ PlotWindow
       └─ update_plots() timer (50ms): drain both queues, update plots, write CSV

SifiBridge thread (QThread)
  └─ acquire_data() loop: blocking get_data(), put to both queues

Kinect thread (QThread)
  └─ named pipe commands (START/STOP_RECORDING, camera frames)
```

All cross-thread calls: Qt signals or `QMetaObject.invokeMethod(..., Qt.QueuedConnection)`.

---

## Output Format

```
recording_NNN/
  emg.csv, ecg.csv, eda.csv, temperature.csv
  ppg_blue.csv, ppg_green.csv, ppg_red.csv, ppg_ir.csv
  ax.csv, ay.csv, az.csv
  metadata.json    # kinect_sets[], sampling_rates, total_samples, recording_start_unix_time
  markers.json     # Set:N_Start (g), Set:N_End (r), Set:N_Rep:M (b), Rest:M (y)
  recording_NN.mkv         # one per kinect_set
  recording_NN_joints.json # one per kinect_set
```

Timestamps: `Time (s)` in CSVs = `sample_index / fs`, 0.0 = recording_start.
`kinect_sets[].start_time` = relative to recording_start.

---

## See Also
- `claude.md` — detailed reference: timestamp sync, publisher CSV format, crash-safety table
- `REFACTOR_PLAN.md` — planned structural refactoring
