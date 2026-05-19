# Labeling Summary

- Recordings attempted: **10**
- Successfully labeled: **10**
- Errors (halted): **0**
- Flagged for review: **10**

## Active time per subject
| Subject | Active minutes |
|---|---|
| 1 | 10.4 |
| 10 | 6.3 |
| 2 | 4.6 |
| 3 | 5.4 |
| 4 | 5.3 |
| 5 | 5.0 |
| 6 | 6.2 |
| 7 | 6.6 |
| 8 | 5.1 |
| 9 | 6.0 |

**Total active time: 1.01 hours**

## Recordings per subject
- **1**: recording_001
- **10**: recording_010
- **2**: recording_002
- **3**: recording_003
- **4**: recording_004
- **5**: recording_005
- **6**: recording_006
- **7**: recording_007
- **8**: recording_008
- **9**: recording_009

## EDA quality per recording
| Recording | Subject | EDA status |
|---|---|---|
| recording_001 | 1 | unusable |
| recording_002 | 2 | unusable |
| recording_003 | 3 | unusable |
| recording_004 | 4 | unusable |
| recording_005 | 5 | unusable |
| recording_006 | 6 | unusable |
| recording_007 | 7 | unusable |
| recording_008 | 8 | unusable |
| recording_009 | 9 | unusable |
| recording_010 | 10 | unusable |

**EDA unusable (NaN in parquet):**
- recording_001
- recording_002
- recording_003
- recording_004
- recording_005
- recording_006
- recording_007
- recording_008
- recording_009
- recording_010

## Recordings flagged for manual review
### recording_001 (1)
- EDA unusable: std=0.000e+00 S, range=0.000e+00 S (sensor floor — electrode-skin contact failure; Greco et al. 2016). EDA column set to all-NaN in parquet.
- Set 6 joint angle: 2.6% NaN frames.
- PHASE+REPS blacklist applied to canonical sets [11] (set in_active stays True; phase_label=unknown, rep_density=0)
### recording_002 (2)
- EDA unusable: std=0.000e+00 S, range=0.000e+00 S (sensor floor — electrode-skin contact failure; Greco et al. 2016). EDA column set to all-NaN in parquet.
- PHASE+REPS blacklist applied to canonical sets [9] (set in_active stays True; phase_label=unknown, rep_density=0)
### recording_003 (3)
- EDA unusable: std=0.000e+00 S, range=0.000e+00 S (sensor floor — electrode-skin contact failure; Greco et al. 2016). EDA column set to all-NaN in parquet.
- Set 7 (canonical 7, deadlift): joint-angle phase 100% unknown — fell back to acc-based phase.
- Set 8 (canonical 8, deadlift): joint-angle phase 100% unknown — fell back to acc-based phase.
- Set 9 (canonical 9, deadlift): joint-angle phase 100% unknown — fell back to acc-based phase.
- PHASE+REPS blacklist applied to canonical sets [7, 8, 9] (set in_active stays True; phase_label=unknown, rep_density=0)
### recording_004 (4)
- Manually excluded 2 marker set(s) [8, 9] per QC review.
- Recording has only 10 canonical sets (< expected 12); participants.xlsx slots beyond this index will be ignored.
- EDA unusable: std=0.000e+00 S, range=0.000e+00 S (sensor floor — electrode-skin contact failure; Greco et al. 2016). EDA column set to all-NaN in parquet.
- Set 4 joint angle: 13.3% NaN frames.
- Set 5 joint angle: 8.6% NaN frames.
- Set 6 joint angle: 8.2% NaN frames.
- Set 11 joint angle: 10.1% NaN frames.
- PHASE+REPS blacklist applied to canonical sets [3, 9, 10] (set in_active stays True; phase_label=unknown, rep_density=0)
### recording_005 (5)
- Manually excluded 3 marker set(s) [10, 11, 12, 13, 14] per QC review.
- Recording has only 9 canonical sets (< expected 12); participants.xlsx slots beyond this index will be ignored.
- EDA unusable: std=0.000e+00 S, range=0.000e+00 S (sensor floor — electrode-skin contact failure; Greco et al. 2016). EDA column set to all-NaN in parquet.
- Set 7 joint angle: 3.4% NaN frames.
- Set 8 joint angle: 5.3% NaN frames.
- Set 9 joint angle: 6.3% NaN frames.
- PHASE+REPS blacklist applied to canonical sets [5] (set in_active stays True; phase_label=unknown, rep_density=0)
### recording_006 (6)
- EDA unusable: std=0.000e+00 S, range=0.000e+00 S (sensor floor — electrode-skin contact failure; Greco et al. 2016). EDA column set to all-NaN in parquet.
### recording_007 (7)
- EDA unusable: std=0.000e+00 S, range=0.000e+00 S (sensor floor — electrode-skin contact failure; Greco et al. 2016). EDA column set to all-NaN in parquet.
- Set 10 joint angle: 2.0% NaN frames.
- PHASE+REPS blacklist applied to canonical sets [3, 8, 9, 10, 11] (set in_active stays True; phase_label=unknown, rep_density=0)
### recording_008 (8)
- EDA unusable: std=0.000e+00 S, range=0.000e+00 S (sensor floor — electrode-skin contact failure; Greco et al. 2016). EDA column set to all-NaN in parquet.
- Set 9 joint angle: 1.8% NaN frames.
- PHASE+REPS blacklist applied to canonical sets [7] (set in_active stays True; phase_label=unknown, rep_density=0)
### recording_009 (9)
- EDA unusable: std=0.000e+00 S, range=0.000e+00 S (sensor floor — electrode-skin contact failure; Greco et al. 2016). EDA column set to all-NaN in parquet.
- PHASE+REPS blacklist applied to canonical sets [6, 7, 11, 12] (set in_active stays True; phase_label=unknown, rep_density=0)
### recording_010 (10)
- EDA unusable: std=0.000e+00 S, range=0.000e+00 S (sensor floor — electrode-skin contact failure; Greco et al. 2016). EDA column set to all-NaN in parquet.
- Set 7 (canonical 7, deadlift): joint-angle phase 100% unknown — fell back to acc-based phase.

## Go/no-go for /train
**GO** — all 10 recordings labeled successfully. Note: EDA features are NaN for 10 recordings (sensor floor); downstream feature extractor must handle NaN EDA. All other modalities (ECG, EMG, PPG-green, IMU, temperature) are present.
