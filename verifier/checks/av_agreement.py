"""Audio-visual agreement: does the mouth move when the voice does?

Mouth-region motion energy is correlated against the speech envelope over the
utterance. A real recording of a person speaking the phrase produces a positive
correlation near zero lag. A still image with an audio track produces no mouth
motion at all; audio substituted onto a video produces a correlation peak at a
large lag or none at all.

This check is deliberately classical: Haar face detection, a fixed mouth region
and frame differencing. It is cheap, explainable, and it is the check that a
reviewer can re-derive by hand.
"""
from __future__ import annotations

import wave
from pathlib import Path

import cv2
import numpy as np

_CASCADE = None


def _cascade():
    global _CASCADE
    if _CASCADE is None:
        path = cv2.data.haarcascades + "haarcascade_frontalface_default.xml"
        _CASCADE = cv2.CascadeClassifier(path)
    return _CASCADE


def _mouth_series(frames: list[Path]) -> tuple[np.ndarray, int, list[dict]]:
    cascade = _cascade()
    prev = None
    energy: list[float] = []
    boxes: list[dict] = []
    found = 0
    for path in frames:
        img = cv2.imread(str(path), cv2.IMREAD_GRAYSCALE)
        if img is None:
            continue
        faces = cascade.detectMultiScale(img, scaleFactor=1.1, minNeighbors=5, minSize=(60, 60))
        if len(faces) == 0:
            energy.append(0.0)
            boxes.append({})
            prev = None
            continue
        x, y, w, h = max(faces, key=lambda b: int(b[2]) * int(b[3]))
        found += 1
        boxes.append({"x": int(x), "y": int(y), "w": int(w), "h": int(h)})
        roi = img[int(y + 0.62 * h): int(y + h), int(x + 0.18 * w): int(x + 0.82 * w)]
        roi = roi.astype(np.float32)
        if prev is not None and prev.shape == roi.shape and roi.size:
            diff = np.abs(roi - prev)
            energy.append(float(diff.mean()) / (float(roi.mean()) + 1e-6))
        else:
            energy.append(0.0)
        prev = roi
    return np.asarray(energy, dtype=np.float64), found, boxes


def _envelope(wav_path: Path, n_frames: int, fps: float) -> np.ndarray:
    with wave.open(str(wav_path), "rb") as wf:
        rate = wf.getframerate()
        raw = wf.readframes(wf.getnframes())
    audio = np.frombuffer(raw, dtype=np.int16).astype(np.float64) / 32768.0
    if audio.size == 0:
        return np.zeros(n_frames)
    hop = max(1, int(rate / fps))
    env = []
    for i in range(n_frames):
        seg = audio[i * hop: (i + 1) * hop]
        env.append(float(np.sqrt(np.mean(seg**2))) if seg.size else 0.0)
    return np.asarray(env, dtype=np.float64)


def _zn(x: np.ndarray) -> np.ndarray:
    if x.size == 0:
        return x
    s = x.std()
    return (x - x.mean()) / s if s > 1e-9 else np.zeros_like(x)


def run(frames: list[Path], wav_path: Path, fps: float, max_lag_frames: int = 3) -> dict:
    motion, faces_found, boxes = _mouth_series(frames)
    env = _envelope(wav_path, len(motion), fps)
    n = min(len(motion), len(env))
    motion, env = motion[:n], env[:n]
    if n < 10 or faces_found < 5:
        return {
            "name": "av_agreement", "passed": False, "score": 0.0,
            "correlation": 0.0, "lag_frames": 0, "motion_energy": round(float(motion.mean()), 5) if n else 0.0,
            "faces_found": faces_found, "reason": "no_face_or_too_short",
        }
    m, e = _zn(motion), _zn(env)
    best_corr, best_lag = -1.0, 0
    for lag in range(-max_lag_frames, max_lag_frames + 1):
        if lag < 0:
            a, b = m[-lag:], e[:lag]
        elif lag > 0:
            a, b = m[:-lag], e[lag:]
        else:
            a, b = m, e
        if len(a) < 10:
            continue
        c = float(np.corrcoef(a, b)[0, 1])
        if np.isfinite(c) and c > best_corr:
            best_corr, best_lag = c, lag
    motion_mean = float(motion.mean())
    passed = best_corr >= 0.30 and abs(best_lag) <= max_lag_frames and motion_mean >= 0.005
    reason = ""
    if motion_mean < 0.005:
        reason = "no_mouth_motion"
    elif best_corr < 0.30:
        reason = "envelope_mismatch"
    elif abs(best_lag) > max_lag_frames:
        reason = "alignment_out_of_window"
    return {
        "name": "av_agreement",
        "passed": bool(passed),
        "score": round(max(0.0, best_corr), 4),
        "correlation": round(best_corr, 4),
        "lag_frames": int(best_lag),
        "lag_ms": int(best_lag * 1000 / fps),
        "motion_energy": round(motion_mean, 5),
        "faces_found": faces_found,
        "reason": reason,
    }
