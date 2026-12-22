"""Passive artifact score: a small frequency-domain model, used as a secondary signal.

Two ways to read the same features.

Without a calibration profile the score comes from a global logistic model trained
by tools/train_artifact.py on a disjoint clip split: standardised features, a weight
per feature, a bias. It answers "does this look like the average fake in the
training set", which is the wrong question for a specific phone in a specific room.

With a profile (see checks/profile.py) the frames are first illumination-normalised
and then measured against that device's own baseline and noise floor, so the
question becomes "does this look like this camera, in this light, behaving as it
usually does". The score comes with a confidence, which the fusion uses to decide
how much the artifact cue should count.

Either way, if no model and no profile are present the check returns a neutral 0.5
and says so rather than pretending.
"""
from __future__ import annotations

import json
from pathlib import Path

import cv2
import numpy as np

from checks import profile as profile_mod

FEATURES = ["hf_ratio", "blockiness", "chroma_var", "noise_residual", "edge_density"]


def frame_features(path: Path, profile: dict | None = None) -> dict:
    img = cv2.imread(str(path), cv2.IMREAD_COLOR)
    if img is None:
        return {k: 0.0 for k in FEATURES}
    if profile is not None:
        img = profile_mod.normalise(img, profile.get("ref_luma") or None)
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


def video_features(frames: list[Path], profile: dict | None = None) -> dict:
    return video_features_detailed(frames, profile)[0]


def video_features_detailed(frames: list[Path], profile: dict | None = None) -> tuple[dict, list[dict]]:
    sampled = frames[::3][:24]
    rows = [frame_features(p, profile) for p in sampled]
    if not rows:
        return {k: 0.0 for k in FEATURES + ["temporal_noise"]}, []
    out = {k: float(np.mean([r[k] for r in rows])) for k in FEATURES}
    # Temporal noise: mean absolute difference between consecutive frames in
    # flat regions, which re-encoders and generators tend to smooth.
    diffs = []
    prev = None
    for p in frames[:60]:
        img = cv2.imread(str(p), cv2.IMREAD_GRAYSCALE)
        if img is None:
            continue
        if profile is not None:
            img = cv2.cvtColor(
                profile_mod.normalise(cv2.cvtColor(img, cv2.COLOR_GRAY2BGR), profile.get("ref_luma") or None),
                cv2.COLOR_BGR2GRAY,
            )
        img = img.astype(np.float32) / 255.0
        if prev is not None and prev.shape == img.shape:
            d = np.abs(img - prev)
            flat = d[d < np.percentile(d, 60)] if d.size else d
            if flat.size:
                diffs.append(float(flat.mean()))
        prev = img
    out["temporal_noise"] = float(np.mean(diffs)) if diffs else 0.0
    return out, rows


def _sigmoid(x: float) -> float:
    return 1.0 / (1.0 + np.exp(-x))


def run(frames: list[Path], model_path: str, profile: dict | None = None) -> dict:
    feats, per_frame = video_features_detailed(frames, profile)

    if profile is not None:
        names = profile["features"]
        mean = np.asarray(profile["mean"], dtype=float)
        scale = np.asarray(profile["scale"], dtype=float)
        dists = []
        for row in per_frame:
            x = np.asarray([float(row.get(n, 0.0)) for n in names], dtype=float)
            z = (x - mean) / scale
            dists.append(float(np.sqrt(np.mean(z * z))))
        scored = profile_mod.score(feats, profile, dists, len(frames))
        threshold = 0.5
        return {
            "name": "artifact",
            "passed": bool(scored["score"] >= threshold),
            "score": scored["score"],
            "p_fake": scored["p_fake"],
            "confidence": scored["confidence"],
            "distance": scored["distance"],
            "midpoint": scored["midpoint"],
            "threshold": threshold,
            "profile_id": scored["profile_id"],
            "mode": "profile",
            "features": {k: round(v, 5) for k, v in feats.items()},
            "trained": True,
        }

    path = Path(model_path)
    if not path.exists():
        return {
            "name": "artifact",
            "passed": True,
            "score": 0.5,
            "p_fake": 0.5,
            "confidence": 1.0,
            "mode": "none",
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
        # A global model has no notion of this device's noise, so it reports full
        # confidence in its own score and lets the fusion treat it as it always has.
        "confidence": 1.0,
        "mode": "global",
        "threshold": threshold,
        "features": {k: round(v, 5) for k, v in feats.items()},
        "trained": True,
    }
