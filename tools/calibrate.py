"""Fit the fusion model on the calibration split and choose the abstain band.

Input: results/<split>.jsonl produced by harness.suite. Output:
verifier/models/fusion.json.

The thresholds are set on genuine presentations: t_accept is the score at which
only 1% of genuine presentations would be rejected, and t_reject sits at the
median of the attack scores. Between them the system abstains and asks for a
retry, which is the honest answer when the evidence is thin.
"""
from __future__ import annotations

import json
import math
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
CHECKS = ["challenge_response", "av_agreement", "attestation", "artifact",
          "recapture", "boundary", "compression"]


def logit(p: float) -> float:
    p = min(0.98, max(0.02, p))
    return math.log(p / (1 - p))


def rows(path: Path) -> list[dict]:
    out = []
    for line in path.read_text().splitlines():
        if not line.strip():
            continue
        rec = json.loads(line)
        verdict = rec.get("verdict") or {}
        checks = verdict.get("checks") or {}
        if not checks:
            continue
        out.append({"scenario": rec["scenario"], "checks": checks})
    return out


def features(checks: dict) -> list[float]:
    return [logit(float(checks.get(name, {}).get("score", 0.0))) for name in CHECKS]


def fit(X: np.ndarray, y: np.ndarray) -> tuple[np.ndarray, float]:
    """Logistic regression with a monotonicity constraint.

    Weights are projected onto the non-negative orthant after every step. A check
    that is evidence of a genuine presentation must not be able to count against
    one: without the constraint, a handful of calibration clips is enough to fit a
    negative weight on a weak check and invert its meaning, which is exactly the
    kind of silent nonsense this project is meant to avoid.
    """
    w = np.zeros(X.shape[1])
    b = 0.0
    lr = 0.3
    for _ in range(4000):
        p = 1.0 / (1.0 + np.exp(-(X @ w + b)))
        w -= lr * (X.T @ (p - y) / len(y) + 1e-3 * w)
        w = np.maximum(w, 0.0)
        b -= lr * float((p - y).mean())
    return w, b


def main(argv: list[str]) -> int:
    split = argv[1] if len(argv) > 1 else "calib"
    path = ROOT / "results" / f"{split}.jsonl"
    if not path.exists():
        print(f"missing {path}")
        return 1
    data = rows(path)
    genuine = [features(r["checks"]) for r in data if r["scenario"] == "bona_fide"]
    attacks = [features(r["checks"]) for r in data if r["scenario"] != "bona_fide"]
    if len(genuine) < 5 or len(attacks) < 5:
        print(f"not enough data: genuine={len(genuine)} attacks={len(attacks)}")
        return 1
    X = np.asarray(genuine + attacks, dtype=float)
    y = np.asarray([1.0] * len(genuine) + [0.0] * len(attacks))
    w, b = fit(X, y)

    p_gen = 1.0 / (1.0 + np.exp(-(np.asarray(genuine) @ w + b)))
    p_atk = 1.0 / (1.0 + np.exp(-(np.asarray(attacks) @ w + b)))
    # Operating point at the 10th percentile of genuine calibration scores.
    # A 1% target needs hundreds of genuine presentations to estimate; with a few
    # dozen the 1st percentile is just the smallest sample and it swings wildly.
    # The evaluation reports APCER at this point and the BPCER it actually achieves.
    t_accept = float(np.quantile(p_gen, 0.10))
    # Reject threshold at the 10th percentile of attack scores: an obvious attack
    # should be rejected, not sent back for a retry. The band between the two
    # thresholds is the abstain region.
    t_reject = float(np.quantile(p_atk, 0.10))
    if t_reject >= t_accept:
        t_reject = max(0.0, t_accept - 0.15)

    model = {
        "checks": CHECKS,
        "weights": w.tolist(),
        "bias": b,
        "t_accept": round(t_accept, 4),
        "t_reject": round(t_reject, 4),
        "n_genuine": len(genuine),
        "n_attack": len(attacks),
        "calibration_split": split,
    }
    out = ROOT / "verifier" / "models" / "fusion.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(model, indent=1))
    print(json.dumps({k: v for k, v in model.items() if k != "weights"}, indent=1))
    print(f"weights {np.round(w, 3).tolist()} bias {b:.3f} -> {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
