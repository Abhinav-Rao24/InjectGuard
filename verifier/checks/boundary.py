"""Face-boundary inconsistency.

A swapped face is composited. The pixels inside the face box come from a different
capture than the pixels around the jaw, hairline and neck, so the noise field, the
blocking pattern and the chroma statistics change across that boundary. A genuine
face has one sensor and one compression history across the whole frame.

Measured as three ratios between a ring around the face box and the face interior.
Ratios near 1 mean one pipeline; large deviation means a seam.
"""
from __future__ import annotations

import json
from pathlib import Path

import cv2
import numpy as np

from .av_agreement import detect_face

FEATURES = ["noise_ratio", "block_ratio", "chroma_ratio", "edge_ratio"]


def _ring_masks(shape: tuple[int, int], box: tuple[int, int, int, int]) -> tuple[np.ndarray, np.ndarray]:
    h, w = shape
    x, y, bw, bh = box
    inner = np.zeros((h, w), np.uint8)
    outer = np.zeros((h, w), np.uint8)
    cv2.rectangle(inner, (x, y), (x + bw, y + bh), 255, -1)
    pad_x, pad_y = int(0.18 * bw), int(0.18 * bh)
    cv2.rectangle(outer, (max(0, x - pad_x), max(0, y - pad_y)),
                  (min(w - 1, x + bw + pad_x), min(h - 1, y + bh + pad_y)), 255, -1)
    ring = cv2.subtract(outer, inner)
    return inner > 0, ring > 0


def _blockiness(grey: np.ndarray, mask: np.ndarray) -> float:
    if mask.sum() < 100:
        return 0.0
    gx = np.abs(np.diff(grey, axis=1))
    col = gx.mean(axis=0)
    boundary = col[7::8].mean() if col.size > 8 else 0.0
    interior = np.delete(col, np.s_[7::8]).mean() if col.size > 9 else 0.0
    return float(boundary / (interior + 1e-6))


def frame_features(path: Path) -> dict:
    img = cv2.imread(str(path), cv2.IMREAD_COLOR)
    if img is None:
        return {k: 0.0 for k in FEATURES}
    grey = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY).astype(np.float32) / 255.0
    box = detect_face(cv2.cvtColor(img, cv2.COLOR_BGR2GRAY), min_size=max(32, grey.shape[0] // 10))
    if box is None:
        return {k: 0.0 for k in FEATURES}
    inner, ring = _ring_masks(grey.shape, box)
    if inner.sum() < 200 or ring.sum() < 200:
        return {k: 0.0 for k in FEATURES}

    blur = cv2.GaussianBlur(grey, (3, 3), 0)
    resid = grey - blur
    noise_ratio = float(resid[ring].std() / (resid[inner].std() + 1e-6))

    block_ratio = float(_blockiness(grey, ring) / (_blockiness(grey, inner) + 1e-6))

    ycrcb = cv2.cvtColor(img, cv2.COLOR_BGR2YCrCb).astype(np.float32)
    chroma = ycrcb[:, :, 1] + ycrcb[:, :, 2]
    chroma_ratio = float(chroma[ring].std() / (chroma[inner].std() + 1e-6))

    edges = cv2.Canny((grey * 255).astype(np.uint8), 60, 160) > 0
    edge_ratio = float(edges[ring].mean() / (edges[inner].mean() + 1e-6))

    return {
        "noise_ratio": noise_ratio,
        "block_ratio": block_ratio,
        "chroma_ratio": chroma_ratio,
        "edge_ratio": edge_ratio,
    }


def video_features(frames: list[Path]) -> dict:
    rows = [frame_features(p) for p in frames[::5][:24]]
    rows = [r for r in rows if any(abs(v) > 0 for v in r.values())]
    if not rows:
        return {k: 0.0 for k in FEATURES}
    return {k: float(np.median([r[k] for r in rows])) for k in FEATURES}


def run(frames: list[Path], model_path: str) -> dict:
    feats = video_features(frames)
    path = Path(model_path)
    if not path.exists():
        # Untrained fallback: a seam shows as a large deviation from 1 in any ratio.
        deviation = max(abs(feats["noise_ratio"] - 1.0), abs(feats["block_ratio"] - 1.0),
                        abs(feats["chroma_ratio"] - 1.0) / 3.0)
        score = float(max(0.0, 1.0 - deviation))
        return {
            "name": "boundary",
            "passed": bool(deviation < 0.5),
            "score": round(score, 4),
            "features": {k: round(v, 4) for k, v in feats.items()},
            "reason": "boundary_model_missing",
            "trained": False,
        }
    model = json.loads(path.read_text())
    x = np.asarray([feats.get(n, 0.0) for n in model["features"]], dtype=float)
    z = float(((x - np.asarray(model["mean"])) / np.asarray(model["std"])) @ np.asarray(model["weights"]) + model["bias"])
    p = float(1.0 / (1.0 + np.exp(-z)))
    threshold = float(model.get("threshold", 0.5))
    return {
        "name": "boundary",
        "passed": bool(p < threshold),
        "score": round(1.0 - p, 4),
        "p_swap": round(p, 4),
        "threshold": threshold,
        "features": {k: round(v, 4) for k, v in feats.items()},
        "trained": True,
    }
