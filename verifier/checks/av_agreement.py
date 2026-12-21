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

_CASCADES = None


def _cascades():
    """Frontal, alt and profile cascades together. A single frontal cascade
    misses a third of the corpus clips; the union finds a face in almost every
    frame, and a last-known-box fallback covers the gaps."""
    global _CASCADES
    if _CASCADES is None:
        base = cv2.data.haarcascades
        _CASCADES = [
            cv2.CascadeClassifier(base + "haarcascade_frontalface_default.xml"),
            cv2.CascadeClassifier(base + "haarcascade_frontalface_alt2.xml"),
            cv2.CascadeClassifier(base + "haarcascade_profileface.xml"),
        ]
    return _CASCADES


def detect_face(grey, min_size: int = 40):
    best = None
    for casc in _cascades():
        faces = casc.detectMultiScale(grey, scaleFactor=1.05, minNeighbors=4, minSize=(min_size, min_size))
        for (x, y, w, h) in faces:
            if best is None or w * h > best[2] * best[3]:
                best = (int(x), int(y), int(w), int(h))
    return best


def _mouth_series(frames: list[Path], detect_every: int = 30) -> tuple[np.ndarray, int, list[dict]]:
    prev = None
    energy: list[float] = []
    boxes: list[dict] = []
    found = 0
    last_box = None
    for idx, path in enumerate(frames):
        img = cv2.imread(str(path), cv2.IMREAD_GRAYSCALE)
        if img is None:
            continue
        box = None
        if idx % detect_every == 0 or last_box is None:
            box = detect_face(img, min_size=max(32, img.shape[0] // 10))
        if box is not None:
            last_box = box
        box = box or last_box
        if box is not None:
            found += 1
        if box is None:
            energy.append(0.0)
            boxes.append({})
            prev = None
            continue
        x, y, w, h = box
        boxes.append({"x": int(x), "y": int(y), "w": int(w), "h": int(h)})
        roi = img[int(y + 0.60 * h): int(y + h), int(x + 0.20 * w): int(x + 0.80 * w)]
        if prev is not None and prev.shape == roi.shape and roi.size:
            # Dense optical flow rather than a raw frame difference: it measures
            # how the mouth surface moves, not how the exposure drifts.
            flow = cv2.calcOpticalFlowFarneback(prev, roi, None, 0.5, 3, 15, 3, 5, 1.2, 0)
            mag = np.sqrt(flow[..., 0] ** 2 + flow[..., 1] ** 2)
            energy.append(float(mag.mean()) / (float(roi.mean()) + 1e-6))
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


def _bandpass(x: np.ndarray, window: int = 7) -> np.ndarray:
    """Remove the slow component so the correlation is about syllable-rate motion
    rather than a slow drift of the head or of the light."""
    if x.size < window:
        return x
    kernel = np.ones(window) / window
    smooth = np.convolve(x, kernel, mode="same")
    return x - smooth


def _zn(x: np.ndarray) -> np.ndarray:
    if x.size == 0:
        return x
    s = x.std()
    return (x - x.mean()) / s if s > 1e-9 else np.zeros_like(x)


def run(frames: list[Path], wav_path: Path, fps: float, max_lag_frames: int | None = None) -> dict:
    if max_lag_frames is None:
        # +-200 ms, expressed in frames of whatever rate the analysis runs at.
        max_lag_frames = max(2, round(0.2 * fps))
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
    m, e = _zn(_bandpass(motion)), _zn(_bandpass(env))
    # Two alignment estimates: the raw signals, and the same signals with the
    # slow component removed. Lip motion tracks syllables at 2-8 Hz, so the
    # band-passed estimate is usually the better one; the raw estimate survives
    # clips whose envelope is dominated by loudness changes. We keep the
    # stronger estimate and say so.
    best_corr, best_lag = -1.0, 0
    for m_sig, e_sig in ((_zn(motion), _zn(env)), (_zn(_bandpass(motion)), _zn(_bandpass(env)))):
        for lag in range(-max_lag_frames, max_lag_frames + 1):
            if lag < 0:
                a, b = m_sig[-lag:], e_sig[:lag]
            elif lag > 0:
                a, b = m_sig[:-lag], e_sig[lag:]
            else:
                a, b = m_sig, e_sig
            if len(a) < 10:
                continue
            c = float(np.corrcoef(a, b)[0, 1])
            if np.isfinite(c) and c > best_corr:
                best_corr, best_lag = c, lag
    motion_mean = float(motion.mean())
    passed = best_corr >= 0.18 and abs(best_lag) <= max_lag_frames and motion_mean >= 0.005
    reason = ""
    if motion_mean < 0.005:
        reason = "no_mouth_motion"
    elif best_corr < 0.18:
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
