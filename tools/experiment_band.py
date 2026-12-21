"""Test a speech-band envelope (300-3000 Hz) against the full-band RMS envelope.

Corpus clips carry music and room noise. If the envelope is dominated by energy
outside the speech band, mouth motion cannot correlate with it and the check is
measuring the soundtrack rather than the speaker.
"""
import sys
import wave
from pathlib import Path

import numpy as np

sys.path.insert(0, "/workspace/uidai-session-capture/verifier")
sys.path.insert(0, "/workspace/uidai-session-capture")

from checks.av_agreement import _mouth_series, _zn  # noqa: E402
from media import extract_audio, extract_frames  # noqa: E402

FPS = 15.0


def envelope(wav_path, n, fps, band=None):
    with wave.open(str(wav_path), "rb") as wf:
        rate, raw = wf.getframerate(), wf.readframes(wf.getnframes())
    a = np.frombuffer(raw, dtype=np.int16).astype(np.float64) / 32768.0
    if band:
        spec = np.fft.rfft(a)
        freqs = np.fft.rfftfreq(a.size, 1 / rate)
        spec[(freqs < band[0]) | (freqs > band[1])] = 0
        a = np.fft.irfft(spec, n=a.size)
    hop = max(1, int(rate / fps))
    return np.asarray([float(np.sqrt(np.mean(a[i * hop:(i + 1) * hop] ** 2))) if a[i * hop:(i + 1) * hop].size else 0.0
                       for i in range(n)])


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
    frames = extract_frames(clip, Path("/tmp/avband") / clip.stem, fps=FPS, size=(256, 256))
    wav = extract_audio(clip, Path("/tmp/avband") / f"{clip.stem}.wav")
    motion, _, _ = _mouth_series(frames)
    out = []
    for band in (None, (300, 3000), (200, 1200)):
        env = envelope(wav, len(motion), FPS, band)
        n = min(len(motion), len(env))
        c, lag = corr(_zn(motion[:n]), _zn(env[:n]))
        out.append(f"{'full' if band is None else str(band)}: {c:.2f}@{lag}")
    return " | ".join(out)


if __name__ == "__main__":
    for p in sys.argv[1:]:
        print(f"{Path(p).name:46s} {run(Path(p))}", flush=True)
