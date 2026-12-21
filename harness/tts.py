"""Text to speech for the injection attacks (Piper, CPU, offline)."""
from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

PIPER = shutil.which("piper")


def synthesize(text: str, model: Path, out_wav: Path, piper_bin: str | None = None) -> Path:
    binary = piper_bin or PIPER
    if not binary:
        raise RuntimeError("piper not on PATH")
    out_wav.parent.mkdir(parents=True, exist_ok=True)
    res = subprocess.run(
        [binary, "--model", str(model), "--output_file", str(out_wav)],
        input=text, text=True, capture_output=True,
    )
    if res.returncode != 0 or not out_wav.exists():
        raise RuntimeError(f"piper failed: {res.stderr[:300]}")
    return out_wav
