"""Fusion and the abstain band.

Each check produces a score in [0, 1] where 1 is consistent with a genuine
presentation. Fusion is a logistic model over the log-odds of those scores,
trained on a calibration split by tools/calibrate.py. The decision is three-way:
accept, retry (abstain), reject. A retry is the honest answer when the evidence
does not clear the accept threshold: a national system would rather ask the user
again than issue a confident wrong accept.
"""
from __future__ import annotations

import json
import math
from pathlib import Path

# The checks that carry weight in the fused score, in the order the weight vector
# is stored. Compression history is deliberately absent: on the calibration split
# its distributions overlap completely (a re-encoded capture and a genuine one
# read the same), so it would contribute noise. It is still computed and returned
# as a diagnostic; see the README section on the open re-encode class.
CHECK_ORDER = ["challenge_response", "av_agreement", "attestation", "artifact",
               "recapture", "boundary"]

# Below this, a check's own confidence is too low for it to carry a rejection.
LOW_CONFIDENCE = 0.5
DIAGNOSTIC_CHECKS = ["compression"]


def _clip(p: float, lo: float = 0.02, hi: float = 0.98) -> float:
    return min(hi, max(lo, p))


def _logit(p: float) -> float:
    p = _clip(p)
    return math.log(p / (1 - p))


def load_model(path: str) -> dict | None:
    p = Path(path)
    if not p.exists():
        return None
    return json.loads(p.read_text())


def _confidence(checks: dict, name: str) -> float:
    """How much this check's score should count.

    Only the artifact check reports one today: when it is scored against a device
    profile it knows how many frames it saw and whether they agreed. A check that
    reports nothing is trusted fully, which is the behaviour the previous version
    had for every check.
    """
    raw = checks.get(name, {}).get("confidence", 1.0)
    try:
        return max(0.0, min(1.0, float(raw)))
    except (TypeError, ValueError):
        return 1.0


def fuse(checks: dict, model: dict | None, order: list[str] | None = None) -> dict:
    """checks: name -> check result dict with a 'score' in [0,1].

    A check's contribution is its weight times its confidence, so a measurement the
    check itself does not trust cannot decide the outcome on its own.
    """
    names = list(order or CHECK_ORDER)
    feats = [_logit(float(checks[name]["score"])) for name in names]
    confs = [_confidence(checks, name) for name in names]
    if model:
        w = [wi * ci for wi, ci in zip(model["weights"], confs)]
        b = model["bias"]
        t_accept = model["t_accept"]
        t_reject = model["t_reject"]
        z = sum(wi * fi for wi, fi in zip(w, feats)) + b
        p_genuine = 1.0 / (1.0 + math.exp(-z))
        trained = True
    else:
        # Untrained fallback: equal weights, conservative thresholds. Flagged in
        # the output so a reader never mistakes it for a calibrated model.
        z = 0.6 * sum(feats) / len(feats)
        p_genuine = 1.0 / (1.0 + math.exp(-z))
        t_accept, t_reject = 0.80, 0.35
        trained = False

    # Decisive overrides. Some evidence is not a score to weigh but a fact: a
    # video track with no mouth motion at all is a still image, and no combination
    # of other scores makes it a person answering a challenge. These are applied
    # after fusion and are listed in the README as hard rules.
    av = checks.get("av_agreement", {})
    if av.get("reason") == "no_mouth_motion":
        return {
            "fused_score": round(min(p_genuine, t_reject), 4),
            "decision": "reject",
            "t_accept": t_accept,
            "t_reject": t_reject,
            "fusion_trained": trained,
            "features": [round(f, 3) for f in feats],
            "override": "av_no_mouth_motion",
        }

    low_confidence = None
    if p_genuine >= t_accept:
        decision = "accept"
    elif p_genuine <= t_reject:
        decision = "reject"
    else:
        decision = "retry"

    # A rejection that rests on a measurement the check itself distrusts is not a
    # rejection, it is a failed measurement. Say so and ask for another capture
    # rather than turning the user away: with a profile, the artifact cue can be
    # weak because the room changed, and the challenge and liveness cues may be
    # perfectly clear.
    art_conf = _confidence(checks, "artifact")
    if decision == "reject" and art_conf < LOW_CONFIDENCE:
        without_art = _score_without(checks, model, names, "artifact")
        if without_art is not None and without_art > t_reject:
            decision = "retry"
            low_confidence = {"check": "artifact", "confidence": art_conf,
                              "score_without_it": round(without_art, 4)}
    return {
        "fused_score": round(p_genuine, 4),
        "decision": decision,
        "t_accept": t_accept,
        "t_reject": t_reject,
        "fusion_trained": trained,
        "features": [round(f, 3) for f in feats],
        "confidences": {n: round(c, 3) for n, c in zip(names, confs)},
        "low_confidence": low_confidence,
    }


def _score_without(checks: dict, model: dict | None, names: list[str], drop: str) -> float | None:
    """Fused score with one check's contribution removed, for the retry rule."""
    if not model or drop not in names:
        return None
    idx = names.index(drop)
    feats = [_logit(float(checks[n]["score"])) for n in names]
    confs = [_confidence(checks, n) for n in names]
    z = model["bias"]
    for i, (fi, ci) in enumerate(zip(feats, confs)):
        if i == idx:
            continue
        z += model["weights"][i] * ci * fi
    return 1.0 / (1.0 + math.exp(-z))


def reason_codes(checks: dict, presentation_ok: bool) -> list[str]:
    codes: list[str] = []
    if not presentation_ok:
        codes.append("presentation_rejected")
    cr = checks.get("challenge_response", {})
    if not cr.get("passed", False):
        codes.append("challenge_response_failed")
    av = checks.get("av_agreement", {})
    if not av.get("passed", False):
        codes.append("av_" + (av.get("reason") or "mismatch"))
    att = checks.get("attestation", {})
    for flag in att.get("flags", []):
        codes.append("att_" + flag)
    art = checks.get("artifact", {})
    if art.get("trained", False) and not art.get("passed", True):
        codes.append("artifact_high")
    if art.get("trained", False) and float(art.get("confidence", 1.0)) < LOW_CONFIDENCE:
        codes.append("artifact_low_confidence")
    rec = checks.get("recapture", {})
    if rec.get("trained", False) and not rec.get("passed", True):
        codes.append("recapture_suspected")
    bnd = checks.get("boundary", {})
    if not bnd.get("passed", True):
        codes.append("face_boundary_inconsistent")
    comp = checks.get("compression", {})
    if comp.get("trained", False) and not comp.get("passed", True):
        codes.append("recompressed_stream")
    return codes
