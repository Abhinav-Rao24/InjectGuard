"""Fit the passive artifact model on a disjoint clip split.

Real clips come from the corpus; generated clips come from the talking-head
benchmark. The split is by clip, so no clip used for training is evaluated.

    python tools/train_artifact.py
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "verifier"))
sys.path.insert(0, str(ROOT))

from checks.artifact import FEATURES, video_features  # noqa: E402
from media import extract_frames  # noqa: E402


def features_for(clip: Path) -> dict:
    frames = extract_frames(clip, Path("/tmp/sbc-train") / clip.stem, fps=10.0, size=(256, 256))
    return video_features(frames)


CACHE = ROOT / "results" / "artifact_features.json"


def cached_features(clip: Path, cache: dict) -> dict:
    key = clip.name
    if key in cache:
        return cache[key]
    feats = features_for(clip)
    cache[key] = feats
    CACHE.parent.mkdir(parents=True, exist_ok=True)
    CACHE.write_text(json.dumps(cache, indent=1))
    return feats


def main(argv: list[str] | None = None) -> int:
    splits = json.loads((ROOT / "media" / "splits.json").read_text())
    real_names = splits["train"]
    fakes = sorted((ROOT / "media" / "fake").glob("*.mp4"))
    if not fakes:
        print("no generated clips found; nothing to train on")
        return 1

    cache = json.loads(CACHE.read_text()) if CACHE.exists() else {}
    budget = int(argv[1]) if argv and len(argv) > 1 else 12
    processed = 0
    rows, labels, names = [], [], []
    for name in real_names:
        clip = ROOT / "media" / "real" / name
        if not clip.exists():
            continue
        if clip.name not in cache and processed >= budget:
            print(f"budget reached at {processed} clips; rerun to continue")
            return 2
        feats = cached_features(clip, cache)
        processed += clip.name not in cache
        rows.append([feats.get(f, 0.0) for f in FEATURES])
        labels.append(0)
        names.append(name)
    for clip in fakes:
        if clip.name not in cache and processed >= budget:
            print(f"budget reached at {processed} clips; rerun to continue")
            return 2
        feats = cached_features(clip, cache)
        processed += clip.name not in cache
        rows.append([feats.get(f, 0.0) for f in FEATURES])
        labels.append(1)
        names.append(clip.name)

    X = np.asarray(rows, dtype=float)
    y = np.asarray(labels, dtype=float)
    if y.sum() < 3 or (len(y) - y.sum()) < 3:
        print(f"not enough clips to train: real={int((y == 0).sum())} fake={int(y.sum())}")
        return 1

    mean = X.mean(axis=0)
    std = X.std(axis=0)
    std[std < 1e-9] = 1.0
    Z = (X - mean) / std

    w = np.zeros(Z.shape[1])
    b = 0.0
    lr = 0.5
    for _ in range(4000):
        p = 1.0 / (1.0 + np.exp(-(Z @ w + b)))
        grad_w = Z.T @ (p - y) / len(y) + 1e-3 * w
        grad_b = float((p - y).mean())
        w -= lr * grad_w
        b -= lr * grad_b

    p = 1.0 / (1.0 + np.exp(-(Z @ w + b)))
    pred = (p > 0.5).astype(float)
    acc = float((pred == y).mean())
    # Threshold at the 90th percentile of the genuine scores: the artifact check is
    # a secondary signal, so it is tuned to a low false-positive rate on genuine
    # clips rather than to balanced accuracy.
    genuine_scores = p[y == 0]
    threshold = float(np.quantile(genuine_scores, 0.90)) if genuine_scores.size else 0.5
    threshold = max(threshold, 0.5)

    model = {
        "features": FEATURES,
        "mean": mean.tolist(),
        "std": std.tolist(),
        "weights": w.tolist(),
        "bias": b,
        "threshold": threshold,
        "train_accuracy": acc,
        "n_real": int((y == 0).sum()),
        "n_fake": int(y.sum()),
        "clips": names,
    }
    out = ROOT / "verifier" / "models" / "artifact_lr.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(model, indent=1))
    print(f"trained on {int((y == 0).sum())} real and {int(y.sum())} generated clips, "
          f"train accuracy {acc:.3f}, threshold {threshold:.3f} -> {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
