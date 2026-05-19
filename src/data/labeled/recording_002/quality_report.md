# Quality Report — recording_002 (2)

## Set count validation
- markers.json: **12** sets
- Participants.xlsx: **12** sets (expected 12)
- metadata.json total_kinect_sets: **12**
- Canonical sets used: **12**

## Set durations and rep counts
| Canonical set | Markers set_num | Exercise | Duration (s) | Marker reps | Joint reps | Flag |
|---|---|---|---|---|---|---|
| 1 | 1 | deadlift | 38.8 | 9 | 9 |  |
| 2 | 2 | deadlift | 30.9 | 8 | 8 |  |
| 3 | 3 | deadlift | 33.1 | 8 | 8 |  |
| 4 | 4 | pullup | 11.0 | 3 | 3 |  REP_COUNT_UNUSUAL(3) |
| 5 | 5 | pullup | 13.0 | 4 | 4 |  REP_COUNT_UNUSUAL(4) |
| 6 | 6 | pullup | 13.5 | 4 | 4 |  REP_COUNT_UNUSUAL(4) |
| 7 | 7 | squat | 23.7 | 8 | 8 |  |
| 8 | 8 | squat | 21.6 | 8 | 8 |  |
| 9 | 9 | squat | 26.3 | 8 | 8 |  |
| 10 | 10 | benchpress | 20.6 | 10 | 10 |  |
| 11 | 11 | benchpress | 17.4 | 8 | 8 |  |
| 12 | 12 | benchpress | 26.0 | 8 | 8 |  |

## Joint angle coverage per set
| Canonical set | Markers set_num | Joint file found | Frames | NaN angle % |
|---|---|---|---|---|
| 1 | 1 | True | 580 | 0.0% |
| 2 | 2 | True | 652 | 0.0% |
| 3 | 3 | True | 700 | 0.0% |
| 4 | 4 | True | 233 | 0.0% |
| 5 | 5 | True | 271 | 0.0% |
| 6 | 6 | True | 283 | 0.0% |
| 7 | 7 | True | 498 | 0.0% |
| 8 | 8 | True | 452 | 0.0% |
| 9 | 9 | True | 556 | 0.0% |
| 10 | 10 | True | 2062 | 100.0% |
| 11 | 11 | True | 1744 | 100.0% |
| 12 | 12 | True | 2600 | 100.0% |

## Modality status
- temperature.csv: present
- EDA (`eda_status`): **UNUSABLE** (std=0.000e+00 S, range=0.000e+00 S — sensor floor; threshold: std<1e-7 S OR range<5e-8 S; Greco et al. 2016). EDA column set to all-NaN in parquet.
- EMG/EDA baseline window: 163.6 s before first set

## Flags requiring manual review
- EDA unusable: std=0.000e+00 S, range=0.000e+00 S (sensor floor — electrode-skin contact failure; Greco et al. 2016). EDA column set to all-NaN in parquet.
- PHASE+REPS blacklist applied to canonical sets [9] (set in_active stays True; phase_label=unknown, rep_density=0)

## Methodological notes
- Set boundaries taken from markers.json (Set:N_Start / Set_N_End unix_time) rather than acc-magnitude segmentation. On rec_012, acc-magnitude over-segmented to 42 segments vs 12 true sets, confirming markers.json as the authoritative source (Bulling et al. 2014).
- Joint frame Unix time anchored via: `t_frame = markers[Set:N_Start][unix_time] + frame_id / 30.0` (Azure Kinect DK ≈ 30 fps; internal timestamp_usec = 0 in all recordings).
- Phase labeling: concentric/eccentric from sign of angular velocity (5 deg/s isometric threshold; De Luca 1997).
- Bilateral joint angle averaged (left + right) to reduce single-side tracking failures (Fukuchi et al. 2018).
- Temperature NaN-tolerance: empty temperature.csv returns an all-NaN column. Feature extractor must handle NaN input for temperature.
- EDA unusable criterion: std < 1e-7 S OR range < 5e-8 S, consistent with electrode-skin contact failure (Greco et al. 2016). All 9 recordings in dataset_aligned/ meet this criterion.
- EMG baseline: first 90-120 s of recording (verified by markers[Set:1_Start].unix_time - bio_t0 >= 90 s; CLAUDE.md). Per-subject normalization required due to inter-subject EDA baseline amplitude variation >30% (Greco et al. 2016).