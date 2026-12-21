"""Fit the fusion model on the calibration split and choose the abstain band.

Input: results/calib.jsonl produced by harness.suite. Output: verifier/models/fusion.json.

Two decisions are made here, and they are made differently on purpose.

Weights. A logistic model over the log-odds of the six scored checks, fitted with
the weights projected onto the non-negative orthant after every step. A check
that is evidence of a genuine presentation must not be able to count against one;
without the constraint a handful of calibration clips is enough to fit a negative
weight on a weak check and invert its meaning.

Accept threshold. Not a raw percentile of a single small sample. The calibration
split is resplit many times into five folds; within a resplit the model is fitted
on four fifths of the presentations and every held-out fifth is scored, so each
presentation receives a score from a model that never saw it. The threshold that
meets the stated BPCER target is read from those pooled held-out scores, once per
resplit. The threshold written into the model is the smallest across resplits, so
the target holds in the worst resplit rather than on average, and the spread
across resplits is printed and stored.

The error rate is read on pooled held-out scores rather than per fold because five
held-out genuine presentations per fold can only produce BPCER values of 0, 20, 40
percent: a per-fold target of 10% is not expressible at that granularity, and
picking the per-fold minimum instead would drive the threshold to the lowest
genuine score in the whole split.
"""
from __future__ import annotations

import json
import math
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
CHECKS = ["challenge_response", "av_agreement", "attestation", "artifact",
          "recapture", "boundary"]

# The BPCER target this operating point is built to. UIDAI-style face
# authentication guidance and the face-recognition literature usually quote 1%
# false non-match, and that is the number to build toward. It is not the number
# this dataset can estimate: with 25 genuine presentations in the calibration
# split, the 1st percentile is the single lowest sample and moves with any
# resplit. 10% is the tightest target that 25 presentations can support (it puts
# at least two presentations on the wrong side of the threshold), so it is the
# target stated here. The evaluation reports the BPCER actually achieved, and the
# README says what more data would buy.
BPCER_TARGET = 0.10
FOLDS = 5
REPEATS = 40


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
    """Logistic regression with non-negative weights (see module docstring)."""
    w = np.zeros(X.shape[1])
    b = 0.0
    lr = 0.3
    for _ in range(4000):
        p = 1.0 / (1.0 + np.exp(-(X @ w + b)))
        w -= lr * (X.T @ (p - y) / len(y) + 1e-3 * w)
        w = np.maximum(w, 0.0)
        b -= lr * float((p - y).mean())
    return w, b


def score(X: np.ndarray, w: np.ndarray, b: float) -> np.ndarray:
    return 1.0 / (1.0 + np.exp(-(X @ w + b)))


def cross_validated_threshold(genuine: np.ndarray, attacks: np.ndarray,
                              target: float, folds: int, repeats: int,
                              seed: int = 5) -> dict:
    """Repeated k-fold threshold selection.

    Each resplit scores every presentation with a model that did not see it, and
    reads the threshold that meets `target` off the pooled held-out scores. The
    returned threshold is the smallest across resplits, so the target holds in
    the worst resplit, and the spread across resplits is reported with it.
    """
    rng = np.random.default_rng(seed)
    n_g = len(genuine)
    per_repeat: list[dict] = []
    for _ in range(repeats):
        gi = rng.permutation(n_g)
        ai = rng.permutation(len(attacks))
        g_held = np.empty(n_g)
        a_held = np.empty(len(attacks))
        for f in range(folds):
            g_te = gi[f::folds]
            a_te = ai[f::folds]
            g_tr = np.setdiff1d(gi, g_te)
            a_tr = np.setdiff1d(ai, a_te)
            if len(g_te) == 0 or len(g_tr) == 0 or len(a_tr) == 0:
                continue
            Xtr = np.vstack([genuine[g_tr], attacks[a_tr]])
            ytr = np.concatenate([np.ones(len(g_tr)), np.zeros(len(a_tr))])
            w, b = fit(Xtr, ytr)
            g_held[g_te] = score(genuine[g_te], w, b)
            a_held[a_te] = score(attacks[a_te], w, b)
        t = float(np.quantile(g_held, target))
        per_repeat.append({
            "threshold": t,
            "genuine": g_held,
            "attacks": a_held,
        })
    ths = np.asarray([r["threshold"] for r in per_repeat])
    chosen = float(ths.min())
    # Both error rates at the single chosen threshold, resplit by resplit.
    bpcer_at = [float((r["genuine"] < chosen).mean()) for r in per_repeat]
    apcer_at = [float((r["attacks"] >= chosen).mean()) for r in per_repeat]
    return {
        "resplits": len(per_repeat),
        "folds_per_resplit": folds,
        "target": target,
        "chosen_threshold": chosen,
        "threshold_min": float(ths.min()),
        "threshold_median": float(np.median(ths)),
        "threshold_max": float(ths.max()),
        "threshold_sd": float(ths.std()),
        "bpcer_mean": float(np.mean(bpcer_at)),
        "bpcer_max": float(np.max(bpcer_at)),
        "apcer_mean": float(np.mean(apcer_at)),
        "apcer_max": float(np.max(apcer_at)),
    }


def main(argv: list[str]) -> int:
    split = argv[1] if len(argv) > 1 else "calib"
    path = ROOT / "results" / f"{split}.jsonl"
    if not path.exists():
        print(f"missing {path}")
        return 1
    data = rows(path)
    genuine = np.asarray([features(r["checks"]) for r in data if r["scenario"] == "bona_fide"], dtype=float)
    attacks = np.asarray([features(r["checks"]) for r in data if r["scenario"] != "bona_fide"], dtype=float)
    if len(genuine) < 5 or len(attacks) < 5:
        print(f"not enough data: genuine={len(genuine)} attacks={len(attacks)}")
        return 1

    cv = cross_validated_threshold(genuine, attacks, BPCER_TARGET, FOLDS, REPEATS)
    print(json.dumps(cv, indent=1))

    X = np.vstack([genuine, attacks])
    y = np.concatenate([np.ones(len(genuine)), np.zeros(len(attacks))])
    w, b = fit(X, y)

    t_accept = cv["chosen_threshold"]
    p_atk = score(attacks, w, b)
    # Reject threshold at the 10th percentile of attack scores: an obvious attack
    # should be rejected outright, not sent back for a retry. The band between the
    # two thresholds is the abstain region.
    t_reject = float(np.quantile(p_atk, 0.10))
    if t_reject >= t_accept:
        t_reject = max(0.0, t_accept - 0.15)

    p_gen = score(genuine, w, b)
    in_sample_bpcer = float((p_gen < t_accept).mean())

    model = {
        "checks": CHECKS,
        "weights": w.tolist(),
        "bias": b,
        "t_accept": round(t_accept, 4),
        "t_reject": round(t_reject, 4),
        "n_genuine": int(len(genuine)),
        "n_attack": int(len(attacks)),
        "calibration_split": split,
        "threshold_selection": {
            "method": "repeated 5-fold resplits, pooled held-out scores, worst-resplit BPCER target",
            "bpcer_target": BPCER_TARGET,
            "resplits": cv["resplits"],
            "folds_per_resplit": cv["folds_per_resplit"],
            "threshold_spread": [round(cv["threshold_min"], 4),
                                 round(cv["threshold_median"], 4),
                                 round(cv["threshold_max"], 4)],
            "threshold_sd": round(cv["threshold_sd"], 4),
            "cv_bpcer_mean": round(cv["bpcer_mean"], 4),
            "cv_bpcer_max": round(cv["bpcer_max"], 4),
            "cv_apcer_mean": round(cv["apcer_mean"], 4),
            "cv_apcer_max": round(cv["apcer_max"], 4),
            "in_sample_bpcer": round(in_sample_bpcer, 4),
        },
    }
    out = ROOT / "verifier" / "models" / "fusion.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(model, indent=1))
    print(json.dumps({k: v for k, v in model.items() if k != "weights"}, indent=1))
    print(f"weights {np.round(w, 3).tolist()} bias {b:.3f} -> {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
