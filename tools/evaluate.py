"""Per-class error rates at fixed false-accept rates, with CIs and an ablation.

Reads results/<split>.jsonl (one line per harness run) and writes
results/summary.json and results/table.md.

Metrics, borrowed from ISO/IEC 30107-3 and adapted for injection attacks:
  BPCER  bona fide presentation classification error rate: share of genuine
         presentations not accepted.
  APCER  attack presentation classification error rate, per attack class: share
         of attacks accepted.
Rates are reported at fixed BPCER targets, with bootstrap confidence intervals.
The abstain (retry) rate is reported next to them, because abstention is half of
the claim.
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
BPCER_TARGET = 0.10


def logit(p: float) -> float:
    p = min(0.98, max(0.02, p))
    return math.log(p / (1 - p))


def load(path: Path) -> list[dict]:
    out = []
    for line in path.read_text().splitlines():
        if not line.strip():
            continue
        rec = json.loads(line)
        verdict = rec.get("verdict") or {}
        if not verdict.get("checks"):
            continue
        out.append(rec)
    return out


def fused(checks: dict, model: dict, drop: str | None = None) -> float:
    # The live verifier applies a decisive override for a video track with no mouth
    # motion at all. Evaluation has to apply the same rule or it reports decisions
    # the system does not make.
    if checks.get("av_agreement", {}).get("reason") == "no_mouth_motion":
        return 0.0
    feats = []
    for name in CHECKS:
        if name == drop:
            continue
        feats.append(logit(float(checks.get(name, {}).get("score", 0.0))))
    w = model["weights"]
    if drop is not None:
        idx = CHECKS.index(drop)
        w = [wi for i, wi in enumerate(w) if i != idx]
    z = sum(wi * fi for wi, fi in zip(w, feats)) + model["bias"]
    return 1.0 / (1.0 + math.exp(-z))


def rate_at_bpcer(genuine: np.ndarray, attacks: np.ndarray, target: float) -> tuple[float, float]:
    t = float(np.quantile(genuine, target))
    return float((attacks >= t).mean()), t


def bootstrap_ci(values: np.ndarray, stat, n: int = 1000, seed: int = 3) -> tuple[float, float]:
    rng = np.random.default_rng(seed)
    if values.size == 0:
        return (0.0, 0.0)
    out = [stat(rng.choice(values, size=values.size, replace=True)) for _ in range(n)]
    return float(np.quantile(out, 0.025)), float(np.quantile(out, 0.975))


def main(argv: list[str]) -> int:
    split = argv[1] if len(argv) > 1 else "test"
    path = ROOT / "results" / f"{split}.jsonl"
    model_path = ROOT / "verifier" / "models" / "fusion.json"
    if not path.exists():
        print(f"missing {path}")
        return 1
    model = json.loads(model_path.read_text()) if model_path.exists() else None
    data = load(path)

    genuine_rows = [r for r in data if r["scenario"] == "bona_fide"]
    classes = sorted({r["scenario"] for r in data if r["scenario"] != "bona_fide"})
    if model is None:
        print("no fusion model; run tools/calibrate.py first")
        return 1

    gen_scores = np.asarray([fused(r["verdict"]["checks"], model) for r in genuine_rows])
    t_accept = model["t_accept"]
    t_reject = model["t_reject"]
    bpcer = float((gen_scores < t_accept).mean())
    abstain_gen = float(((gen_scores >= t_reject) & (gen_scores < t_accept)).mean())

    summary: dict = {
        "split": split,
        "n_genuine": len(genuine_rows),
        "n_attack": len(data) - len(genuine_rows),
        "t_accept": t_accept,
        "t_reject": t_reject,
        "bpcer": round(bpcer, 4),
        "abstain_rate_genuine": round(abstain_gen, 4),
        "classes": {},
        "ablation": {},
    }

    for cls in classes:
        rows = [r for r in data if r["scenario"] == cls]
        scores = np.asarray([fused(r["verdict"]["checks"], model) for r in rows])
        accepted = float((scores >= t_accept).mean())
        lo, hi = bootstrap_ci(scores, lambda s: float((s >= t_accept).mean()))
        abstained = float(((scores >= t_reject) & (scores < t_accept)).mean())
        per_check = {}
        for name in CHECKS:
            vals = np.asarray([float(r["verdict"]["checks"].get(name, {}).get("score", 0.0)) for r in rows])
            gen_vals = np.asarray([float(r["verdict"]["checks"].get(name, {}).get("score", 0.0)) for r in genuine_rows])
            per_check[name] = {
                "attack_score_median": round(float(np.median(vals)), 3),
                "genuine_score_median": round(float(np.median(gen_vals)), 3),
                "attack_detect_rate_at_threshold": round(
                    float((vals < float(np.quantile(gen_vals, 0.05))).mean()), 3
                ),
            }
        summary["classes"][cls] = {
            "n": len(rows),
            "apcer_at_operating_point": round(accepted, 4),
            "apcer_ci95": [round(lo, 4), round(hi, 4)],
            "abstain_rate": round(abstained, 4),
            "median_score": round(float(np.median(scores)), 4),
            "per_check": per_check,
        }

    for drop in CHECKS:
        g = np.asarray([fused(r["verdict"]["checks"], model, drop=drop) for r in genuine_rows])
        # Same BPCER target as the operating point, read off the same split, so a
        # dropped check is judged on the rule the system actually runs.
        t = float(np.quantile(g, BPCER_TARGET))
        row = {"bpcer_at_same_rule": round(float((g < t).mean()), 4)}
        for cls in classes:
            rows = [r for r in data if r["scenario"] == cls]
            s = np.asarray([fused(r["verdict"]["checks"], model, drop=drop) for r in rows])
            row[cls] = round(float((s >= t).mean()), 4)
        summary["ablation"][f"without_{drop}"] = row

    # The operating point is one choice on a trade curve. Report the curve so the
    # choice can be argued with: each row re-sets the accept threshold to a stated
    # BPCER target on this split's genuine presentations and reads the pooled
    # attack accept rate at that threshold. It describes the trade; it is not how
    # the threshold in the model was chosen, which happens on the calibration
    # split by tools/calibrate.py.
    attack_all = np.asarray(
        [fused(r["verdict"]["checks"], model) for r in data if r["scenario"] != "bona_fide"]
    )
    trade = []
    for target in (0.05, 0.10, 0.20, 0.40):
        t = float(np.quantile(gen_scores, target))
        trade.append({
            "bpcer_target": target,
            "threshold": round(t, 4),
            "apcer_pooled": round(float((attack_all >= t).mean()), 4),
        })
    summary["trade_curve"] = trade

    lat = np.asarray([r["verdict"].get("latency_ms", 0) for r in data if r["verdict"].get("latency_ms")])
    if lat.size:
        summary["latency_ms"] = {
            "median": int(np.median(lat)),
            "p95": int(np.quantile(lat, 0.95)),
        }

    out = ROOT / "results" / "summary.json"
    out.write_text(json.dumps(summary, indent=1))

    lines = [
        f"# Results ({split} split)",
        "",
        f"Genuine presentations: {summary['n_genuine']}. Attack presentations: {summary['n_attack']}.",
        f"Operating point: accept at {t_accept:.3f}, abstain below it down to {t_reject:.3f}.",
        f"BPCER {bpcer:.1%}; genuine abstention {abstain_gen:.1%}.",
        "",
        "| attack class | n | APCER (accepted) | 95% CI | abstain |",
        "| --- | --- | --- | --- | --- |",
    ]
    for cls, row in summary["classes"].items():
        lines.append(
            f"| {cls} | {row['n']} | {row['apcer_at_operating_point']:.1%} | "
            f"[{row['apcer_ci95'][0]:.1%}, {row['apcer_ci95'][1]:.1%}] | {row['abstain_rate']:.1%} |"
        )
    lines += ["", "## Trade curve (threshold re-set on this split)", "",
              "| BPCER target | accept threshold | pooled attack accept rate |",
              "| --- | --- | --- |"]
    for row in summary["trade_curve"]:
        lines.append(f"| {row['bpcer_target']:.0%} | {row['threshold']:.3f} | {row['apcer_pooled']:.1%} |")
    if "latency_ms" in summary:
        lines += ["", f"Decision latency: median {summary['latency_ms']['median']} ms, "
                      f"p95 {summary['latency_ms']['p95']} ms."]
    lines += ["", "## Ablation (fusion with one check removed, threshold re-set to 10% BPCER)", "",
              "| removed check | " + " | ".join(classes) + " |",
              "| --- | " + " | ".join("---" for _ in classes) + " |"]
    for name, row in summary["ablation"].items():
        lines.append(f"| {name.replace('without_', '')} | " + " | ".join(f"{row[c]:.1%}" for c in classes) + " |")
    (ROOT / "results" / "table.md").write_text("\n".join(lines) + "\n")
    print("\n".join(lines))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
