"""Passive artifact score: a small frequency-domain model, used as a secondary signal.

Features are computed per frame on the greyscale 320x240 extract and averaged:
high-frequency energy ratio, blockiness at the 8x8 grid, chroma variance, and
temporal noise residual. A logistic regression on standardised features is
trained by tools/train_artifact.py on a disjoint clip split. If no model file is
present the check returns a neutral 0.5 and says so, rather than pretending.
"""
from __future__ import annotations

import json
from pathlib import Path

import cv2
import numpy as np

FEATURES = ["hf_ratio", "blockiness", "chroma_var", "noise_residual", "edge_density"]


def frame_features(path: Path) -> dict:
    img = cv2.imread(str(path), cv2.IMREAD_COLOR)
    if img is None:
        return {k: 0.0 for k in FEATURES}
    grey = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY).astype(np.float32) / 255.0
    lap = cv2.Laplacian(grey, cv2.CV_32F, ksize=3)
    hf = float(lap.var()) / (float(grey.var()) + 1e-6)

    gx = np.abs(np.diff(grey, axis=1))
    col_means = gx.mean(axis=0)
    boundary = col_means[7::8].mean() if col_means.size >= 8 else 0.0
    interior = np.delete(col_means, np.s_[7::8]).mean() if col_means.size >= 9 else 0.0
    blockiness = float(boundary / (interior + 1e-6))

    ycrcb = cv2.cvtColor(img, cv2.COLOR_BGR2YCrCb)
    chroma_var = float(ycrcb[:, :, 1].var() + ycrcb[:, :, 2].var()) / 2.0 / 255.0

    blur = cv2.GaussianBlur(grey, (3, 3), 0)
    noise = float(np.std(grey - blur))

    edges = cv2.Canny((grey * 255).astype(np.uint8), 60, 160)
    edge_density = float((edges > 0).mean())

    return {
        "hf_ratio": hf,
        "blockiness": blockiness,
        "chroma_var": chroma_var,
        "noise_residual": noise,
        "edge_density": edge_density,
    }


def video_features(frames: list[Path]) -> dict:
    rows = [frame_features(p) for p in frames[::3][:24]]
    out = {k: float(np.mean([r[k] for r in rows])) for k in FEATURES}
    # Temporal noise: mean absolute difference between consecutive frames in
    # flat regions, which re-encoders and generators tend to smooth.
    diffs = []
    prev = None
    for p in frames[:60]:
        img = cv2.imread(str(p), cv2.IMREAD_GRAYSCALE)
        if img is None:
            continue
        img = img.astype(np.float32) / 255.0
        if prev is not None and prev.shape == img.shape:
            d = np.abs(img - prev)
            flat = d[d < np.percentile(d, 60)] if d.size else d
            if flat.size:
                diffs.append(float(flat.mean()))
        prev = img
    out["temporal_noise"] = float(np.mean(diffs)) if diffs else 0.0
    return out


def _sigmoid(x: float) -> float:
    return 1.0 / (1.0 + np.exp(-x))


def run(frames: list[Path], model_path: str) -> dict:
    feats = video_features(frames)
    path = Path(model_path)
    if not path.exists():
        return {
            "name": "artifact",
            "passed": True,
            "score": 0.5,
            "p_fake": 0.5,
            "features": {k: round(v, 5) for k, v in feats.items()},
            "reason": "artifact_model_missing",
            "trained": False,
        }
    model = json.loads(path.read_text())
    names = model["features"]
    mean = np.asarray(model["mean"], dtype=float)
    std = np.asarray(model["std"], dtype=float)
    w = np.asarray(model["weights"], dtype=float)
    x = np.asarray([feats.get(n, 0.0) for n in names], dtype=float)
    z = float(((x - mean) / std) @ w + model["bias"])
    p_fake = float(_sigmoid(z))
    threshold = float(model.get("threshold", 0.5))
    return {
        "name": "artifact",
        "passed": bool(p_fake < threshold),
        "score": round(1.0 - p_fake, 4),
        "p_fake": round(p_fake, 4),
        "threshold": threshold,
        "features": {k: round(v, 5) for k, v in feats.items()},
        "trained": True,
    }
