"""How well does the artifact cue separate on its own, with and without a profile?

    python tools/artifact_cue_report.py results/calib.jsonl results/calib-profile.jsonl

Fusion can give a check zero weight even when the check is doing real work, because
another check covers the same ground. So the question "what did the profile buy" has
two answers, and they need measuring separately:

  cue level   the artifact score's own separation, per attack class, as AUC against
              the genuine presentations of the same split
  decision    what the fused decision did, which tools/evaluate.py reports

This prints the first. AUC is the probability that a randomly chosen genuine
presentation scores higher than a randomly chosen attack presentation on that cue
alone; 0.5 is a coin flip.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent


def load(path: Path) -> list[dict]:
    rows = []
    for line in path.read_text().splitlines():
        if not line.strip():
            continue
        rec = json.loads(line)
        checks = (rec.get("verdict") or {}).get("checks") or {}
        if not checks:
            continue
        art = checks.get("artifact", {})
        rows.append({
            "scenario": rec["scenario"],
            "score": float(art.get("score", 0.0)),
            "confidence": float(art.get("confidence", 1.0)),
            "distance": float(art.get("distance", 0.0)) if art.get("distance") is not None else 0.0,
            "mode": art.get("mode", "none"),
        })
    return rows


def auc(genuine: np.ndarray, attack: np.ndarray) -> float:
    if genuine.size == 0 or attack.size == 0:
        return float("nan")
    # Rank-based AUC, ties counted as half.
    allv = np.concatenate([genuine, attack])
    order = allv.argsort()
    ranks = np.empty_like(order, dtype=float)
    ranks[order] = np.arange(1, len(allv) + 1)
    # Average ranks for ties.
    _, inv, counts = np.unique(allv, return_inverse=True, return_counts=True)
    sum_ranks = np.zeros(len(counts))
    np.add.at(sum_ranks, inv, ranks)
    ranks = (sum_ranks / counts)[inv]
    r_gen = ranks[: len(genuine)].sum()
    return float((r_gen - len(genuine) * (len(genuine) + 1) / 2) / (len(genuine) * len(attack)))


def main(argv: list[str]) -> int:
    if len(argv) < 3:
        print(__doc__)
        return 1
    a, b = Path(argv[1]), Path(argv[2])
    la, lb = argv[3] if len(argv) > 3 else "global", argv[4] if len(argv) > 4 else "profile"
    rows_a, rows_b = load(a), load(b)

    def summarise(rows, label):
        gen = np.asarray([r["score"] for r in rows if r["scenario"] == "bona_fide"])
        genc = np.asarray([r["confidence"] for r in rows if r["scenario"] == "bona_fide"])
        classes = sorted({r["scenario"] for r in rows if r["scenario"] != "bona_fide"})
        modes = sorted({r["mode"] for r in rows})
        out = {"label": label, "modes": modes, "genuine_score_median": float(np.median(gen)),
               "genuine_confidence_median": float(np.median(genc)) if genc.size else float("nan"),
               "classes": {}}
        for cls in classes:
            att = np.asarray([r["score"] for r in rows if r["scenario"] == cls])
            attc = np.asarray([r["confidence"] for r in rows if r["scenario"] == cls])
            out["classes"][cls] = {
                "n": int(att.size),
                "attack_score_median": float(np.median(att)),
                "attack_confidence_median": float(np.median(attc)) if attc.size else float("nan"),
                "auc": auc(gen, att),
            }
        return out

    sa, sb = summarise(rows_a, la), summarise(rows_b, lb)
    print(f"artifact cue, {la} (modes {sa['modes']}) vs {lb} (modes {sb['modes']})")
    print()
    print(f"genuine score median: {sa['genuine_score_median']:.3f} -> {sb['genuine_score_median']:.3f}")
    print(f"genuine confidence median: {sa['genuine_confidence_median']:.2f} -> {sb['genuine_confidence_median']:.2f}")
    print()
    print(f"| attack class | n | AUC {la} | AUC {lb} | change | attack score median {la} | {lb} |")
    print("| --- | --- | --- | --- | --- | --- | --- |")
    for cls in sa["classes"]:
        x, y = sa["classes"][cls], sb["classes"][cls]
        print(f"| {cls} | {y['n']} | {x['auc']:.3f} | {y['auc']:.3f} | {y['auc'] - x['auc']:+.3f} | "
              f"{x['attack_score_median']:.3f} | {y['attack_score_median']:.3f} |")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
