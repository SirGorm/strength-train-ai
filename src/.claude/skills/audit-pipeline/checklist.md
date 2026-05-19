# Audit checklist — Strength-RT pipeline

This is the working checklist the `audit-pipeline` skill follows. Tick each item, capture findings into the dated report. **Cite from `literature-references` for every methodological claim.** Never invent a citation.

---

## Phase 0 — Discovery (code first, CLAUDE.md second)

- [ ] `Glob "src/**/*.py"` — list module tree
- [ ] `Glob "scripts/**/*.py"` — list runnable entrypoints
- [ ] `Glob "configs/**/*.{yaml,yml}"` — config files
- [ ] `Glob "src/streaming/**/*.py"` — real-time path (subject to hooks)
- [ ] Read top-level docstring + entrypoint of each module under `src/`
- [ ] `Glob "runs/*/logs/*"` — pick last 3 runs, read command-lines from logs
- [ ] Read `src/pipeline/train.py`, `src/pipeline/label.py`, `src/pipeline/realtime.py`
- [ ] Identify **actually-used** scripts vs leftover scripts (look at git modification time + recent runs/)
- [ ] Now read `CLAUDE.md` end-to-end
- [ ] Build mismatch table: column 1 = CLAUDE.md claim, column 2 = code reality, column 3 = file:line, column 4 = severity (high / med / low)

Common mismatch hotspots to check explicitly:
- [ ] Sample rates per modality
- [ ] Modality inclusion list (CLAUDE.md says EMG/Acc/PPG/Temp; verify via `RAW_CHANNELS` and `EXCLUDED_FEATURE_PREFIXES`)
- [ ] Filter cutoffs (BP edges, notch frequency, Q-factor)
- [ ] Window size / hop / stride (is "500 ms / 100 ms" still what code uses?)
- [ ] CV grouping field (recording_id vs subject_name)
- [ ] Random Forest vs LightGBM (CLAUDE.md mentions both — which is the actual baseline?)

---

## Phase 1 — Dataset verification

- [ ] `Glob "dataset_aligned/recording_*"` — count recordings, expected 9
- [ ] For each recording, read each CSV's first 5 + last 5 rows + `len()`. Compute fs from `np.median(np.diff(timestamp))`.
- [ ] Compare measured fs to CLAUDE.md hardware table:
  - ECG 500 Hz, EMG 2000 Hz, EDA 50 Hz, Temp 1 Hz, Acc 100 Hz, PPG 100 Hz
- [ ] NaN rate per channel per recording — flag any > 1 %
- [ ] Monotonicity check: `np.all(np.diff(t) >= 0)`. Flag any backwards jumps.
- [ ] Largest gap (`np.max(np.diff(t))`) per channel — flag gaps > 10 × median Δt.
- [ ] Read `dataset_aligned/alignment_offsets.json`. For each recording: Pearson < 0.7 → flag.
- [ ] Read `dataset/Participants/Participants.xlsx` (or wherever the loader points). Verify dual-row schema.
- [ ] RPE rows: count, range (must be 1–10), missing.
- [ ] Exercise label coverage: 4 unique values (squat, deadlift, benchpress, pullup). Per-recording 12 sets.
- [ ] `Glob "data/labeled/recording_*/aligned_features.parquet"` — confirm one per recording.
- [ ] Read schema of one parquet (any one) and verify it has the columns CLAUDE.md promises (`recording_id, subject_name, t_unix, t_session_s, in_active_set, exercise, set_number, set_phase, joint_*, phase_label, rep_count_in_set, rep_index, rpe_for_this_set, rep_density_hz`).

If the dataset is broken, the rest of the audit is moot — flag and abort with a clear "fix this first" message.

---

## Phase 2 — Filtering & alignment audit

### EMG envelope path (`src/labeling/align.py`)

- [ ] Read the EMG branch line by line.
- [ ] Verify operation order: BP (20–450 Hz) → notch (50 Hz) → square → MA (50 ms) → sqrt → decimate to 100 Hz.
- [ ] **Anti-aliasing rule**: the 50 ms MA window is a low-pass. For 20:1 decimation (2000 → 100 Hz), Nyquist is 50 Hz. The 50 ms MA has main lobe ~20 Hz, first null at 20 Hz. Acceptable but note margin (Oppenheim & Schafer 2010, Merletti & Parker 2004).
- [ ] Confirm bandpass and notch are run **before** squaring (otherwise notch attenuates squared aliases, not raw line noise).
- [ ] Check the sqrt: should be applied **after** the MA, not before.
- [ ] Decimation method: linear interpolation onto 100 Hz grid → flag if it skips the explicit anti-alias filter and only relies on MA (acceptable, but document).

### Causal vs non-causal

- [ ] `Grep "filtfilt" --glob "src/streaming/**/*.py"` — must return zero
- [ ] `Grep "savgol_filter" --glob "src/streaming/**/*.py"` — must return zero
- [ ] `Grep "find_peaks" --glob "src/streaming/**/*.py"` — every hit must operate on a sliding buffer, not the whole signal
- [ ] `Grep "filtfilt" --glob "src/features/**/*.py"` — allowed but every occurrence must be in code that is NOT imported by `src/streaming/`. Verify by `Grep "from src.features" --glob "src/streaming/**/*.py"`.
- [ ] Check IIR filter state persistence in streaming: each filter must keep `zi` between chunks (Oppenheim & Schafer 2010).

### Filter parameters per modality

- [ ] ECG: `filter ecg` calls — confirm 0.5–40 Hz BP + 50 Hz notch (Norway). Q ≈ 30 (Pan & Tompkins 1985, Task Force 1996).
- [ ] EMG: 20–450 Hz BP + 50 Hz notch (De Luca 1997, Merletti & Parker 2004).
- [ ] EDA: 0.05–5 Hz LP (Boucsein 2012, Greco et al. 2016) — but verify EDA features are excluded downstream.
- [ ] Temp: 0.1 Hz LP — confirm no aggressive filtering since fs=1 Hz native.
- [ ] Acc: magnitude **first**, then 0.5–20 Hz BP (Bonomi et al. 2009, Mannini & Sabatini 2010).
- [ ] PPG-green: 0.5–8 Hz BP. 8 Hz upper covers HR up to 480 BPM (Allen 2007). Confirm only `ppg_green` enters features.

### EDA/ECG exclusion enforcement

- [ ] `Grep "EXCLUDED_FEATURE_PREFIXES" --glob "**/*.py"`
- [ ] `Read src/data/datasets.py` — verify the prefix tuple is `('ecg_', 'eda_')`
- [ ] `Read src/data/raw_window_dataset.py` — verify `RAW_CHANNELS` does not include `ecg` or `eda`
- [ ] `Grep "'ecg'" --glob "src/streaming/**/*.py"` — should still produce features for diagnostics, but the model input must not consume them. Verify by tracing how streaming feature dicts are filtered before entering the model.

---

## Phase 3 — Feature extraction (offline ↔ online parity)

- [ ] List every public function in `src/features/*.py`
- [ ] List every public function in `src/streaming/*.py`
- [ ] Map offline → online (or note **MISSING ONLINE**)
- [ ] Map online → offline (or note **MISSING OFFLINE**)
- [ ] `Glob "tests/**/*parity*.py"` and `Glob "tests/**/*streaming*.py"` — list parity tests
- [ ] For each (offline, online) pair without a parity test → list as gap in `## Coverage gaps`

### Baseline normalization

- [ ] `Grep "baseline" --glob "src/features/**/*.py"` and same for streaming
- [ ] Confirm baseline window = first 90–120 s of recording (Cifrek et al. 2009)
- [ ] Per-subject or per-recording? (CLAUDE.md says per-recording — verify)
- [ ] Fall-back behavior if first 90 s contains motion (acc-mag > threshold)

### EMG fatigue features

- [ ] MNF formula: `sum(f * P(f)) / sum(P(f))` (De Luca 1997)
- [ ] MDF formula: median frequency of PSD (Phinyomark et al. 2012)
- [ ] FInsm5: `M(-1) / M(5)` where `M(k) = sum(f^k * P(f))` (Dimitrov et al. 2006). Verify `k=-1` not `k=1`.
- [ ] Welch parameters (`nperseg`, `noverlap`, `window`) consistent across MNF/MDF/FInsm5 (Welch 1967)
- [ ] Window size 500 ms, hop 100 ms — check actual values in code

### Online normalization

- [ ] `Grep "Welford" --glob "src/streaming/**/*.py"` — should find one (Welford 1962)
- [ ] If absent, note as gap; full-pass z-score won't work in streaming

---

## Phase 4 — Training & cross-validation

### CV grouping

- [ ] Open `src/pipeline/train.py` and `scripts/train_optuna.py`
- [ ] Find `GroupKFold` / `LeaveOneGroupOut` calls — what's the `groups` argument?
- [ ] If `groups = recording_id`: **bug** (CLAUDE.md: same subject can have multiple recordings, group on `subject_name` per Participants.xlsx) (Saeb et al. 2017).
- [ ] If `groups = subject_name`: confirm subject names are deduplicated correctly (case, whitespace).

### Leakage hotspots

- [ ] Feature selection: where is it run? Inside the fold (good) or on full dataset (leak) (Saeb et al. 2017, Little et al. 2017)?
- [ ] Standard scaler / quantile transformer: fit on train fold only?
- [ ] Per-subject baseline: computed from each recording's own first-N seconds → fine; verified to **not** include test-set future windows.

### Class imbalance

- [ ] Exercise: 4 classes, ~3 sets each → 25 % each. If skewed, check `class_weight="balanced"` (RandomForest) or `is_unbalance / class_weight` (LightGBM, Ke et al. 2017).
- [ ] Phase: concentric/eccentric/iso — iso underrepresented. Note any oversampling.

### Multi-task loss

- [ ] `Grep "uncertainty" --glob "src/**/*.py"` — Kendall et al. 2018
- [ ] If fixed weights: are they justified in `model_card.md`?
- [ ] Loss masking for partial labels (some windows have no RPE because not in active set) — verified?

### Determinism

- [ ] `Grep "set_seed\|seed_everything\|np.random.seed\|torch.manual_seed" --glob "src/**/*.py"`
- [ ] Confirm: numpy + torch + python's random + torch.cuda all seeded
- [ ] `cudnn.deterministic = True` set?
- [ ] Optuna sampler seed set?

### Convergence sanity

- [ ] Read last 5 `runs/*/logs/*.log` (or equivalent) — train loss vs val loss
- [ ] Train R² >> val R² → overfit (likely on this 9-recording dataset)
- [ ] Seed-to-seed std on validation > 0.1 R² → unstable

---

## Phase 5 — Result analysis

- [ ] List runs sorted by mtime: `Glob "runs/*"` — pick last 5
- [ ] For each: read `model_card.md` and `metrics.json`
- [ ] List CSVs: `Glob "results/**/*.csv"`. Read at least: `results/v17_master_comparison.csv`, `results/v20_all_results.csv`, anything under `results/Final/`.
- [ ] Build per-task summary table:

| Task | Best metric (this project) | Lit ceiling | Gap | Likely cause |
|------|----------------------------|-------------|-----|--------------|
| Fatigue (RPE) | R² = ? | ~0.5 (Borg 1982 RPE-lactate r ≈ 0.7 → R² ≈ 0.5) | | |
| Exercise | F1 = ? | > 0.95 (Yang et al. 2015 for 4-class HAR) | | |
| Phase | F1 = ? | state-machine ~0.90 (Bonomi et al. 2009) | | |
| Reps | F1 vs joint-GT = ? | > 0.95 (Sánchez-Medina & González-Badillo 2011) | | |

- [ ] If R² > 0.7 on per-set fatigue with subject-wise CV → **leakage suspect** (Borg 1982, Saeb et al. 2017)
- [ ] Squat ↔ deadlift confusion on exercise: known issue; quantify
- [ ] Phase: state-machine vs ML — compare numbers, recommend the better
- [ ] Reps: under-count, over-count, or off-by-one? Look at confusion patterns

---

## Phase 6 — Improvement proposals (top 5 only)

Build the table. **Top 5 only**, ranked by `expected_effect / cost`. Each row must cite from `literature-references`.

Candidate ideas (pick the 5 that apply, do not list all):

| Candidate | When to recommend | Reference |
|-----------|-------------------|-----------|
| Move feature selection inside CV fold | Currently fit on full dataset | Saeb et al. 2017 |
| Per-subject EMG baseline normalization | Currently per-recording with same subject having multiple recordings | Cifrek et al. 2009 |
| Velocity-loss feature for fatigue | Not currently computed; strong RPE proxy | Sánchez-Medina & González-Badillo 2011 |
| Uncertainty-weighted multi-task loss | Currently fixed weights | Kendall et al. 2018 |
| TCN with dilated causal convs for phase | If phase F1 < state-machine F1 | Bai et al. 2018 |
| RIR-anchored RPE preprocessing | If RPE distribution is bimodal at extremes | Helms et al. 2016 |
| AdamW + cosine LR warm restarts | If convergence is unstable | Loshchilov & Hutter 2017, 2019 |
| Switch CV grouping from recording_id to subject_name | If currently grouped by recording_id and subjects span multiple recordings | Saeb et al. 2017 |
| Add SHAP-based feature importance for thesis | For interpretability section | Lundberg & Lee 2017 |
| Causal padding audit on 1D-CNN | If CNN currently uses center-padded conv (non-causal) | Bai et al. 2018 |

---

## Phase 7 — Three questions for the user

Use `AskUserQuestion` with three questions in one call:

1. **CLAUDE.md update?**
   - "Yes, update CLAUDE.md to match code"
   - "No, leave CLAUDE.md alone"
   - "Show me the mismatch list first"

2. **Which task to iterate on?**
   - 3–4 task/model options, each with the headroom estimate from Phase 5
   - "Don't iterate yet — I'll review the report first"

3. **Tweaking style?**
   - "Aggressive (many Optuna trials, GPU all-night, /compare-all-overnight)"
   - "Moderate (10–20 targeted trials, one or two architectures)"
   - "Conservative (one or two changes, easy to revert)"

After answers: append a short "## Next actions agreed" subsection in the report and stop. Do not start any work.
