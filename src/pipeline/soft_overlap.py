"""
Compute soft_overlap_reps_<W>s columns from per-rep markers.

Implements Wang et al. 2026 (J Appl Sci Eng 31:26031038) Eq. 2:
    y_cnt(window i) = Sigma_k |[s_k, e_k) intersect [t_i, t_i+L)| / (e_k - s_k)

For each row of the labeled / windowed parquet, sums the overlap fraction
of every rep interval within the row's set against the window
[t - window_s, t]. Adds one column per requested --windows value, and a
shared `has_rep_intervals` mask.

Operates on both files per recording:
  src/data/labeled/<rec>/aligned_features.parquet     -> raw-variant training
  src/data/labeled/<rec>/window_features.parquet      -> features-variant

Idempotent — re-running overwrites the columns.

Usage
-----
  python -m src.pipeline.soft_overlap
  python -m src.pipeline.soft_overlap --windows 1.0 2.0 5.0
  python -m src.pipeline.soft_overlap --recording 003
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

import numpy as np
import pandas as pd


REPO_ROOT = Path(__file__).resolve().parent.parent.parent
DEFAULT_LABELED_DIR = REPO_ROOT / "src" / "data" / "labeled"
DEFAULT_DATASET_DIR = REPO_ROOT / "src" / "dataset"
DEFAULT_WINDOWS = (1.0, 2.0, 5.0)

REP_RE = re.compile(r"^Set:(\d+)_Rep:(\d+)$")


def build_rep_intervals(markers, kinect_sets):
    """Return {set_number: [(rep_start_unix, rep_end_unix), ...]}."""
    set_end = {int(s["set_number"]): float(s["end_unix_time"])
               for s in kinect_sets if "end_unix_time" in s}

    by_set: dict[int, list[tuple[int, float]]] = {}
    for m in markers:
        lab = m.get("label", "")
        match = REP_RE.match(lab)
        if not match:
            continue
        s_num = int(match.group(1))
        r_idx = int(match.group(2))
        unix = float(m["unix_time"])
        by_set.setdefault(s_num, []).append((r_idx, unix))

    rep_intervals: dict[int, list[tuple[float, float]]] = {}
    for s_num, lst in by_set.items():
        lst.sort()
        intervals = []
        for i in range(len(lst)):
            r_idx, t_start = lst[i]
            t_end = (lst[i + 1][1] if i + 1 < len(lst)
                     else set_end.get(s_num, t_start + 5.0))
            if t_end > t_start:
                intervals.append((t_start, t_end))
        if intervals:
            rep_intervals[s_num] = intervals
    return rep_intervals


def compute_soft_overlap(t_unix, set_nums, rep_intervals, window_s):
    n = len(t_unix)
    soft = np.zeros(n, dtype=np.float32)
    has = np.zeros(n, dtype=bool)
    for i in range(n):
        s = set_nums[i]
        if s != s:           # NaN -> not in active set
            continue
        s_int = int(round(s))
        if s_int not in rep_intervals:
            continue
        has[i] = True
        t_end = float(t_unix[i])
        t_start = t_end - window_s
        total = 0.0
        for r_start, r_end in rep_intervals[s_int]:
            ov_start = max(t_start, r_start)
            ov_end = min(t_end, r_end)
            if ov_end > ov_start:
                total += (ov_end - ov_start) / max(r_end - r_start, 1e-9)
        soft[i] = total
    return soft, has


def col_name_for(window_s: float) -> str:
    """2.0 -> 'soft_overlap_reps' (legacy alias); else 'soft_overlap_reps_<W>s'."""
    if abs(window_s - 2.0) < 1e-6:
        return "soft_overlap_reps"
    return f"soft_overlap_reps_{window_s:g}s".replace('.', '_')


def process_parquet(parquet_path: Path, rep_intervals, windows) -> dict:
    df = pd.read_parquet(parquet_path)
    if "t_unix" not in df.columns or "set_number" not in df.columns:
        return {"status": "missing_t_unix_or_set_number"}
    t_unix = df["t_unix"].to_numpy(dtype=np.float64)
    set_nums = df["set_number"].to_numpy(dtype=np.float64)
    has_any = None
    written = []
    for w in windows:
        soft, has = compute_soft_overlap(t_unix, set_nums, rep_intervals, w)
        col = col_name_for(w)
        df[col] = soft
        written.append((col, float(soft.min()), float(soft.max())))
        if has_any is None:
            has_any = has
    df["has_rep_intervals"] = (has_any if has_any is not None
                                else np.zeros(len(df), dtype=bool))
    df.to_parquet(parquet_path, index=False)
    return {"status": "ok", "n_rows": len(df), "written": written}


def _load_markers_and_sets(rec_src_dir: Path):
    mk = rec_src_dir / "markers.json"
    md = rec_src_dir / "metadata.json"
    if not (mk.exists() and md.exists()):
        return None, None
    markers = json.loads(mk.read_text())
    if isinstance(markers, dict):
        markers = markers.get("markers", [])
    metadata = json.loads(md.read_text())
    return markers, metadata.get("kinect_sets", [])


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(
        description="Add soft_overlap_reps_<W>s columns to labeled parquets."
    )
    group = ap.add_mutually_exclusive_group()
    group.add_argument(
        "--all", action="store_true",
        help="Process every recording under --labeled-dir (default)."
    )
    group.add_argument(
        "--recording", action="append", metavar="NNN",
        help="Process specific recording(s) (e.g. --recording 003)."
    )
    ap.add_argument("--labeled-dir", type=Path, default=DEFAULT_LABELED_DIR,
                    help="Folder with recording_*/aligned_features.parquet "
                         "(default: src/data/labeled).")
    ap.add_argument("--dataset-dir", type=Path, default=DEFAULT_DATASET_DIR,
                    help="Folder with recording_*/markers.json + metadata.json "
                         "(default: src/dataset).")
    ap.add_argument("--windows", type=float, nargs="+", default=list(DEFAULT_WINDOWS),
                    help="Window sizes in seconds (default: 1.0 2.0 5.0).")
    args = ap.parse_args(argv)

    if not args.labeled_dir.exists():
        print(f"ERROR: labeled dir not found: {args.labeled_dir}", file=sys.stderr)
        return 1
    if not args.dataset_dir.exists():
        print(f"ERROR: dataset dir not found: {args.dataset_dir}", file=sys.stderr)
        return 1

    if args.recording:
        rec_dirs = []
        for num_str in args.recording:
            d = args.labeled_dir / f"recording_{num_str.zfill(3)}"
            if not d.exists():
                print(f"WARNING: {d} missing -- skipping.", file=sys.stderr)
            else:
                rec_dirs.append(d)
    else:
        rec_dirs = sorted(d for d in args.labeled_dir.iterdir()
                          if d.is_dir() and d.name.startswith("recording_"))

    if not rec_dirs:
        print("No recordings to process.", file=sys.stderr)
        return 1

    print(f"Processing {len(rec_dirs)} recordings, windows={args.windows}\n")
    n_ok = n_skip = 0
    for rd in rec_dirs:
        rec_id = rd.name
        src = args.dataset_dir / rec_id
        markers, kinect_sets = _load_markers_and_sets(src)
        if markers is None:
            print(f"  {rec_id}: SKIP (missing markers/metadata at {src})")
            n_skip += 1
            continue
        rep_intervals = build_rep_intervals(markers, kinect_sets)
        if not rep_intervals:
            print(f"  {rec_id}: SKIP (no per-rep markers)")
            n_skip += 1
            continue

        any_written = False
        for parquet_name in ("aligned_features.parquet", "window_features.parquet"):
            ppath = rd / parquet_name
            if not ppath.exists():
                continue
            res = process_parquet(ppath, rep_intervals, args.windows)
            cols = [c for c, _, _ in res.get("written", [])]
            print(f"  {rec_id}/{parquet_name}: {res['status']}  "
                  f"rows={res.get('n_rows')}  cols+={cols}")
            any_written = True
        if any_written:
            n_ok += 1

    print(f"\nDone. ok={n_ok}, skipped={n_skip}.")
    return 0 if n_ok > 0 else 1


if __name__ == "__main__":
    sys.exit(main())
