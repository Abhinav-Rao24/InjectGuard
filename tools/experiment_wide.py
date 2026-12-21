"""Search a wider lag range on landmark lip-opening vs envelope, to separate a real
absence of synchrony from a constant audio/video offset."""
import sys
from pathlib import Path

import cv2
import numpy as np

sys.path.insert(0, "/workspace/uidai-session-capture")
sys.path.insert(0, "/workspace/uidai-session-capture/verifier")

from experiment_mesh import (  # noqa: E402
    FPS, LEFT_EYE, LOWER_LIP, RIGHT_EYE, UPPER_LIP, envelope, make_landmarker, zn,
)
from media import extract_audio, extract_frames  # noqa: E402


def curve(clip, landmarker, max_lag=15):
    import mediapipe as mp

    frames = extract_frames(clip, Path("/tmp/avwide") / clip.stem, fps=FPS, size=(256, 256))
    wav = extract_audio(clip, Path("/tmp/avwide") / f"{clip.stem}.wav")
    opening = []
    for p in frames:
        img = cv2.imread(str(p))
        if img is None:
            opening.append(np.nan)
            continue
        res = landmarker.detect(mp.Image(image_format=mp.ImageFormat.SRGB, data=cv2.cvtColor(img, cv2.COLOR_BGR2RGB)))
        if not res.face_landmarks:
            opening.append(np.nan)
            continue
        lm = res.face_landmarks[0]
        h, w = img.shape[:2]
        up = np.array([lm[UPPER_LIP].x * w, lm[UPPER_LIP].y * h])
        low = np.array([lm[LOWER_LIP].x * w, lm[LOWER_LIP].y * h])
        iod = float(np.linalg.norm(np.array([lm[LEFT_EYE].x * w, lm[LEFT_EYE].y * h])
                                   - np.array([lm[RIGHT_EYE].x * w, lm[RIGHT_EYE].y * h]))) + 1e-6
        opening.append(float(np.linalg.norm(up - low)) / iod)
    arr = np.asarray(opening, dtype=float)
    valid = ~np.isnan(arr)
    if valid.sum() < 10:
        return None
    arr = np.interp(np.arange(len(arr)), np.where(valid)[0], arr[valid])
    env = envelope(wav, len(arr), FPS)
    n = min(len(arr), len(env))
    a, b = zn(arr[:n]), zn(env[:n])
    best = (-1, 0)
    for L in range(-max_lag, max_lag + 1):
        x, y = (a[-L:], b[:L]) if L < 0 else ((a[:-L], b[L:]) if L > 0 else (a, b))
        if len(x) < 10:
            continue
        c = float(np.corrcoef(x, y)[0, 1])
        if np.isfinite(c) and c > best[0]:
            best = (c, L)
    return best


if __name__ == "__main__":
    lm = make_landmarker()
    for p in sys.argv[1:]:
        out = curve(Path(p), lm)
        print(f"{Path(p).name:44s} best corr {out[0]:.3f} at lag {out[1]} frames ({out[1]*1000/FPS:.0f} ms)", flush=True)
