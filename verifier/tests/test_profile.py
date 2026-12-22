"""Tests for the calibration profile, illumination normalisation and confidence fusion.

These cover the three things the profile path claims to do: measure a device's own
baseline, normalise away the light, and stop a low-confidence artifact score from
carrying a rejection on its own.
"""
from __future__ import annotations

import math

import cv2
import numpy as np

from checks import artifact, fusion, profile as profile_mod


def _feats(**over):
    base = {
        "hf_ratio": 0.30, "blockiness": 1.05, "chroma_var": 0.12,
        "noise_residual": 0.020, "edge_density": 0.08, "temporal_noise": 0.010,
    }
    base.update(over)
    return base


def _profile(n: int = 8, seed: int = 0) -> dict:
    rng = np.random.default_rng(seed)
    clips = []
    for _ in range(n):
        clips.append({
            "hf_ratio": 0.30 + rng.normal(0, 0.01),
            "blockiness": 1.05 + rng.normal(0, 0.03),
            "chroma_var": 0.12 + rng.normal(0, 0.01),
            "noise_residual": 0.020 + rng.normal(0, 0.001),
            "edge_density": 0.08 + rng.normal(0, 0.004),
            "temporal_noise": 0.010 + rng.normal(0, 0.001),
        })
    return profile_mod.build(
        clips,
        device={"label": "test-device"},
        lighting={"label": "test-room"},
        provenance={"created_at": "2026-01-01T00:00:00Z", "id": "test", "command": "pytest",
                    "commit": "test", "ref_luma": 120.0},
    )


def test_profile_records_baseline_noise_floor_and_reference_distance():
    prof = _profile()
    assert prof["kind"] == "device_profile"
    assert prof["samples"]["clips"] == 8
    assert len(prof["mean"]) == len(prof["features"])
    assert all(s > 0 for s in prof["scale"])
    # The reference distance is measured by leaving each clip out, so it is a
    # positive number rather than an assumption.
    assert prof["d_ref"] > 0
    assert prof["provenance"]["command"] == "pytest"


def test_scale_never_collapses_to_zero_on_identical_clips():
    identical = [_feats() for _ in range(6)]
    prof = profile_mod.build(identical, device={"label": "d"}, lighting={"label": "l"},
                             provenance={"created_at": "", "id": "t"})
    assert all(s >= 1e-3 for s in prof["scale"]), prof["scale"]


def test_score_grows_with_distance_from_the_profile():
    prof = _profile()
    near = profile_mod.score(_feats(), prof, [0.5, 0.6, 0.55], 30)
    far = profile_mod.score(_feats(hf_ratio=0.9, blockiness=2.4, noise_residual=0.05), prof,
                            [6.0, 6.4, 6.1], 30)
    assert far["distance"] > near["distance"]
    assert far["score"] < near["score"]
    assert far["p_fake"] > near["p_fake"]


def test_confidence_falls_with_few_frames_and_with_disagreeing_frames():
    prof = _profile()
    many = profile_mod.score(_feats(), prof, [0.5, 0.55, 0.6, 0.5, 0.52, 0.58, 0.54, 0.51], 60)
    few = profile_mod.score(_feats(), prof, [0.5], 2)
    disagree = profile_mod.score(_feats(), prof, [0.5, 4.0, 0.4, 5.0, 0.6, 3.8, 0.3, 4.6], 60)
    assert many["confidence"] > few["confidence"]
    assert many["confidence"] > disagree["confidence"]
    assert 0.0 <= few["confidence"] <= 1.0


def _structured_frame(seed: int = 3) -> np.ndarray:
    """A frame with structure, not just noise: a gradient, blocks and a face-sized blob."""
    img = np.zeros((240, 320, 3), dtype=np.float32)
    for y in range(240):
        img[y, :, :] = 60 + 90 * (y / 239.0)
    for x in range(0, 320, 32):
        img[:, x:x + 2, :] += 25
    cv2.circle(img, (160, 120), 60, (150, 130, 120), -1)
    rng = np.random.default_rng(seed)
    img += rng.normal(0, 6, img.shape)
    return np.clip(img, 0, 255).astype(np.uint8)


def test_normalisation_removes_a_colour_cast_before_the_artifact_features():
    """A tungsten room shifts the channels; grey-world puts them back."""
    import tempfile
    from pathlib import Path

    img = _structured_frame()
    cast = np.clip(img.astype(np.float32) * np.array([1.25, 0.75, 1.0]), 0, 255).astype(np.uint8)
    with tempfile.TemporaryDirectory() as td:
        a, b = Path(td) / "a.png", Path(td) / "b.png"
        cv2.imwrite(str(a), img)
        cv2.imwrite(str(b), cast)
        plain = abs(artifact.frame_features(a)["chroma_var"] - artifact.frame_features(b)["chroma_var"])
        norm = {"ref_luma": 128.0}
        after = abs(artifact.frame_features(a, norm)["chroma_var"] - artifact.frame_features(b, norm)["chroma_var"])
    assert after < plain * 0.6, (plain, after)


def test_normalisation_puts_a_dim_frame_back_on_the_reference_brightness():
    """Sensor noise scales with light; the luma rescale keeps the reading comparable."""
    import tempfile
    from pathlib import Path

    img = _structured_frame()
    dim = np.clip(img.astype(np.float32) * 0.55, 0, 255).astype(np.uint8)
    with tempfile.TemporaryDirectory() as td:
        a, b = Path(td) / "a.png", Path(td) / "b.png"
        cv2.imwrite(str(a), img)
        cv2.imwrite(str(b), dim)
        plain = abs(artifact.frame_features(a)["noise_residual"] - artifact.frame_features(b)["noise_residual"])
        norm = {"ref_luma": 128.0}
        after = abs(artifact.frame_features(a, norm)["noise_residual"] - artifact.frame_features(b, norm)["noise_residual"])
    assert after < plain, (plain, after)


def _checks(artifact_conf: float, artifact_score: float = 0.02) -> dict:
    checks = {n: {"name": n, "passed": True, "score": 0.9} for n in fusion.CHECK_ORDER}
    checks["artifact"] = {"name": "artifact", "passed": False, "score": artifact_score,
                          "confidence": artifact_conf, "trained": True}
    return checks


def _model() -> dict:
    return {
        "checks": fusion.CHECK_ORDER,
        "weights": [0.3, 0.0, 0.0, 1.2, 0.5, 0.4],
        "bias": -2.0,
        "t_accept": 0.5,
        "t_reject": 0.05,
    }


def test_low_confidence_artifact_cannot_carry_a_rejection_alone():
    """With the rest of the evidence clear, an unsure artifact cue loses its veto."""
    model = _model()
    confident = fusion.fuse(_checks(1.0), model)
    unsure = fusion.fuse(_checks(0.1), model)
    assert confident["decision"] == "reject", confident
    assert unsure["decision"] != "reject", unsure
    assert "artifact_low_confidence" in fusion.reason_codes(_checks(0.1), True)


def test_low_confidence_artifact_turns_a_rejection_into_a_retry():
    """When the other cues are middling, an unsure artifact cue must not decide."""
    model = _model()
    model["t_accept"] = 0.6
    model["t_reject"] = 0.05
    # A model where the artifact cue carries real weight, which is what the profile
    # path is fitted to produce when the cue becomes informative.
    model["weights"] = [0.3, 0.0, 0.0, 6.0, 0.5, 0.4]
    # Everything except the artifact cue is mildly positive: without the artifact
    # contribution the score lands in the abstain band, with it the score is a
    # confident rejection. That is exactly the case the rule exists for.
    checks = {n: {"name": n, "passed": True, "score": 0.84} for n in fusion.CHECK_ORDER}
    checks["artifact"] = {"name": "artifact", "passed": False, "score": 0.02,
                          "confidence": 0.3, "trained": True}
    unsure = fusion.fuse(checks, model)
    assert unsure["decision"] == "retry", unsure
    assert unsure["low_confidence"]["check"] == "artifact"
    checks["artifact"]["confidence"] = 1.0
    assert fusion.fuse(checks, model)["decision"] == "reject"


def test_high_confidence_artifact_still_rejects():
    out = fusion.fuse(_checks(0.9), _model())
    assert out["decision"] == "reject"
    assert out["low_confidence"] is None


def test_fusion_reports_every_check_confidence():
    out = fusion.fuse(_checks(0.4), _model())
    assert set(out["confidences"]) == set(fusion.CHECK_ORDER)
    assert math.isclose(out["confidences"]["artifact"], 0.4, abs_tol=1e-6)
