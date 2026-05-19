# Strength-RT pipeline audit — {{DATE}}

**Auditor:** Claude (audit-pipeline skill)
**Repo HEAD:** {{GIT_SHA}}
**Branch:** {{GIT_BRANCH}}
**Working tree clean:** {{TRUE_OR_FALSE}}

> Read-only methodological audit. No code, configs, or CLAUDE.md were modified by this run. The closing section lists agreed next actions but those have not been executed yet.

---

## Executive summary

(3–5 sentences. What is healthy, what is broken, what should change first. No citations here — they go in the body.)

---

## Phase 0 — Discovery

### Factual pipeline description (from code)

(One paragraph. What runs, in what order, with what inputs and outputs. Reference file paths.)

### CLAUDE.md ↔ code mismatches

| # | CLAUDE.md says | Code does | Location | Severity |
|---|----------------|-----------|----------|----------|
| 1 |                |           | `src/...` | high / med / low |

If zero mismatches, write "No mismatches found." and move on.

---

## Phase 1 — Dataset verification

### Recording inventory

| recording_id | subject_name | duration (min) | n_sets | RPE missing? | Pearson (alignment) |
|--------------|--------------|----------------|--------|---------------|---------------------|

### Sample-rate verification (vs CLAUDE.md hardware table)

| modality | claimed fs | measured fs | status |
|----------|------------|-------------|--------|
| ECG | 500 Hz | | OK / MISMATCH |
| EMG | 2000 Hz | | |
| EDA | 50 Hz | | |
| Temp | 1 Hz | | |
| Acc | 100 Hz | | |
| PPG-green | 100 Hz | | |

### Quality flags

- (NaN-rate hits, gaps > 10 × median Δt, non-monotonic timestamps, Pearson < 0.7, RPE out of range)
- If none: "No quality flags."

### `data/labeled/` coverage

(One line: N parquet files / N expected. Schema spot-check pass/fail.)

---

## Phase 2 — Filtering & alignment audit

### EMG envelope path (`src/labeling/align.py`)

- **Operation order observed:** (state actual order)
- **Anti-aliasing margin for 20:1 decimation:** (note Nyquist budget) — Oppenheim & Schafer 2010
- **Bandpass before squaring?** Yes / No — Merletti & Parker 2004
- **Findings:**
  - (bullet per issue)

### Causal vs non-causal (streaming hygiene)

| Pattern | Hits in `src/streaming/` | Hits in `src/features/` | Status |
|---------|--------------------------|--------------------------|--------|
| `filtfilt` | 0 expected | allowed | |
| `savgol_filter` | 0 expected | allowed | |
| Full-signal `find_peaks` | 0 expected | allowed | |

### IIR state persistence in streaming

(Note whether each streaming filter persists `zi` between chunks — Oppenheim & Schafer 2010.)

### Filter parameters per modality

| modality | observed filter | expected (CLAUDE.md) | reference | OK? |
|----------|------------------|----------------------|-----------|-----|
| ECG | | 0.5–40 BP + 50 notch | Pan & Tompkins 1985 | |
| EMG | | 20–450 BP + 50 notch | De Luca 1997 | |
| Acc | | 0.5–20 BP after magnitude | Bonomi et al. 2009 | |
| PPG-green | | 0.5–8 BP | Allen 2007 | |
| Temp | | 0.1 LP | — | |
| EDA | | excluded | Greco et al. 2016 | |

### EDA / ECG exclusion enforcement

- `EXCLUDED_FEATURE_PREFIXES` in `src/data/datasets.py`: (value)
- `RAW_CHANNELS` in `src/data/raw_window_dataset.py`: (value)
- Status: enforced / leak detected

---

## Phase 3 — Feature extraction (offline ↔ online parity)

### Per-feature parity map

| feature | offline (`src/features/`) | online (`src/streaming/`) | parity test? |
|---------|----------------------------|----------------------------|--------------|
| EMG MNF |  |  |  |
| EMG MDF |  |  |  |
| EMG FInsm5 |  |  |  |
| EMG RMS |  |  |  |
| Acc magnitude |  |  |  |
| PPG HR |  |  |  |
| Temp slope |  |  |  |

### Coverage gaps

- (list features with no online counterpart, or no parity test)

### Baseline normalization

- Window: (90–120 s? other?) — Cifrek et al. 2009
- Scope: per-recording / per-subject — (note which, and whether subjects spanning multiple recordings get a single shared baseline or one per recording)
- Fallback if baseline window is contaminated with motion: (yes / no / how)

### EMG fatigue feature formulas

- MNF formula matches De Luca 1997: yes / no
- MDF formula matches Phinyomark et al. 2012: yes / no
- FInsm5 = M(-1)/M(5) per Dimitrov et al. 2006: yes / no
- Welch parameters (`nperseg`, `noverlap`, `window`) consistent across the three: yes / no — Welch 1967

### Online normalization

- Welford running stats present in streaming? — Welford 1962
- (location)

---

## Phase 4 — Training & cross-validation

### CV grouping

- Grouping field used: `recording_id` / `subject_name` / other
- Same subject across multiple recordings? Yes / No — verified via Participants.xlsx
- Verdict: leak-safe / leak-prone — Saeb et al. 2017, Little et al. 2017

### Leakage hotspots

| Step | Inside fold? | Notes |
|------|--------------|-------|
| Feature selection |  |  |
| Standardization / scaling |  |  |
| Per-subject baseline |  |  |
| Quantile / target transforms |  |  |

### Class imbalance handling

- Exercise (4 classes): (`class_weight` set? sample weighting?)
- Phase (3 classes): (iso underrepresented?)

### Multi-task loss weighting

- Strategy: fixed / learned / uncertainty (Kendall et al. 2018)
- Justification documented in `model_card.md`?

### Determinism

- numpy / torch / python.random / cuda seeded: yes / no
- `cudnn.deterministic = True`: yes / no
- Optuna sampler seeded: yes / no — Akiba et al. 2019

### Convergence sanity (last 5 runs)

| run | task | train R²/F1 | val R²/F1 | gap | seed-std |
|-----|------|-------------|-----------|-----|----------|

---

## Phase 5 — Result analysis

### Per-task summary

| Task | Best metric | Lit ceiling | Gap | Likely cause |
|------|-------------|-------------|-----|--------------|
| Fatigue (RPE 1–10) | R² = | ~0.5 (Borg 1982) | | |
| Exercise (4-class) | F1 = | > 0.95 (Yang et al. 2015) | | |
| Phase (3-class) | F1 = | ~0.90 state-machine (Bonomi et al. 2009) | | |
| Reps vs joint-GT | F1 = | > 0.95 (Sánchez-Medina & González-Badillo 2011) | | |

### Diagnostics

- **Fatigue:** (R² value, leakage suspicion, RPE distribution shape, baseline-norm impact)
- **Exercise:** (confusion matrix highlights — e.g. squat ↔ deadlift)
- **Phase:** (state-machine F1 vs ML F1 head-to-head)
- **Reps:** (under/over-count, off-by-one analysis vs joint-GT)

### State-machine vs ML (phase + reps)

(Recommend the one that wins per task, citing motion-rep-detection skill rule: ML fallback only if state-machine < 0.85.)

---

## Phase 6 — Improvement proposals (top 5)

| # | Proposal | Expected effect | Cost (h) | Reference |
|---|----------|-----------------|----------|-----------|
| 1 |          |                 |          |           |
| 2 |          |                 |          |           |
| 3 |          |                 |          |           |
| 4 |          |                 |          |           |
| 5 |          |                 |          |           |

(One short paragraph per row below the table explaining the reasoning if needed.)

---

## Phase 7 — Questions for the user

(Filled in after the `AskUserQuestion` call.)

### Q1 — Update CLAUDE.md to match code?
Answer: …

### Q2 — Which task to iterate on?
Answer: …

### Q3 — Tweaking style?
Answer: …

### Next actions agreed
- (one bullet per agreed action — but NOT executed by this skill)

---

## References

(Alphabetical by first author. Copy entries verbatim from `.claude/skills/literature-references/SKILL.md`. Only include refs cited above.)

- Allen, J. (2007). Photoplethysmography and its application in clinical physiological measurement. *Physiological Measurement*, 28(3), R1.
- Bai, S., Kolter, J. Z., & Koltun, V. (2018). An empirical evaluation of generic convolutional and recurrent networks for sequence modeling. *arXiv preprint arXiv:1803.01271*.
- Bonomi, A. G., Goris, A. H., Yin, B., & Westerterp, K. R. (2009). Detection of type, duration, and intensity of physical activity using an accelerometer. *Medicine & Science in Sports & Exercise*, 41(9), 1770–1777.
- Borg, G. A. (1982). Psychophysical bases of perceived exertion. *Medicine and Science in Sports and Exercise*, 14(5), 377–381.
- (… add the rest, alphabetical)

---

## Appendix A — Files read

(List of file paths read during the audit, grouped by phase. Helpful for re-running or for the user to verify completeness.)

## Appendix B — Files NOT read (and why)

(Anything the auditor explicitly skipped — e.g. archived / deprecated scripts, vendored notebooks. Justify.)
