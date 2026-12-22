"""Verification service.

One endpoint, /v1/verify. It takes the recording plus the client's metadata,
presents the challenge token to the challenge service (which enforces single
use), runs four independent checks, fuses them into a calibrated score with an
abstain band, and writes a decision audit record containing hashes and reason
codes only.
"""
from __future__ import annotations

import hashlib
import json
import shutil
import tempfile
import time
import uuid
from pathlib import Path

import httpx
from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware

from checks import (artifact, attestation, av_agreement, boundary, challenge_response,
                    compression, fusion, recapture)
from checks import profile as profile_mod
from config import CONFIG
from media import MediaError, duration_seconds, extract_audio, extract_frames, probe

_PROFILE_CACHE: dict[str, tuple[float, dict | None]] = {}


def _device_profile() -> dict | None:
    """The calibration profile for this deployment, re-read when the file changes.

    A missing profile is not an error: the artifact check falls back to the global
    model and says so in its result, which is the path every earlier result was
    measured on.
    """
    path = CONFIG.profile_path
    if not path:
        return None
    try:
        mtime = Path(path).stat().st_mtime
    except OSError:
        return None
    cached = _PROFILE_CACHE.get(path)
    if cached and cached[0] == mtime:
        return cached[1]
    prof = profile_mod.load(path)
    _PROFILE_CACHE[path] = (mtime, prof)
    return prof


def _native(obj):
    """Coerce numpy scalars to native Python types so the response serialises."""
    if isinstance(obj, dict):
        return {k: _native(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_native(v) for v in obj]
    if hasattr(obj, "item"):
        return obj.item()
    return obj


app = FastAPI(title="InjectGuard verifier", version="0.1.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=list(CONFIG.allowed_origins),
    allow_methods=["POST", "GET", "OPTIONS"],
    allow_headers=["*"],
)


def _present(metadata: dict) -> tuple[bool, dict]:
    payload = {
        "token": metadata.get("token", ""),
        "origin": metadata.get("origin", ""),
        "proof_signature": metadata.get("proof_signature", ""),
        "timestamps_ms": metadata.get("timing", {}).get("timestamps_ms", []),
    }
    try:
        res = httpx.post(
            f"{CONFIG.challenge_base}/v1/presentation",
            json=payload,
            headers={"X-Service-Token": CONFIG.verifier_token},
            timeout=10.0,
        )
    except httpx.HTTPError as exc:
        return False, {"ok": False, "reason": "challenge_service_unreachable", "detail": str(exc)}
    try:
        body = res.json()
    except json.JSONDecodeError:
        body = {"ok": False, "reason": "challenge_service_bad_response", "detail": res.text[:200]}
    return res.status_code == 200 and bool(body.get("ok")), body


def _audit(record: dict) -> None:
    try:
        httpx.post(
            f"{CONFIG.challenge_base}/v1/audit",
            json=record,
            headers={"X-Service-Token": CONFIG.verifier_token},
            timeout=5.0,
        )
    except httpx.HTTPError:
        # The decision stands even if the audit sink is briefly unavailable; the
        # response carries audit_written=false so the caller can see it.
        record["audit_written"] = False


@app.get("/v1/health")
def health() -> dict:
    return {"ok": True, "challenge_base": CONFIG.challenge_base}


@app.post("/v1/verify")
async def verify(metadata: str = Form(...), media: UploadFile = File(...)) -> dict:
    started = time.perf_counter()
    try:
        meta = json.loads(metadata)
    except json.JSONDecodeError as exc:
        raise HTTPException(status_code=400, detail=f"metadata is not JSON: {exc}") from exc

    work = Path(tempfile.mkdtemp(prefix="sbc-", dir=None))
    try:
        upload = work / f"capture-{uuid.uuid4().hex[:8]}.webm"
        with upload.open("wb") as fh:
            shutil.copyfileobj(media.file, fh)
        media_sha = hashlib.sha256(upload.read_bytes()).hexdigest()

        presentation_ok, presentation = _present(meta)

        checks: dict[str, dict] = {}
        media_error = ""
        if presentation_ok:
            try:
                info = probe(upload)
                wav = extract_audio(upload, work / "audio.wav")
                frames = extract_frames(upload, work / "frames", fps=CONFIG.frame_fps)
                checks["challenge_response"] = challenge_response.run(
                    wav, presentation.get("mode", "digits"), presentation.get("content", ""), CONFIG.vosk_model
                )
                checks["av_agreement"] = av_agreement.run(frames, wav, CONFIG.frame_fps)
                checks["artifact"] = artifact.run(frames, CONFIG.artifact_model, _device_profile())
                checks["recapture"] = recapture.run(frames, CONFIG.recapture_model)
                checks["boundary"] = boundary.run(frames, CONFIG.boundary_model)
                checks["compression"] = compression.run(frames, CONFIG.compression_model)
                # Computed and reported, but not scored in fusion: see
                # verifier/checks/fusion.py CHECK_ORDER.
                checks["compression"]["diagnostic"] = True
                checks["attestation"] = attestation.run(meta)
                checks["media"] = {
                    "duration_s": round(duration_seconds(info), 2),
                    "frames": len(frames),
                }
            except MediaError as exc:
                media_error = str(exc)

        if not presentation_ok:
            for name in fusion.CHECK_ORDER:
                checks[name] = {"name": name, "passed": False, "score": 0.0, "reason": "presentation_rejected"}
        elif media_error:
            for name in fusion.CHECK_ORDER:
                checks.setdefault(name, {"name": name, "passed": False, "score": 0.0, "reason": "media_error"})

        model = fusion.load_model(CONFIG.fusion_model)
        fused = fusion.fuse(checks, model)
        codes = fusion.reason_codes(checks, presentation_ok)
        if media_error:
            codes.append("media_decode_failed")

        latency_ms = int((time.perf_counter() - started) * 1000)
        result = {
            "decision": fused["decision"],
            "fused_score": fused["fused_score"],
            "t_accept": fused["t_accept"],
            "t_reject": fused["t_reject"],
            "fusion_trained": fused["fusion_trained"],
            "reason_codes": codes,
            "checks": {k: v for k, v in checks.items()},
            "presentation": {
                "ok": presentation_ok,
                "challenge_id": presentation.get("challenge_id", meta.get("challenge_id", "")),
                "session_id": presentation.get("session_id", meta.get("session_id", "")),
                "reason": presentation.get("reason", ""),
            },
            "latency_ms": latency_ms,
            "media_sha256": media_sha,
            "profile": {
                "id": (checks.get("artifact", {}).get("profile_id") or ""),
                "mode": checks.get("artifact", {}).get("mode", "none"),
            },
        }
        audit = {
            "challenge_id": result["presentation"]["challenge_id"],
            "session_id": result["presentation"]["session_id"],
            "decision": result["decision"],
            "reason_codes": codes,
            "fused_score": result["fused_score"],
            "checks": checks,
            "media_sha256": media_sha,
            "profile": {
                "id": (checks.get("artifact", {}).get("profile_id") or ""),
                "mode": checks.get("artifact", {}).get("mode", "none"),
            },
        }
        _audit(audit)
        return _native(result)
    finally:
        shutil.rmtree(work, ignore_errors=True)
