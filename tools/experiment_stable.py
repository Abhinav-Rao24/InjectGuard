"""Test a stabilised ROI: take the median face box across the clip and use it for
every frame, so box jitter does not masquerade as mouth motion."""
import sys
from pathlib import Path

import cv2
import numpy as np

sys.path.insert(0, "/workspace/uidai-session-capture/verifier")
sys.path.insert(0, "/workspace/uidai-session-capture")

from checks.av_agreement import _envelope, _zn, detect_face  # noqa: E402
from media import extract_audio, extract_frames  # noqa: E402

FPS = 15.0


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


def run(clip):
    frames = extract_frames(clip, Path("/tmp/avstable") / clip.stem, fps=FPS, size=(256, 256))
    wav = extract_audio(clip, Path("/tmp/avstable") / f"{clip.stem}.wav")
    imgs = [cv2.imread(str(p), cv2.IMREAD_GRAYSCALE) for p in frames]
    boxes = []
    for i, g in enumerate(imgs):
        if g is None or i % 10:
            continue
        b = detect_face(g, min_size=32)
        if b:
            boxes.append(b)
    if not boxes:
        return "no face"
    x = int(np.median([b[0] for b in boxes]))
    y = int(np.median([b[1] for b in boxes]))
    w = int(np.median([b[2] for b in boxes]))
    h = int(np.median([b[3] for b in boxes]))
    motion, prev = [], None
    for g in imgs:
        if g is None:
            motion.append(0.0)
            continue
        roi = g[int(y + 0.60 * h):int(y + h), int(x + 0.20 * w):int(x + 0.80 * w)]
        if prev is not None and prev.shape == roi.shape and roi.size:
            flow = cv2.calcOpticalFlowFarneback(prev, roi, None, 0.5, 3, 15, 3, 5, 1.2, 0)
            motion.append(float(np.sqrt(flow[..., 0] ** 2 + flow[..., 1] ** 2).mean()) / (float(roi.mean()) + 1e-6))
        else:
            motion.append(0.0)
        prev = roi
    m = np.asarray(motion)
    env = _envelope(wav, len(m), FPS)
    n = min(len(m), len(env))
    c, lag = corr(_zn(m[:n]), _zn(env[:n]))
    return f"stabilised {c:.2f}@{lag} motion {m.mean():.3f}"


if __name__ == "__main__":
    for p in sys.argv[1:]:
        print(f"{Path(p).name:46s} {run(Path(p))}", flush=True)
