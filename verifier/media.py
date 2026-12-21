"""Media plumbing: ffmpeg extraction and light probing.

Everything downstream works on extracted WAV and PNG frames so the checks are
deterministic and independent of which decoder produced the upload.
"""
from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

FFMPEG = shutil.which("ffmpeg") or "/opt/instinct/media/bin/ffmpeg"
FFPROBE = shutil.which("ffprobe") or "/opt/instinct/media/bin/ffprobe"


class MediaError(RuntimeError):
    pass


def probe(path: Path) -> dict:
    out = subprocess.run(
        [FFPROBE, "-v", "error", "-show_format", "-show_streams", "-of", "json", str(path)],
        capture_output=True,
        text=True,
    )
    if out.returncode != 0:
        raise MediaError(f"ffprobe failed: {out.stderr[:300]}")
    return json.loads(out.stdout)


def extract_audio(video: Path, out_wav: Path, sample_rate: int = 16000) -> Path:
    out_wav.parent.mkdir(parents=True, exist_ok=True)
    res = subprocess.run(
        [FFMPEG, "-y", "-v", "error", "-i", str(video), "-vn", "-ac", "1", "-ar", str(sample_rate),
         "-acodec", "pcm_s16le", str(out_wav)],
        capture_output=True, text=True,
    )
    if res.returncode != 0:
        raise MediaError(f"audio extraction failed: {res.stderr[:300]}")
    return out_wav


def extract_frames(video: Path, out_dir: Path, fps: float = 25.0, size: tuple[int, int] = (256, 256)) -> list[Path]:
    if out_dir.exists():
        shutil.rmtree(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    pattern = str(out_dir / "f%05d.png")
    res = subprocess.run(
        [FFMPEG, "-y", "-v", "error", "-i", str(video), "-vf",
         f"fps={fps},scale={size[0]}:{size[1]}", pattern],
        capture_output=True, text=True,
    )
    if res.returncode != 0:
        raise MediaError(f"frame extraction failed: {res.stderr[:300]}")
    frames = sorted(out_dir.glob("f*.png"))
    if not frames:
        raise MediaError("no frames extracted")
    return frames


def duration_seconds(probe_json: dict) -> float:
    try:
        return float(probe_json["format"]["duration"])
    except (KeyError, TypeError, ValueError):
        return 0.0
