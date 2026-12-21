"""Offline benchmark for the audio-visual check on a corpus clip."""
import sys
import time
from pathlib import Path

sys.path.insert(0, "/workspace/uidai-session-capture/verifier")
sys.path.insert(0, "/workspace/uidai-session-capture")

from checks import av_agreement  # noqa: E402
from media import extract_audio, extract_frames  # noqa: E402

clip = Path(sys.argv[1] if len(sys.argv) > 1 else "media/real/real_3.mp4")
work = Path("/tmp/avbench")
t0 = time.perf_counter()
frames = extract_frames(clip, work / "frames", fps=25.0, size=(384, 384))
wav = extract_audio(clip, work / "a.wav")
t1 = time.perf_counter()
out = av_agreement.run(frames, wav, 25.0)
t2 = time.perf_counter()
print(f"frames={len(frames)} extract={t1-t0:.1f}s check={t2-t1:.1f}s")
print({k: v for k, v in out.items() if k != "boxes"})
