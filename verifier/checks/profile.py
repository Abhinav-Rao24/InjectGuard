"""Per-device, per-environment calibration profiles.

A global artifact model is the wrong instrument for a specific phone. Every camera
has its own sensor noise, its own sharpening, its own tone curve, and every room has
its own light. Measured against a global constant, a genuine user in a dim room can
look as artificial as a generator in a bright one.

A profile fixes the reference point. It is built from a small set of genuine
captures taken on one device in one lighting condition, and it records:

  mean          the device's feature baseline
  noise_floor   the per-feature spread between genuine captures on that device,
                estimated robustly (1.4826 * MAD) so a few bad frames do not widen
                the floor
  scale         the divisor actually used: max(noise_floor, a floor), so a
                suspiciously tight baseline cannot make every later capture look
                like an attack
  d_ref         the reference distance and its spread, measured by leaving each
                calibration clip out and scoring it against the rest, which is an
                honest estimate of how far a genuine capture from this device
                normally sits from its own profile
  provenance    which clips, which command, which commit, when

Scoring is then a distance from that baseline in noise-floor units, turned into a
score by where it falls against the reference distance. Confidence is separate from
score and answers a different question: how much does this frame set support the
distance at all. Few frames, or frames that disagree with each other, mean the
measurement is weak, and the fusion is told to trust the artifact cue less rather
than act on it.
"""
from __future__ import annotations

import json
import math
from pathlib import Path

import cv2
import numpy as np

FEATURES = ["hf_ratio", "blockiness", "chroma_var", "noise_residual", "edge_density", "temporal_noise"]

# Smallest spread accepted for any feature, in the feature's own units. Without a
# floor, a device whose calibration clips happen to be very consistent would
# produce a scale near zero, and every later genuine capture would score as an
# attack.
SCALE_FLOORS = {
    "hf_ratio": 0.02,
    "blockiness": 0.05,
    "chroma_var": 0.02,
    "noise_residual": 0.002,
    "edge_density": 0.01,
    "temporal_noise": 0.001,
}


def load(path: str | None) -> dict | None:
    if not path:
        return None
    p = Path(path)
    if not p.exists():
        return None
    try:
        prof = json.loads(p.read_text())
    except json.JSONDecodeError:
        return None
    if prof.get("kind") != "device_profile" or "mean" not in prof or "scale" not in prof:
        return None
    return prof


# --------------------------------------------------------------------------- image

def normalise(img: np.ndarray, ref_luma: float | None = None) -> np.ndarray:
    """Remove the two things that move a feature without changing what it is.

    Grey-world white balance takes out a colour cast, CLAHE takes out the contrast
    collapse of a dim room, and a luma rescale puts the frame back on the profile's
    reference brightness. The attack signal this check looks for lives in the
    high-frequency and blocking structure, which survives all three.
    """
    out = img.astype(np.float32)
    means = out.reshape(-1, 3).mean(axis=0) + 1e-6
    out *= means.mean() / means
    out = np.clip(out, 0, 255).astype(np.uint8)

    lab = cv2.cvtColor(out, cv2.COLOR_BGR2LAB)
    l, a, b = cv2.split(lab)
    l = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8)).apply(l)
    if ref_luma is not None:
        cur = float(l.mean())
        if cur > 1e-3:
            gain = float(np.clip(ref_luma / cur, 0.5, 2.0))
            l = np.clip(l.astype(np.float32) * gain, 0, 255).astype(np.uint8)
    return cv2.cvtColor(cv2.merge([l, a, b]), cv2.COLOR_LAB2BGR)


# --------------------------------------------------------------------------- build

def _mad_sigma(values: np.ndarray) -> float:
    if values.size < 2:
        return 0.0
    med = float(np.median(values))
    return float(1.4826 * np.median(np.abs(values - med)))


def build(per_clip: list[dict], device: dict, lighting: dict, provenance: dict) -> dict:
    """per_clip: one feature dict per calibration capture (see artifact.video_features)."""
    if len(per_clip) < 3:
        raise ValueError("a profile needs at least three calibration captures")
    names = [n for n in FEATURES if all(n in row for row in per_clip)]
    if not names:
        raise ValueError("calibration captures carry no usable features")
    matrix = np.asarray([[float(row[n]) for n in names] for row in per_clip], dtype=float)
    mean = matrix.mean(axis=0)
    noise_floor = np.asarray([_mad_sigma(matrix[:, i]) for i in range(len(names))], dtype=float)
    floors = np.asarray([SCALE_FLOORS.get(n, 1e-3) for n in names], dtype=float)
    scale = np.maximum(noise_floor, floors)

    # Leave-one-out distance: how far a genuine capture from this device normally
    # sits from a profile built without it. That is the reference the score is read
    # against, so it is measured rather than assumed.
    loo = []
    for i in range(len(matrix)):
        rest = np.delete(matrix, i, axis=0)
        rest_mean = rest.mean(axis=0)
        rest_sigma = np.maximum(
            np.asarray([_mad_sigma(rest[:, j]) for j in range(len(names))], dtype=float), floors
        )
        z = (matrix[i] - rest_mean) / rest_sigma
        loo.append(float(np.sqrt(np.mean(z * z))))
    loo_arr = np.asarray(loo, dtype=float)
    d_ref = float(np.median(loo_arr))
    d_sigma = max(_mad_sigma(loo_arr), 0.25)

    return {
        "version": 1,
        "kind": "device_profile",
        "created_at": provenance.get("created_at", ""),
        "device": device,
        "lighting": lighting,
        "features": names,
        "mean": [round(float(v), 6) for v in mean],
        "noise_floor": [round(float(v), 6) for v in noise_floor],
        "scale": [round(float(v), 6) for v in scale],
        "ref_luma": round(float(provenance.get("ref_luma", 0.0)), 3),
        "d_ref": round(d_ref, 4),
        "d_sigma": round(float(d_sigma), 4),
        "samples": {
            "clips": len(per_clip),
            "frames": int(provenance.get("frames", 0)),
            "clip_sha256": provenance.get("clip_sha256", []),
        },
        "provenance": {k: v for k, v in provenance.items() if k not in ("clip_sha256", "ref_luma")},
    }


# --------------------------------------------------------------------------- score

def score(feats: dict, profile: dict, frame_distances: list[float] | None = None,
          frames_used: int = 0) -> dict:
    """Distance from the profile, as a score, plus how much to trust it."""
    names = profile["features"]
    mean = np.asarray(profile["mean"], dtype=float)
    scale = np.asarray(profile["scale"], dtype=float)
    x = np.asarray([float(feats.get(n, 0.0)) for n in names], dtype=float)
    z = (x - mean) / scale
    distance = float(np.sqrt(np.mean(z * z)))

    d_ref = float(profile.get("d_ref", 1.0))
    d_sigma = max(float(profile.get("d_sigma", 0.5)), 0.1)
    # Half-way point sits two reference spreads above the median genuine distance:
    # a genuine capture has to be well outside its own device's normal range before
    # the artifact cue starts calling it fake.
    midpoint = d_ref + 2.0 * d_sigma
    p_fake = 1.0 / (1.0 + math.exp(-(distance - midpoint) / d_sigma))

    # Confidence is about the measurement, not the class: enough frames, and frames
    # that agree with each other. Disagreement between frames in one recording is
    # what a change of lighting or a partly synthetic stream looks like.
    n = max(int(frames_used), len(frame_distances or []))
    coverage = min(1.0, n / 8.0) if n else 0.0
    if frame_distances and len(frame_distances) >= 3:
        spread = float(np.std(frame_distances))
        expected = max(d_sigma, 1e-6)
        agreement = float(1.0 / (1.0 + max(0.0, spread - expected) / expected))
    else:
        agreement = 0.5
    confidence = round(float(np.clip(coverage * (0.5 + 0.5 * agreement), 0.0, 1.0)), 4)

    return {
        "distance": round(distance, 4),
        "midpoint": round(midpoint, 4),
        "p_fake": round(float(p_fake), 4),
        "score": round(1.0 - float(p_fake), 4),
        "confidence": confidence,
        "frames": n,
        "profile_id": profile.get("provenance", {}).get("id", ""),
    }
