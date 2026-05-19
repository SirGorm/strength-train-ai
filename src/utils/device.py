"""GPU detection helpers."""

from __future__ import annotations

import torch


def torch_device() -> str:
    return "cuda" if torch.cuda.is_available() else "cpu"


def lgbm_device() -> str:
    return "gpu" if torch.cuda.is_available() else "cpu"


def lgbm_params_with_device(params: dict | None = None) -> dict:
    p = dict(params or {})
    p["device_type"] = lgbm_device()
    return p


def report() -> str:
    if torch.cuda.is_available():
        return f"cuda available: {torch.cuda.get_device_name(0)}"
    return "cuda not available — using cpu"


__all__ = ["lgbm_device", "torch_device", "lgbm_params_with_device", "report"]
