"""Compare mouth-motion estimators against the speech envelope on real and generated clips."""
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


def envelope(wav_path: Path, n: int, fps: float) -> np.ndarray:
    with wave.open(str(wav_path), "rb") as wf:
        rate = wf.getframerate()
        raw = wf.readframes(wf.getnframes())
    audio = np.frombuffer(raw, dtype=np.int16).astype(np.float64) / 32768.0
    hop = max(1, int(rate / fps))
    return np.asarray([float(np.sqrt(np.mean(audio[i * hop:(i + 1) * hop] ** 2))) if audio[i * hop:(i + 1) * hop].size else 0.0
                       for i in range(n)])


def zn(x):
    s = x.std()
    return (x - x.mean()) / s if s > 1e-9 else np.zeros_like(x)


def bandpass(x, w=7):
    if x.size < w:
        return x
    return x - np.convolve(x, np.ones(w) / w, mode="same")


def corr(a, b, max_lag=5):
    best, lag = -1, 0
    for L in range(-max_lag, max_lag + 1):
        if L < 0:
            x, y = a[-L:], b[:L]
        elif L > 0:
            x, y = a[:-L], b[L:]
        else:
            x, y = a, b
        if len(x) < 10:
            continue
        c = float(np.corrcoef(x, y)[0, 1])
        if np.isfinite(c) and c > best:
            best, lag = c, L
    return best, lag


def series(clip: Path, mode: str, roi: str = "mouth"):
    frames = extract_frames(clip, Path("/tmp/avexp") / clip.stem, fps=FPS, size=(256, 256))
    wav = extract_audio(clip, Path("/tmp/avexp") / f"{clip.stem}.wav")
    env = envelope(wav, len(frames), FPS)
    grey = [cv2.imread(str(p), cv2.IMREAD_GRAYSCALE) for p in frames]
    box = None
    motion = []
    prev = None
    for i, g in enumerate(grey):
        if g is None:
            motion.append(0.0)
            continue
        if box is None or i % 25 == 0:
            b = detect_face(g, min_size=32)
            if b:
                box = b
        if box is None:
            motion.append(0.0)
            continue
        x, y, w, h = box
        if roi == "mouth":
            r = g[int(y + 0.60 * h):int(y + h), int(x + 0.20 * w):int(x + 0.80 * w)]
        else:
            r = g[int(y + 0.15 * h):int(y + h), int(x + 0.10 * w):int(x + 0.90 * w)]
        if prev is not None and prev.shape == r.shape and r.size:
            if mode == "diff":
                motion.append(float(np.abs(r.astype(np.float32) - prev.astype(np.float32)).mean()) / (float(r.mean()) + 1e-6))
            elif mode == "flow":
                flow = cv2.calcOpticalFlowFarneback(prev, r, None, 0.5, 3, 15, 3, 5, 1.2, 0)
                mag = np.sqrt(flow[..., 0] ** 2 + flow[..., 1] ** 2)
                motion.append(float(mag.mean()) / (float(r.mean()) + 1e-6))
            else:  # vertical gradient energy: mouth opening changes the dark/light pattern
                gy = cv2.Sobel(r, cv2.CV_32F, 0, 1, ksize=3)
                motion.append(float(np.abs(gy).mean()) / (float(r.mean()) + 1e-6))
        else:
            motion.append(0.0)
        prev = r
    m = np.asarray(motion)
    n = min(len(m), len(env))
    return corr(zn(m[:n]), zn(env[:n])), corr(zn(bandpass(m[:n])), zn(bandpass(env[:n])))


if __name__ == "__main__":
    clips = [Path(p) for p in sys.argv[1:]]
    for clip in clips:
        out = []
        for mode in ("diff", "flow", "grad"):
            raw, bp = series(clip, mode)
            out.append(f"{mode}: raw {raw[0]:.2f}@{raw[1]} bp {bp[0]:.2f}@{bp[1]}")
        print(f"{clip.name:44s} " + " | ".join(out), flush=True)
