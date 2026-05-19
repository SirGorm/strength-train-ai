# Quality Report — recording_008 (8)

## Set count validation
- markers.json: **12** sets
- Participants.xlsx: **12** sets (expected 12)
- metadata.json total_kinect_sets: **12**
- Canonical sets used: **12**

## Set durations and rep counts
| Canonical set | Markers set_num | Exercise | Duration (s) | Marker reps | Joint reps | Flag |
|---|---|---|---|---|---|---|
| 1 | 1 | pullup | 21.8 | 8 | 8 |  |
| 2 | 2 | pullup | 25.6 | 10 | 10 |  |
| 3 | 3 | pullup | 26.6 | 10 | 10 |  |
| 4 | 4 | benchpress | 18.9 | 8 | 8 |  |
| 5 | 5 | benchpress | 23.3 | 10 | 10 |  |
| 6 | 6 | benchpress | 20.5 | 10 | 10 |  |
| 7 | 7 | deadlift | 30.6 | 8 | 8 |  |
| 8 | 8 | deadlift | 26.6 | 8 | 8 |  |
| 9 | 9 | deadlift | 26.5 | 8 | 8 |  |
| 10 | 10 | squat | 25.3 | 8 | 8 |  |
| 11 | 11 | squat | 26.9 | 8 | 8 |  |
| 12 | 12 | squat | 31.6 | 9 | 9 |  |

## Joint angle coverage per set
| Canonical set | Markers set_num | Joint file found | Frames | NaN angle % |
|---|---|---|---|---|
| 1 | 1 | True | 460 | 0.0% |
| 2 | 2 | True | 541 | 0.0% |
| 3 | 3 | True | 559 | 0.0% |
| 4 | 4 | True | 1893 | 100.0% |
| 5 | 5 | True | 2327 | 100.0% |
| 6 | 6 | True | 2052 | 100.0% |
| 7 | 7 | True | 643 | 0.0% |
| 8 | 8 | True | 559 | 0.0% |
| 9 | 9 | True | 555 | 1.8% |
| 10 | 10 | True | 526 | 0.2% |
| 11 | 11 | True | 566 | 0.0% |
| 12 | 12 | True | 662 | 0.0% |

## Modality status
- temperature.csv: present
- EDA (`eda_status`): **UNUSABLE** (std=0.000e+00 S, range=0.000e+00 S — sensor floor; threshold: std<1e-7 S OR range<5e-8 S; Greco et al. 2016). EDA column set to all-NaN in parquet.
- EMG/EDA baseline window: 134.0 s before first set

## Flags requiring manual review
- EDA unusable: std=0.000e+00 S, range=0.000e+00 S (sensor floor — electrode-skin contact failure; Greco et al. 2016). EDA column set to all-NaN in parquet.
- Set 9 joint angle: 1.8% NaN frames.
- PHASE+REPS blacklist applied to canonical sets [7] (set in_active stays True; phase_label=unknown, rep_density=0)

## Methodological notes
- Set boundaries taken from markers.json (Set:N_Start / Set_N_End unix_time) rather than acc-magnitude segmentation. On rec_012, acc-magnitude over-segmented to 42 segments vs 12 true sets, confirming markers.json as the authoritative source (Bulling et al. 2014).
- Joint frame Unix time anchored via: `t_frame = markers[Set:N_Start][unix_time] + frame_id / 30.0` (Azure Kinect DK ≈ 30 fps; internal timestamp_usec = 0 in all recordings).
- Phase labeling: concentric/eccentric from sign of angular velocity (5 deg/s isometric threshold; De Luca 1997).
- Bilateral joint angle averaged (left + right) to reduce single-side tracking failures (Fukuchi et al. 2018).
- Temperature NaN-tolerance: empty temperature.csv returns an all-NaN column. Feature extractor must handle NaN input for temperature.
- EDA unusable criterion: std < 1e-7 S OR range < 5e-8 S, consistent with electrode-skin contact failure (Greco et al. 2016). All 9 recordings in dataset_aligned/ meet this criterion.
- EMG baseline: first 90-120 s of recording (verified by markers[Set:1_Start].unix_time - bio_t0 >= 90 s; CLAUDE.md). Per-subject normalization required due to inter-subject EDA baseline amplitude variation >30% (Greco et al. 2016).