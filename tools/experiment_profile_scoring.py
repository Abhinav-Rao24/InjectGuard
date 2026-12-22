"""Three ways to use a device profile in the artifact score, compared offline.

    python tools/experiment_profile_scoring.py results/calib-profile.jsonl

The rows recorded by the harness carry the artifact features per presentation, so the
scoring variants can be compared without re-capturing anything:

  corpus    the shipped global model: (x - corpus_mean) / corpus_std, then the learned
            weights. This is the baseline every earlier result used.
  distance  the shipped profile path: distance from the device baseline in noise-floor
            units, read against the leave-one-out reference distance.
  device-z  device-relative standardisation into the same learned weights:
            (x - device_mean) / device_scale, then the corpus weights and bias.

The third variant exists because the first two answer different questions: the corpus
model asks "does this look like a fake from the training corpus", the distance asks
"is this unlike this device". This measures which of them separates attacks from
genuine presentations on the same captures.
"""
from __future__ import annotations

import json
import math
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent


def auc(genuine: np.ndarray, attack: np.ndarray) -> float:
    if genuine.size == 0 or attack.size == 0:
        return float("nan")
    allv = np.concatenate([genuine, attack])
    order = allv.argsort()
    ranks = np.empty_like(order, dtype=float)
    ranks[order] = np.arange(1, len(allv) + 1)
    _, inv, counts = np.unique(allv, return_inverse=True, return_counts=True)
    sum_ranks = np.zeros(len(counts))
    np.add.at(sum_ranks, inv, ranks)
    ranks = (sum_ranks / counts)[inv]
    r_gen = ranks[: len(genuine)].sum()
    return float((r_gen - len(genuine) * (len(genuine) + 1) / 2) / (len(genuine) * len(attack)))


def sigmoid(x: float) -> float:
    return 1.0 / (1.0 + math.exp(-x))


def main(argv: list[str]) -> int:
    rows_path = Path(argv[1]) if len(argv) > 1 else ROOT / "results/calib-profile.jsonl"
    model = json.loads((ROOT / "verifier/models/artifact_lr.json").read_text())
    prof = json.loads((ROOT / "verifier/models/device_profile.json").read_text())

    m_names = model["features"]
    m_mean = np.asarray(model["mean"], float)
    m_std = np.asarray(model["std"], float)
    m_w = np.asarray(model["weights"], float)
    m_b = float(model["bias"])

    p_names = prof["features"]
    p_mean = np.asarray(prof["mean"], float)
    p_scale = np.asarray(prof["scale"], float)

    rows = []
    for line in rows_path.read_text().splitlines():
        if not line.strip():
            continue
        rec = json.loads(line)
        checks = (rec.get("verdict") or {}).get("checks") or {}
        art = checks.get("artifact") or {}
        feats = art.get("features") or {}
        if not feats:
            continue
        rows.append({"scenario": rec["scenario"], "features": feats,
                     "mode": art.get("mode", "none"), "score": art.get("score", 0.0)})
    if not rows:
        print(f"no rows with artifact features in {rows_path}")
        return 1

    def score_corpus(f: dict) -> float:
        x = np.asarray([f.get(n, 0.0) for n in m_names], float)
        z = float(((x - m_mean) / m_std) @ m_w + m_b)
        return 1.0 - sigmoid(z)

    # The profile carries one extra feature (temporal noise) the global model does
    # not use, so map by name rather than by position.
    idx = {n: i for i, n in enumerate(p_names)}
    dev_mean = np.asarray([p_mean[idx[n]] if n in idx else 0.0 for n in m_names], float)
    dev_scale = np.asarray([p_scale[idx[n]] if n in idx else 1.0 for n in m_names], float)

    def score_device_z(f: dict) -> float:
        x = np.asarray([f.get(n, 0.0) for n in m_names], float)
        z = float(((x - dev_mean) / dev_scale) @ m_w + m_b)
        return 1.0 - sigmoid(z)

    variants = {"corpus": score_corpus, "distance": lambda f, r=None: r, "device-z": score_device_z}
    del variants["distance"]

    classes = sorted({r["scenario"] for r in rows if r["scenario"] != "bona_fide"})
    print(f"{rows_path}  ({len(rows)} rows, artifact modes {sorted({r['mode'] for r in rows})})")
    print()
    header = f"| attack class | n | " + " | ".join(f"AUC {k}" for k in variants) + " |"
    print(header)
    print("| --- | --- | " + " | ".join("---" for _ in variants) + " |")
    for cls in classes:
        line = [f"| {cls} | {sum(1 for r in rows if r['scenario'] == cls)} "]
        for fn in variants.values():
            gen = np.asarray([fn(r["features"]) for r in rows if r["scenario"] == "bona_fide"])
            att = np.asarray([fn(r["features"]) for r in rows if r["scenario"] == cls])
            line.append(f"| {auc(gen, att):.3f} ")
        print("".join(line) + "|")
    gen = np.asarray([r["score"] for r in rows if r["scenario"] == "bona_fide"])
    print()
    print(f"genuine median score (as shipped, profile path): {np.median(gen):.3f}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
