"""Unit tests for the checks that decide accept, retry and reject."""
from __future__ import annotations

import math

import numpy as np

from checks import fusion
from checks.av_agreement import _envelope, _zn
from checks.challenge_response import digits_from_text, lcs_ratio


def _check(name: str, score: float, passed: bool) -> dict:
    return {"name": name, "passed": passed, "score": score}


def test_digits_extraction_handles_number_words_and_digits():
    assert digits_from_text("four eight three nine two zero") == "483920"
    assert digits_from_text("it is 4 8 3 9 2 0") == "483920"
    assert digits_from_text("for eight, too") == "482"


def test_lcs_ratio_is_one_for_identical_and_zero_for_disjoint():
    assert lcs_ratio(["a", "b", "c"], ["a", "b", "c"]) == 1.0
    assert lcs_ratio(["a", "b", "c"], ["x", "y"]) == 0.0
    assert abs(lcs_ratio(["a", "b", "c", "d"], ["a", "c", "d"]) - 0.75) < 1e-9


def test_abstain_band_is_reachable_and_ordered():
    checks = {
        "challenge_response": _check("challenge_response", 0.75, True),
        "av_agreement": _check("av_agreement", 0.55, True),
        "attestation": _check("attestation", 0.6, False),
        "artifact": _check("artifact", 0.45, False),
        "recapture": _check("recapture", 0.55, False),
    }
    out = fusion.fuse(checks, None)
    assert out["t_reject"] < out["t_accept"]
    assert out["decision"] in {"accept", "retry", "reject"}
    assert 0.0 <= out["fused_score"] <= 1.0


def test_weak_evidence_abstains_instead_of_accepting():
    checks = {
        "challenge_response": _check("challenge_response", 0.6, True),
        "av_agreement": _check("av_agreement", 0.45, True),
        "attestation": _check("attestation", 0.5, False),
        "artifact": _check("artifact", 0.5, True),
        "recapture": _check("recapture", 0.5, True),
    }
    out = fusion.fuse(checks, None)
    assert out["decision"] != "accept", out


def test_all_checks_strong_accepts():
    checks = {
        "challenge_response": _check("challenge_response", 0.99, True),
        "av_agreement": _check("av_agreement", 0.9, True),
        "attestation": _check("attestation", 0.95, True),
        "artifact": _check("artifact", 0.9, True),
        "recapture": _check("recapture", 0.9, True),
    }
    out = fusion.fuse(checks, None)
    assert out["decision"] == "accept", out


def test_untrained_fusion_is_flagged():
    checks = {name: _check(name, 0.8, True) for name in fusion.CHECK_ORDER}
    assert fusion.fuse(checks, None)["fusion_trained"] is False


def test_reason_codes_surface_each_failure():
    checks = {
        "challenge_response": _check("challenge_response", 0.1, False),
        "av_agreement": {"name": "av_agreement", "passed": False, "score": 0.0, "reason": "no_mouth_motion"},
        "attestation": {"name": "attestation", "passed": False, "score": 0.5, "flags": ["virtual_video_device"]},
        "artifact": {"name": "artifact", "passed": False, "score": 0.2, "trained": True},
        "recapture": {"name": "recapture", "passed": False, "score": 0.1, "trained": True},
    }
    codes = fusion.reason_codes(checks, presentation_ok=True)
    assert "challenge_response_failed" in codes
    assert "av_no_mouth_motion" in codes
    assert "att_virtual_video_device" in codes
    assert "artifact_high" in codes
    assert "recapture_suspected" in codes


def test_presentation_rejection_is_its_own_reason():
    checks = {name: _check(name, 0.0, False) for name in fusion.CHECK_ORDER}
    assert "presentation_rejected" in fusion.reason_codes(checks, presentation_ok=False)


def test_envelope_follows_audio_energy():
    import wave
    from pathlib import Path
    import tempfile

    rate = 16000
    t = np.arange(rate * 2) / rate
    tone = 0.5 * np.sin(2 * math.pi * 220 * t)
    tone[rate:] *= 0.05  # second half much quieter
    with tempfile.TemporaryDirectory() as td:
        p = Path(td) / "a.wav"
        with wave.open(str(p), "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(rate)
            wf.writeframes((tone * 32767).astype(np.int16).tobytes())
        env = _envelope(p, 50, 25.0)
    assert env[:25].mean() > env[25:].mean() * 2


def test_zn_is_safe_for_constant_signal():
    out = _zn(np.ones(10))
    assert np.allclose(out, 0.0)
