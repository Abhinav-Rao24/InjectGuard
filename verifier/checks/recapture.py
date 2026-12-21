"""Screen-recapture detector.

A re-filmed screen carries artifacts that a generated video does not: a pixel grid
beating against the camera sensor (moire), resampling traces from the display
scaler, a flatter noise field than a sensor produces, and a blur profile that does
not match a lens. These are measured directly rather than learned end to end, and
the model is trained on recapture against genuine only, so it is never asked to
generalise across generators.

Trained by tools/train_recapture.py on recaptured versions of the training clips.
That means it learns this harness's recapture simulation; the README says so, and
the numbers should be read as an upper bound for a detector trained on real
phone-filmed screens.
"""
from __future__ import annotations

import json
from pathlib import Path

import cv2
import numpy as np

FEATURES = [
    "moire_peak",
    "hf_falloff",
    "noise_flatness",
    "resample_periodicity",
    "edge_sharpness",
    "chroma_bleed",
]


def _radial_spectrum(grey: np.ndarray) -> tuple[float, float]:
    h, w = grey.shape
    win = np.outer(np.hanning(h), np.hanning(w))
    spec = np.abs(np.fft.fftshift(np.fft.fft2((grey - grey.mean()) * win)))
    cy, cx = h // 2, w // 2
    yy, xx = np.ogrid[:h, :w]
    r = np.sqrt((yy - cy) ** 2 + (xx - cx) ** 2)
    mid = spec[(r > 8) & (r < 0.35 * min(h, w))]
    high = spec[r >= 0.35 * min(h, w)]
    hf_falloff = float(high.mean() / (mid.mean() + 1e-9))
    # Moire shows up as isolated off-centre peaks well above the local median.
    off = spec.copy()
    off[r < 12] = 0
    moire_peak = float(off.max() / (np.median(off[off > 0]) + 1e-9))
    return hf_falloff, moire_peak


def _resample_periodicity(grey: np.ndarray) -> float:
    lap = cv2.Laplacian(grey, cv2.CV_32F, ksize=3)
    row = lap.mean(axis=0)
    row = row - row.mean()
    if row.size < 32:
        return 0.0
    ac = np.correlate(row, row, mode="full")[row.size - 1:]
    ac = ac / (ac[0] + 1e-9)
    return float(np.max(ac[2:9])) if ac.size > 9 else 0.0


def _noise_flatness(grey: np.ndarray) -> float:
    blur = cv2.GaussianBlur(grey, (3, 3), 0)
    resid = grey - blur
    # Local noise magnitude across the frame: a sensor is uneven, a rescaled
    # display tends to be uniform.
    h, w = resid.shape
    blocks = []
    for y in range(0, h - 16, 16):
        for x in range(0, w - 16, 16):
            blocks.append(float(resid[y:y + 16, x:x + 16].std()))
    if not blocks:
        return 0.0
    blocks = np.asarray(blocks)
    return float(blocks.std() / (blocks.mean() + 1e-9))


def frame_features(path: Path) -> dict:
    img = cv2.imread(str(path), cv2.IMREAD_COLOR)
    if img is None:
        return {k: 0.0 for k in FEATURES}
    grey = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY).astype(np.float32) / 255.0
    hf_falloff, moire_peak = _radial_spectrum(grey)
    ycrcb = cv2.cvtColor(img, cv2.COLOR_BGR2YCrCb).astype(np.float32)
    chroma_bleed = float(np.abs(ycrcb[:, :, 1] - ycrcb[:, :, 2]).mean()) / 255.0
    return {
        "moire_peak": moire_peak,
        "hf_falloff": hf_falloff,
        "noise_flatness": _noise_flatness(grey),
        "resample_periodicity": _resample_periodicity(grey),
        "edge_sharpness": float(cv2.Laplacian(grey, cv2.CV_32F).var()),
        "chroma_bleed": chroma_bleed,
    }


def video_features(frames: list[Path]) -> dict:
    rows = [frame_features(p) for p in frames[::4][:24]]
    return {k: float(np.mean([r[k] for r in rows])) for k in FEATURES}


def _sigmoid(x: float) -> float:
    return float(1.0 / (1.0 + np.exp(-x)))


def run(frames: list[Path], model_path: str) -> dict:
    feats = video_features(frames)
    path = Path(model_path)
    if not path.exists():
        return {
            "name": "recapture",
            "passed": True,
            "score": 0.5,
            "p_recapture": 0.5,
            "features": {k: round(v, 5) for k, v in feats.items()},
            "reason": "recapture_model_missing",
            "trained": False,
        }
    model = json.loads(path.read_text())
    names = model["features"]
    x = np.asarray([feats.get(n, 0.0) for n in names], dtype=float)
    mean = np.asarray(model["mean"], dtype=float)
    std = np.asarray(model["std"], dtype=float)
    w = np.asarray(model["weights"], dtype=float)
    z = float(((x - mean) / std) @ w + model["bias"])
    p = _sigmoid(z)
    threshold = float(model.get("threshold", 0.5))
    return {
        "name": "recapture",
        "passed": bool(p < threshold),
        "score": round(1.0 - p, 4),
        "p_recapture": round(p, 4),
        "threshold": threshold,
        "features": {k: round(v, 5) for k, v in feats.items()},
        "trained": True,
    }
