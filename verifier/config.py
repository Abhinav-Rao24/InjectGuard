"""Verifier configuration, all from the environment."""
from __future__ import annotations

import os
from dataclasses import dataclass, field


def _env(key: str, default: str) -> str:
    return os.environ.get(key, default)


@dataclass(frozen=True)
class Config:
    challenge_base: str = field(default_factory=lambda: _env("CHALLENGE_BASE", "http://127.0.0.1:8080"))
    verifier_token: str = field(default_factory=lambda: _env("VERIFIER_TOKEN", "dev-verifier-token"))
    allowed_origins: tuple[str, ...] = field(
        default_factory=lambda: tuple(
            o.strip()
            for o in _env("ALLOWED_ORIGINS", "http://localhost:8090,http://127.0.0.1:8090").split(",")
            if o.strip()
        )
    )
    vosk_model: str = field(default_factory=lambda: _env("VOSK_MODEL_PATH", "vendor/vosk-model-small-en-us-0.15"))
    artifact_model: str = field(default_factory=lambda: _env("ARTIFACT_MODEL", "verifier/models/artifact_lr.json"))
    fusion_model: str = field(default_factory=lambda: _env("FUSION_MODEL", "verifier/models/fusion.json"))
    recapture_model: str = field(default_factory=lambda: _env("RECAPTURE_MODEL", "verifier/models/recapture_lr.json"))
    boundary_model: str = field(default_factory=lambda: _env("BOUNDARY_MODEL", "verifier/models/boundary_lr.json"))
    compression_model: str = field(default_factory=lambda: _env("COMPRESSION_MODEL", "verifier/models/compression_lr.json"))
    # Per-device calibration profile. Empty means the artifact check falls back to
    # the global model, which is the path the earlier results were measured on.
    profile_path: str = field(default_factory=lambda: _env("DEVICE_PROFILE", ""))
    work_dir: str = field(default_factory=lambda: _env("VERIFIER_WORK_DIR", "/tmp/sbc-verify"))
    frame_fps: float = field(default_factory=lambda: float(_env("FRAME_FPS", "12")))
    # Fixed decision thresholds used when no calibration file exists. They are
    # deliberately conservative: an unclear presentation is a retry, not an accept.
    default_t_accept: float = 0.80
    default_t_reject: float = 0.35


CONFIG = Config()
