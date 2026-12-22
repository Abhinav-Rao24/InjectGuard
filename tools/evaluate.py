"""Score a split with the real fusion code and report per-class error rates.

    python tools/evaluate.py test

Input: results/<split>.jsonl produced by harness.suite. Output: results/summary.json
and results/table.md.

The decisions here are produced by verifier/checks/fusion.py itself, not by a copy of
its arithmetic: the same function the service calls, fed the per-check results the
run recorded. That is deliberate. The previous version of this file reimplemented the
fused score and the hard rules, and the two drifted apart, which makes a results
table that describes a system nobody runs.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "verifier"))

from checks import fusion  # noqa: E402

CHECKS = list(fusion.CHECK_ORDER)
BPCER_TARGET = 0.10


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


def decide(checks: dict, model: dict, drop: str | None = None) -> dict:
    """One presentation through the live fusion, optionally without one check."""
    if drop is None:
        return fusion.fuse(checks, model)
    order = [c for c in CHECKS if c != drop]
    idx = CHECKS.index(drop)
    stripped = {k: v for k, v in model.items()}
    stripped["weights"] = [w for i, w in enumerate(model["weights"]) if i != idx]
    return fusion.fuse(checks, stripped, order=order)


def bootstrap_ci(flags: np.ndarray, n: int = 1000, seed: int = 3) -> tuple[float, float]:
    if flags.size == 0:
        return (0.0, 0.0)
    rng = np.random.default_rng(seed)
    draws = [float(rng.choice(flags, size=flags.size, replace=True).mean()) for _ in range(n)]
    return float(np.quantile(draws, 0.025)), float(np.quantile(draws, 0.975))


def main(argv: list[str]) -> int:
    split = argv[1] if len(argv) > 1 else "test"
    path = ROOT / "results" / f"{split}.jsonl"
    model_path = Path(argv[2]) if len(argv) > 2 else ROOT / "verifier" / "models" / "fusion.json"
    table_name = argv[3] if len(argv) > 3 else "table.md"
    summary_name = argv[4] if len(argv) > 4 else "summary.json"
    if not path.exists():
        print(f"missing {path}")
        return 1
    if not model_path.exists():
        print("no fusion model; run tools/calibrate.py first")
        return 1
    model = json.loads(model_path.read_text())
    data = load(path)

    genuine_rows = [r for r in data if r["scenario"] == "bona_fide"]
    classes = sorted({r["scenario"] for r in data if r["scenario"] != "bona_fide"})
    t_accept = model["t_accept"]
    t_reject = model["t_reject"]

    gen_out = [decide(r["verdict"]["checks"], model) for r in genuine_rows]
    gen_scores = np.asarray([o["fused_score"] for o in gen_out])
    bpcer = float((gen_scores < t_accept).mean())
    abstain_gen = float(np.mean([o["decision"] == "retry" for o in gen_out]))
    gen_conf = np.asarray([float(r["verdict"]["checks"].get("artifact", {}).get("confidence", 1.0))
                           for r in genuine_rows])

    profile_modes = {}
    for r in data:
        mode = (r["verdict"].get("profile") or {}).get("mode") or \
               r["verdict"]["checks"].get("artifact", {}).get("mode", "none")
        profile_modes[mode] = profile_modes.get(mode, 0) + 1

    summary: dict = {
        "split": split,
        "n_genuine": len(genuine_rows),
        "n_attack": len(data) - len(genuine_rows),
        "t_accept": t_accept,
        "t_reject": t_reject,
        "bpcer": round(bpcer, 4),
        "abstain_rate_genuine": round(abstain_gen, 4),
        "genuine_artifact_confidence_median": round(float(np.median(gen_conf)), 4) if gen_conf.size else None,
        "artifact_mode_counts": profile_modes,
        "classes": {},
        "ablation": {},
    }

    attack_all = []
    for cls in classes:
        rows = [r for r in data if r["scenario"] == cls]
        outs = [decide(r["verdict"]["checks"], model) for r in rows]
        accepted = np.asarray([o["decision"] == "accept" for o in outs], dtype=float)
        abstained = float(np.mean([o["decision"] == "retry" for o in outs]))
        lo, hi = bootstrap_ci(accepted)
        conf = np.asarray([float(r["verdict"]["checks"].get("artifact", {}).get("confidence", 1.0)) for r in rows])
        scores = np.asarray([o["fused_score"] for o in outs])
        attack_all.append(accepted)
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
            "apcer_at_operating_point": round(float(accepted.mean()), 4),
            "apcer_ci95": [round(lo, 4), round(hi, 4)],
            "abstain_rate": round(abstained, 4),
            "median_score": round(float(np.median(scores)), 4),
            "artifact_confidence_median": round(float(np.median(conf)), 4),
            "per_check": per_check,
        }

    for drop in CHECKS:
        g = np.asarray([decide(r["verdict"]["checks"], model, drop=drop)["fused_score"] for r in genuine_rows])
        t = float(np.quantile(g, BPCER_TARGET))
        row = {"bpcer_at_same_rule": round(float((g < t).mean()), 4)}
        for cls in classes:
            rows = [r for r in data if r["scenario"] == cls]
            s = np.asarray([decide(r["verdict"]["checks"], model, drop=drop)["fused_score"] for r in rows])
            row[cls] = round(float((s >= t).mean()), 4)
        summary["ablation"][f"without_{drop}"] = row

    attack_all_arr = np.concatenate(attack_all) if attack_all else np.asarray([])
    trade = []
    for target in (0.05, 0.10, 0.20, 0.40):
        t = float(np.quantile(gen_scores, target))
        trade.append({
            "bpcer_target": target,
            "threshold": round(t, 4),
            "apcer_pooled": round(float((attack_all_arr >= t).mean()), 4) if attack_all_arr.size else 0.0,
        })
    summary["trade_curve"] = trade

    lat = np.asarray([r["verdict"].get("latency_ms", 0) for r in data if r["verdict"].get("latency_ms")])
    if lat.size:
        summary["latency_ms"] = {
            "median": int(np.median(lat)),
            "p95": int(np.quantile(lat, 0.95)),
        }

    out = ROOT / "results" / summary_name
    out.write_text(json.dumps(summary, indent=1))

    lines = [
        f"# Results ({split} split)",
        "",
        f"Genuine presentations: {summary['n_genuine']}. Attack presentations: {summary['n_attack']}.",
        f"Artifact check mode: {', '.join(f'{k}={v}' for k, v in sorted(profile_modes.items()))}.",
        f"Operating point: accept at {t_accept:.3f}, abstain below it down to {t_reject:.3f}.",
        f"BPCER {bpcer:.1%}; genuine abstention {abstain_gen:.1%}.",
        "",
        "| attack class | n | APCER (accepted) | 95% CI | abstain | artifact confidence (median) |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    for cls, row in summary["classes"].items():
        lines.append(
            f"| {cls} | {row['n']} | {row['apcer_at_operating_point']:.1%} | "
            f"[{row['apcer_ci95'][0]:.1%}, {row['apcer_ci95'][1]:.1%}] | {row['abstain_rate']:.1%} | "
            f"{row['artifact_confidence_median']:.2f} |"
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
    (ROOT / "results" / table_name).write_text("\n".join(lines) + "\n")
    print("\n".join(lines))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
