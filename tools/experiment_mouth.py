"""Test mouth-darkness as the AV synchrony cue: opening the mouth lowers the mean
intensity of the mouth region, which should track the speech envelope directly."""
import sys
import wave
from pathlib import Path

import cv2
import numpy as np

sys.path.insert(0, "/workspace/uidai-session-capture/verifier")
sys.path.insert(0, "/workspace/uidai-session-capture")

from checks.av_agreement import detect_face  # noqa: E402
from media import extract_audio, extract_frames  # noqa: E402

FPS = 25.0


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


def corr(a, b, max_lag=5):
    best, lag = -1, 0
    for L in range(-max_lag, max_lag + 1):
        x, y = (a[-L:], b[:L]) if L < 0 else ((a[:-L], b[L:]) if L > 0 else (a, b))
        if len(x) < 10:
            continue
        c = float(np.corrcoef(x, y)[0, 1])
        if np.isfinite(c) and c > best:
            best, lag = c, L
    return best, lag


def run(clip):
    frames = extract_frames(clip, Path("/tmp/avdark") / clip.stem, fps=FPS, size=(256, 256))
    wav = extract_audio(clip, Path("/tmp/avdark") / f"{clip.stem}.wav")
    env = envelope(wav, len(frames), FPS)
    box = None
    dark = []
    for i, p in enumerate(frames):
        g = cv2.imread(str(p), cv2.IMREAD_GRAYSCALE)
        if g is None:
            dark.append(0.0)
            continue
        if box is None or i % 25 == 0:
            b = detect_face(g, min_size=32)
            if b:
                box = b
        if box is None:
            dark.append(0.0)
            continue
        x, y, w, h = box
        roi = g[int(y + 0.60 * h):int(y + h), int(x + 0.20 * w):int(x + 0.80 * w)]
        dark.append(-float(roi.mean()))
    d = np.asarray(dark)
    n = min(len(d), len(env))
    return corr(zn(d[:n]), zn(env[:n]))


if __name__ == "__main__":
    for p in sys.argv[1:]:
        c, lag = run(Path(p))
        print(f"{Path(p).name:46s} corr {c:.3f} lag {lag}", flush=True)
