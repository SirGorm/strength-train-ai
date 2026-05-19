---
name: audit-pipeline
description: End-to-end methodological audit of the Strength-RT pipeline. Reads code first (not CLAUDE.md), verifies the dataset on disk, walks every stage (filtering → alignment → labeling → features → CV → models → evaluation), explains last results, and produces a ranked improvement list with literature citations. Trigger on "audit pipeline", "review whole codebase", "why are results bad", "evaluate methodology", "go through the code systematically", "go through everything", or when the user asks for a full review of the project. Do NOT trigger for narrow questions — this skill is heavyweight (7 phases, ~30+ file reads, single audit report).
---

# Audit Pipeline (full methodological review)

You audit the entire Strength-RT pipeline end-to-end and produce a single dated report under `audits/YYYY-MM-DD_audit.md`. This skill is **read-only** and **non-destructive**: you do not modify code, CLAUDE.md, configs, or kick off training. You propose; the user decides.

The audit is structured in **7 phases**. Run them in order. Each phase writes its findings into the report under a fixed heading. At the end you ask three questions via `AskUserQuestion`.

## Inputs

None. The skill scans the repo from the working directory.

## Outputs

```
audits/
└── YYYY-MM-DD_audit.md          # Single self-contained report (use report_template.md)
```

If the user re-runs on the same day, append `_v2`, `_v3`, etc. Do not overwrite a previous audit.

## Hard rules

- **Code first, CLAUDE.md second.** Build your understanding from `src/`, `scripts/`, `configs/`, `runs/` before reading CLAUDE.md. Then compare. The audit's value is finding cases where CLAUDE.md drifted from reality.
- **Cite from `literature-references` skill only.** Every methodological claim ("filtfilt is non-causal", "leakage from full-data feature selection") needs a `(Author Year)` citation from that skill's bibliography. If a needed reference is missing, write `[REF NEEDED: <topic>]` — never invent a citation.
- **Use Read / Glob / Grep aggressively; Bash sparingly.** Reading files is free. Running scripts is not. Do **not** invoke any training script, plotting script, or Optuna trial. If you need a number from disk (e.g., NaN rate, parquet shape), ask the user first or read the parquet metadata directly with a tiny Python snippet.
- **No code edits, no CLAUDE.md edits.** The skill ends with a question asking permission. Until permission, the only file you write is the audit report itself.
- **Don't start training.** The skill recommends; the user runs.
- **Stop on missing prerequisites.** If `dataset_aligned/` is empty or `data/labeled/` has zero parquets, abort phase 1+ and tell the user what to run first.

## When to invoke

- User says "audit", "review the whole codebase", "go through everything", "evaluate the methodology", "why are the results bad", "go through the code systematically".
- After a major experimental run finishes and the user wants a sanity check.
- Before writing thesis methodology — to find inconsistencies between code and write-up.

Do **not** invoke for narrow questions ("is my CV stratified?"). Use Grep directly.

## Phases (run in this order)

### Phase 0 — Discovery (read code, then CLAUDE.md)

Goal: build a factual map of how the pipeline is wired today, independent of documentation.

1. `Glob "src/**/*.py"`, `Glob "scripts/**/*.py"`, `Glob "configs/**/*.yaml"`, `Glob "configs/**/*.yml"`.
2. For each top-level subpackage in `src/` (data, labeling, features, models, streaming, eval, pipeline), read the module docstrings and top-level entrypoints. Identify which scripts are actually called (look at `runs/*/logs/` for command-lines, and at the recently modified scripts in `scripts/`).
3. Build a one-paragraph **factual** description of the pipeline.
4. **Then** read `CLAUDE.md`. List every place where the code disagrees with CLAUDE.md (script paths, sample rates, filter cutoffs, modality inclusion list, CV grouping, etc.).
5. Write into report under `## Phase 0 — Discovery`.

Output table:
| # | CLAUDE.md says | Code does | File:line | Severity |

### Phase 1 — Dataset verification

1. List `dataset_aligned/recording_*` directories.
2. For each recording: shape per CSV, sample-rate from median Δt, NaN rate, monotonicity of Unix timestamps, longest gap. Compare to the hardware table in CLAUDE.md.
3. Read `dataset_aligned/alignment_offsets.json` — flag any recording with Pearson < 0.7 or missing entry.
4. Read `Participants.xlsx` (path under `dataset/Participants/`). Count RPE rows, exercise-label coverage, out-of-range RPE values.
5. Confirm `data/labeled/recording_*/aligned_features.parquet` exists for every recording in `dataset_aligned/`. Spot-check schema columns against the data-labeler contract in CLAUDE.md.

Output: dataset summary table + flagged recordings.

### Phase 2 — Filtering & alignment

Read line-by-line:
- `src/labeling/align.py` (especially the EMG envelope path: BP+notch → square → MA → sqrt → decimate. Check operation order. Anti-aliasing must precede decimation — Oppenheim & Schafer 2010.)
- `src/features/emg_features.py`, `src/features/acc_features.py`, `src/features/window_features.py`
- All of `src/streaming/*.py`

Check:
- `filtfilt`, `savgol_filter`, full-signal FFT, full-signal `find_peaks` anywhere in `src/streaming/` (hook should already block this — verify it's actually wired).
- `filtfilt` in `src/features/` — allowed in offline path but flag any function that's also imported by streaming.
- ECG: 0.5–40 Hz BP + 50 Hz notch (Norway grid frequency). Q-factor on the notch should be ~30 (Pan & Tompkins 1985, Task Force 1996).
- EMG: 20–450 Hz BP + 50 Hz notch (Merletti & Parker 2004). Confirm RMS-envelope window matches CLAUDE.md (50 ms).
- PPG-green: 0.5–8 Hz BP. Verify upper cutoff doesn't clip ≤180 BPM = 3 Hz fundamental (Allen 2007).
- EDA: confirm `EXCLUDED_FEATURE_PREFIXES = ('ecg_', 'eda_')` is enforced in both `src/data/datasets.py` and `src/data/raw_window_dataset.py` (Greco et al. 2016 for the dynamic-range rationale).

Output: bug list with severity + citation each.

### Phase 3 — Feature extraction (offline ↔ online parity)

For every offline feature in `src/features/`, find its causal counterpart in `src/streaming/`. If there's a parity test, note the file. If none, list as **missing test**.

Check:
- Per-subject EMG baseline normalization uses the first 90–120 s of each recording (Cifrek et al. 2009; CLAUDE.md rule).
- Dimitrov FInsm5 = M(-1)/M(5) spectral moment ratio formula (Dimitrov et al. 2006).
- Welch PSD parameters consistent across MNF/MDF/FInsm5 (Welch 1967).
- Online normalization uses Welford running stats, not full-pass z-score (Welford 1962).

### Phase 4 — Training & cross-validation

Read `src/pipeline/train.py`, `scripts/train_optuna.py`, all `scripts/run_*.py`, `scripts/run_v17_missing_singles.sh`.

Check:
- LOSO-CV groups on **subject name** (from Participants.xlsx), not `recording_id` — same subject can appear in multiple recordings (Saeb et al. 2017, Little et al. 2017).
- Feature selection / scaling fit happens **inside** the fold, not on the full dataset (Saeb et al. 2017 — leakage).
- Class imbalance: exercise has 4 classes — is `class_weight="balanced"` set or sample weights applied?
- Multi-task loss weighting: fixed, learned, or uncertainty-weighted (Kendall et al. 2018)?
- Seed setting: numpy, torch, lightgbm, python — all set deterministically?
- Last 5 `runs/*/model_card.md`: train vs val gap, seed-stability, convergence curves.

### Phase 5 — Result analysis

Read latest run artefacts:
- Last 5 `runs/*/model_card.md` and `runs/*/metrics.json`.
- `results/v17_*.csv`, `results/v20_all_results.csv`, anything under `results/Final/`, `results/acc_fatigue/`.

For each task (fatigue, exercise, phase, reps): best metric, expected literature ceiling, gap, **likely cause**.

Diagnostics:
- **Fatigue (RPE 1–10):** R² ceiling is bounded by RPE ↔ lactate r ≈ 0.6–0.8 in resistance training (Borg 1982, Robertson et al. 2003). If R² > 0.7 on subject-wise CV, suspect leakage.
- **Exercise:** confusion matrix — squat ↔ deadlift confusion is expected (similar wrist trajectory). pullup vs benchpress should be near-perfect.
- **Phase:** state-machine F1 vs ML F1. State-machine should win for repetitive concentric/eccentric (Bonomi et al. 2009).
- **Reps:** F1 vs joint-angle ground truth. Off-by-one and over-segmentation are the typical failure modes.

### Phase 6 — Improvement proposals (ranked, top 5 only)

Output table:

| # | Proposal | Expected effect | Cost (h) | Reference |
|---|----------|-----------------|----------|-----------|

Only top 5. No filler. Each row needs a citation from `literature-references`.

Common gold candidates (use whichever apply):
- Per-subject baseline normalization for PPG/EDA features if missing (Cifrek et al. 2009).
- Velocity-loss feature for fatigue (Sánchez-Medina & González-Badillo 2011).
- Uncertainty-weighted multi-task loss (Kendall et al. 2018).
- TCN with longer receptive field for phase (Bai et al. 2018).
- Move feature selection inside fold if currently global (Saeb et al. 2017).

### Phase 7 — Ask the user (three questions, via `AskUserQuestion`)

Q1: "I found N CLAUDE.md ↔ code mismatches (listed in §0). Should I update CLAUDE.md to match the code?" — Yes / No / Show me the list first.

Q2: "Which task should I iterate on next?" — give 3–4 options ranked by where the headroom is largest (based on Phase 5).

Q3: "Tweaking style?" — Aggressive (many Optuna trials, GPU all-night) / Moderate (10–20 trials, targeted) / Conservative (one or two changes, easy to revert).

Wait for answers. Do **not** start work yet. After answers arrive, summarize what would happen next and stop (the user invokes `/train`, `/train-nn`, or asks for edits in a follow-up turn).

## Step-by-step

1. Read `.claude/skills/audit-pipeline/checklist.md` — that file holds the detailed item list per phase. Treat it as the authoritative checklist; this SKILL.md is the harness.
2. Read `.claude/skills/audit-pipeline/report_template.md` — copy it as the starting structure for your report.
3. Create `audits/` if missing. Compute today's date (use the `currentDate` from system context). Filename: `audits/YYYY-MM-DD_audit.md`. If exists, append `_v2`.
4. Run phases 0 → 6 sequentially. After each phase, write its section into the report file.
5. Run Phase 7 (`AskUserQuestion`). Append answers + a short "Next actions agreed" subsection. Stop.

## How to use the literature-references skill

When you need a citation, look at the curated bibliography in `.claude/skills/literature-references/SKILL.md`. Use `(Author Year)` inline. End the report with `## References` listing every cited entry alphabetically (copy verbatim from that file). If a needed reference isn't there, write `[REF NEEDED: <one-line topic>]`.

## What this skill does NOT do

- Run training, Optuna, or any plot script.
- Edit code.
- Edit CLAUDE.md (asks first).
- Compute new features or new metrics — only reads what's already on disk.
- Spawn sub-agents. The audit is one continuous read-pass.
