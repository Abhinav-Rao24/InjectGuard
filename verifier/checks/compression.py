"""Compression history.

A stream that has been encoded twice carries the trace of both passes: DCT
coefficient histograms develop periodic gaps where the second quantiser removed
values the first left behind, and the 8x8 blocking grid appears at two phases.
A single-pass capture has one quantiser and one grid.

Features are computed on the luma of sampled frames and aggregated over the clip.
Trained on genuine versus re-encoded clips by tools/train_extra.py.
"""
from __future__ import annotations

import json
from pathlib import Path

import cv2
import numpy as np

FEATURES = ["hist_periodicity", "hist_gap", "grid_phase_ratio", "dc_step", "hf_ratio"]


def _dct_coeffs(grey: np.ndarray) -> np.ndarray:
    h, w = grey.shape
    h8, w8 = h // 8, w // 8
    blocks = grey[:h8 * 8, :w8 * 8].reshape(h8, 8, w8, 8).transpose(0, 2, 1, 3)
    flat = np.ascontiguousarray(blocks.reshape(-1, 8, 8), dtype=np.float32)
    dct = np.stack([cv2.dct(block) for block in flat])
    return dct.reshape(h8, w8, 8, 8)


def frame_features(path: Path) -> dict:
    img = cv2.imread(str(path), cv2.IMREAD_GRAYSCALE)
    if img is None:
        return {k: 0.0 for k in FEATURES}
    grey = img.astype(np.float32) / 255.0
    dct = _dct_coeffs(grey)
    # A mid-frequency AC coefficient carries the quantiser's fingerprint best.
    coeff = dct[:, :, 2, 3].ravel()
    hist, _ = np.histogram(coeff, bins=121, range=(-0.15, 0.15))
    hist = hist.astype(np.float64)
    hist = hist / (hist.sum() + 1e-9)
    # Periodicity of the histogram: double quantisation leaves a comb pattern.
    hc = hist - hist.mean()
    ac = np.correlate(hc, hc, mode="full")[len(hc) - 1:]
    ac = ac / (ac[0] + 1e-9)
    periodicity = float(np.max(ac[3:12])) if ac.size > 12 else 0.0
    gap = float((hist[::2].sum() - hist[1::2].sum()))
    # Two blocking grids: energy at the 8-pixel boundary versus the shifted grid.
    gx = np.abs(np.diff(grey, axis=1)).mean(axis=0)
    b1 = gx[7::8].mean() if gx.size > 8 else 0.0
    b2 = gx[3::8].mean() if gx.size > 8 else 0.0
    grid_phase_ratio = float(b1 / (b2 + 1e-6))
    dc_step = float(np.abs(np.diff(np.sort(np.abs(dct[:, :, 0, 0].ravel()))[:500])).mean())
    hf = float(np.abs(dct[:, :, 4:, 4:]).mean() / (np.abs(dct[:, :, :4, :4]).mean() + 1e-6))
    return {
        "hist_periodicity": periodicity,
        "hist_gap": gap,
        "grid_phase_ratio": grid_phase_ratio,
        "dc_step": dc_step,
        "hf_ratio": hf,
    }


def video_features(frames: list[Path]) -> dict:
    rows = [frame_features(p) for p in frames[::5][:20]]
    return {k: float(np.mean([r[k] for r in rows])) for k in FEATURES}


def run(frames: list[Path], model_path: str) -> dict:
    feats = video_features(frames)
    path = Path(model_path)
    if not path.exists():
        return {
            "name": "compression",
            "passed": True,
            "score": 0.5,
            "features": {k: round(v, 5) for k, v in feats.items()},
            "reason": "compression_model_missing",
            "trained": False,
        }
    model = json.loads(path.read_text())
    x = np.asarray([feats.get(n, 0.0) for n in model["features"]], dtype=float)
    z = float(((x - np.asarray(model["mean"])) / np.asarray(model["std"])) @ np.asarray(model["weights"]) + model["bias"])
    p = float(1.0 / (1.0 + np.exp(-z)))
    threshold = float(model.get("threshold", 0.5))
    return {
        "name": "compression",
        "passed": bool(p < threshold),
        "score": round(1.0 - p, 4),
        "p_reencoded": round(p, 4),
        "threshold": threshold,
        "features": {k: round(v, 5) for k, v in feats.items()},
        "trained": True,
    }
