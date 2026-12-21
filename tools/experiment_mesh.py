"""Landmark-based mouth opening with the MediaPipe face-landmarker task API.

Lip separation (landmarks 13 and 14) normalised by inter-ocular distance is the
signal; it is correlated against the speech envelope over the utterance.
"""
import sys
import time
import wave
from pathlib import Path

import cv2
import numpy as np

sys.path.insert(0, "/workspace/uidai-session-capture")
sys.path.insert(0, "/workspace/uidai-session-capture/verifier")

from media import extract_audio, extract_frames  # noqa: E402

FPS = 25.0
UPPER_LIP, LOWER_LIP = 13, 14
LEFT_EYE, RIGHT_EYE = 33, 263
MODEL = "/workspace/uidai-session-capture/vendor/mediapipe/face_landmarker.task"


def envelope(wav_path, n, fps):
    with wave.open(str(wav_path), "rb") as wf:
        rate, raw = wf.getframerate(), wf.readframes(wf.getnframes())
    a = np.frombuffer(raw, dtype=np.int16).astype(np.float64) / 32768.0
    hop = max(1, int(rate / fps))
    return np.asarray([float(np.sqrt(np.mean(a[i * hop:(i + 1) * hop] ** 2))) if a[i * hop:(i + 1) * hop].size else 0.0
                       for i in range(n)])


def zn(x):
    s = x.std()
    return (x - x.mean()) / s if s > 1e-9 else np.zeros_like(x)


def corr(a, b, max_lag=3):
    best, lag = -1, 0
    for L in range(-max_lag, max_lag + 1):
        x, y = (a[-L:], b[:L]) if L < 0 else ((a[:-L], b[L:]) if L > 0 else (a, b))
        if len(x) < 10:
            continue
        c = float(np.corrcoef(x, y)[0, 1])
        if np.isfinite(c) and c > best:
            best, lag = c, L
    return best, lag


def make_landmarker():
    from mediapipe.tasks.python import BaseOptions, vision

    return vision.FaceLandmarker.create_from_options(
        vision.FaceLandmarkerOptions(
            base_options=BaseOptions(model_asset_path=MODEL),
            running_mode=vision.RunningMode.IMAGE,
            num_faces=1,
            min_face_detection_confidence=0.3,
            min_face_presence_confidence=0.3,
        )
    )


def run(clip, landmarker):
    import mediapipe as mp

    t0 = time.perf_counter()
    frames = extract_frames(clip, Path("/tmp/avmesh") / clip.stem, fps=FPS, size=(256, 256))
    wav = extract_audio(clip, Path("/tmp/avmesh") / f"{clip.stem}.wav")
    opening, hits = [], 0
    for p in frames:
        img = cv2.imread(str(p))
        if img is None:
            opening.append(np.nan)
            continue
        rgb = cv2.cvtColor(img, cv2.COLOR_BGR2RGB)
        res = landmarker.detect(mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb))
        if not res.face_landmarks:
            opening.append(np.nan)
            continue
        lm = res.face_landmarks[0]
        h, w = img.shape[:2]
        up = np.array([lm[UPPER_LIP].x * w, lm[UPPER_LIP].y * h])
        low = np.array([lm[LOWER_LIP].x * w, lm[LOWER_LIP].y * h])
        le = np.array([lm[LEFT_EYE].x * w, lm[LEFT_EYE].y * h])
        re = np.array([lm[RIGHT_EYE].x * w, lm[RIGHT_EYE].y * h])
        iod = float(np.linalg.norm(le - re)) + 1e-6
        opening.append(float(np.linalg.norm(up - low)) / iod)
        hits += 1
    arr = np.asarray(opening, dtype=float)
    if hits < 10:
        return f"landmarks {hits}/{len(frames)} too few"
    valid = ~np.isnan(arr)
    arr = np.interp(np.arange(len(arr)), np.where(valid)[0], arr[valid])
    env = envelope(wav, len(arr), FPS)
    n = min(len(arr), len(env))
    c, lag = corr(zn(arr[:n]), zn(env[:n]))
    dt = time.perf_counter() - t0
    return f"landmarks {hits}/{len(frames)} corr {c:.3f}@{lag} ({dt:.1f}s/{len(frames)}f)"


if __name__ == "__main__":
    lm = make_landmarker()
    for p in sys.argv[1:]:
        print(f"{Path(p).name:46s} {run(Path(p), lm)}", flush=True)
