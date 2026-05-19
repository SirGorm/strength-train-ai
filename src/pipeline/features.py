"""
CLI entry point for window-feature extraction.

Reads `aligned_features.parquet` (output of `src.pipeline.label`) for each
recording and writes a per-recording `window_features.parquet` that the
training pipeline (`src.pipeline.train --variant features`) consumes.

Usage
-----
  python -m src.pipeline.features --all
  python -m src.pipeline.features --all --workers 8
  python -m src.pipeline.features --recording 003
  python -m src.pipeline.features --recording 001 --recording 002
"""

from __future__ import annotations

import argparse
import os
import sys
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path

from src.features.pipeline import extract_for_recording


REPO_ROOT = Path(__file__).resolve().parent.parent.parent
DEFAULT_LABELED_DIR = REPO_ROOT / "src" / "data" / "labeled"


def _discover_recordings(labeled_dir: Path) -> list[Path]:
    return sorted(
        d for d in labeled_dir.iterdir()
        if d.is_dir() and d.name.startswith("recording_")
        and (d / "aligned_features.parquet").exists()
    )


def _process_one(rec_dir: Path, fs_grid: int) -> tuple[str, int, int]:
    """Worker for ProcessPoolExecutor — returns (name, n_rows, n_cols)."""
    aligned = rec_dir / "aligned_features.parquet"
    out = rec_dir / "window_features.parquet"
    df = extract_for_recording(aligned, fs_grid=fs_grid)
    df.to_parquet(out, index=False)
    return rec_dir.name, len(df), len(df.columns)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        description="Run window-feature extraction on labeled recordings."
    )
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument(
        "--all", action="store_true",
        help="Process every recording_*/aligned_features.parquet under --labeled-dir."
    )
    group.add_argument(
        "--recording", action="append", metavar="NNN",
        help="Process one or more specific recordings (e.g. --recording 003)."
    )
    parser.add_argument(
        "--labeled-dir", type=Path, default=DEFAULT_LABELED_DIR,
        help="Folder containing recording_*/aligned_features.parquet "
             "(default: src/data/labeled)."
    )
    parser.add_argument(
        "--fs-grid", type=int, default=100,
        help="Sample rate of the aligned grid (default: 100 Hz)."
    )
    parser.add_argument(
        "--workers", type=int, default=max(1, (os.cpu_count() or 2) - 1),
        help="Parallel worker processes (default: cpu_count - 1). "
             "Use --workers 1 for sequential processing."
    )
    parser.add_argument(
        "--overwrite", action="store_true",
        help="Re-extract even if window_features.parquet already exists."
    )
    args = parser.parse_args(argv)

    labeled_dir: Path = args.labeled_dir
    if not labeled_dir.exists():
        print(f"ERROR: labeled dir not found at {labeled_dir}", file=sys.stderr)
        return 1

    if args.all:
        rec_dirs = _discover_recordings(labeled_dir)
        print(f"Found {len(rec_dirs)} recordings with aligned_features.parquet.")
    else:
        rec_dirs = []
        for num_str in args.recording:
            d = labeled_dir / f"recording_{num_str.zfill(3)}"
            if not (d / "aligned_features.parquet").exists():
                print(f"WARNING: {d}/aligned_features.parquet missing — skipping.",
                      file=sys.stderr)
            else:
                rec_dirs.append(d)

    if not args.overwrite:
        skipped = [d for d in rec_dirs if (d / "window_features.parquet").exists()]
        rec_dirs = [d for d in rec_dirs if not (d / "window_features.parquet").exists()]
        for d in skipped:
            print(f"  skip {d.name} (window_features.parquet exists — use --overwrite)")

    if not rec_dirs:
        print("\nNothing to do.")
        return 0

    n_workers = min(args.workers, len(rec_dirs))
    print(f"\nProcessing {len(rec_dirs)} recordings with {n_workers} worker(s)...")

    ok, errors = 0, []
    if n_workers == 1:
        for rec_dir in rec_dirs:
            try:
                name, n_rows, n_cols = _process_one(rec_dir, args.fs_grid)
                print(f"  [{ok+1}/{len(rec_dirs)}] {name}  rows={n_rows}  cols={n_cols}")
                ok += 1
            except Exception as e:
                print(f"  ERROR {rec_dir.name}: {e}", file=sys.stderr)
                errors.append((rec_dir.name, str(e)))
    else:
        with ProcessPoolExecutor(max_workers=n_workers) as pool:
            futs = {pool.submit(_process_one, d, args.fs_grid): d for d in rec_dirs}
            for i, fut in enumerate(as_completed(futs), 1):
                rec_dir = futs[fut]
                try:
                    name, n_rows, n_cols = fut.result()
                    print(f"  [{i}/{len(rec_dirs)}] {name}  rows={n_rows}  cols={n_cols}")
                    ok += 1
                except Exception as e:
                    print(f"  ERROR {rec_dir.name}: {e}", file=sys.stderr)
                    errors.append((rec_dir.name, str(e)))

    print(f"\nDone. {ok} OK, {len(errors)} errors.")
    for name, err in errors:
        print(f"  {name}: {err}")
    return 0 if not errors else 1


if __name__ == "__main__":
    sys.exit(main())
