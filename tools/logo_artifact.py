"""Leave-one-generator-out evaluation for the passive artifact model.

The artifact model in verifier/models is trained on all three generators, so its
test numbers answer "does it catch a generator it has seen". This script answers the
harder question: does it catch a generator it has never seen. For each generator it
trains on the other two plus genuine clips, then scores the held-out generator.

    python tools/logo_artifact.py
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "verifier"))

from checks.artifact import FEATURES  # noqa: E402

CACHE = ROOT / "results" / "artifact_features.json"
GENERATORS = ("LivePortrait", "Hallo2", "AniPortraitAudio")


def fit(X: np.ndarray, y: np.ndarray) -> tuple[np.ndarray, float]:
    w = np.zeros(X.shape[1])
    b = 0.0
    lr = 0.5
    for _ in range(4000):
        p = 1.0 / (1.0 + np.exp(-(X @ w + b)))
        w -= lr * (X.T @ (p - y) / len(y) + 1e-3 * w)
        b -= lr * float((p - y).mean())
    return w, b


def score(feats: list[dict], mean, std, w, b) -> np.ndarray:
    X = np.asarray([[f.get(k, 0.0) for k in FEATURES] for f in feats], dtype=float)
    Z = (X - mean) / std
    return 1.0 / (1.0 + np.exp(-(Z @ w + b)))


def main() -> int:
    if not CACHE.exists():
        print("no feature cache; run tools/train_artifact.py first")
        return 1
    cache = json.loads(CACHE.read_text())
    splits = json.loads((ROOT / "media" / "splits.json").read_text())

    from checks.artifact import video_features
    from media import extract_frames

    def real(names):
        out = []
        for n in names:
            if n in cache:
                out.append(cache[n])
                continue
            clip = ROOT / "media" / "real" / n
            if not clip.exists():
                continue
            frames = extract_frames(clip, Path("/tmp/logo") / clip.stem, fps=10.0, size=(256, 256))
            feats = video_features(frames)
            cache[n] = feats
            CACHE.write_text(json.dumps(cache, indent=1))
            out.append(feats)
        return out

    def fake(gen):
        return [v for k, v in cache.items() if k.startswith(gen)]

    train_real = real(splits["train"])
    test_real = real(splits["test"])
    results = {}

    # Pooled model: trained on all generators, the model the system ships with.
    pooled_fakes = [f for g in GENERATORS for f in fake(g)]
    X = np.asarray([[f.get(k, 0.0) for k in FEATURES] for f in train_real + pooled_fakes])
    y = np.asarray([0.0] * len(train_real) + [1.0] * len(pooled_fakes))
    mean, std = X.mean(axis=0), X.std(axis=0)
    std[std < 1e-9] = 1.0
    w, b = fit((X - mean) / std, y)
    p_real = score(test_real, mean, std, w, b)
    threshold = float(np.quantile(p_real, 0.90)) if p_real.size else 0.5
    pooled = {g: float((score(fake(g), mean, std, w, b) >= threshold).mean()) for g in GENERATORS}
    results["pooled"] = {
        "threshold": round(threshold, 3),
        "false_positive_on_genuine": round(float((p_real >= threshold).mean()), 3),
        "detected_by_generator": {g: round(v, 3) for g, v in pooled.items()},
    }

    # Leave-one-generator-out: never sees the generator it is scored on.
    for held in GENERATORS:
        others = [f for g in GENERATORS if g != held for f in fake(g)]
        X = np.asarray([[f.get(k, 0.0) for k in FEATURES] for f in train_real + others])
        y = np.asarray([0.0] * len(train_real) + [1.0] * len(others))
        mean, std = X.mean(axis=0), X.std(axis=0)
        std[std < 1e-9] = 1.0
        w, b = fit((X - mean) / std, y)
        p_real = score(test_real, mean, std, w, b)
        threshold = float(np.quantile(p_real, 0.90)) if p_real.size else 0.5
        held_scores = score(fake(held), mean, std, w, b)
        results[f"without_{held}"] = {
            "threshold": round(threshold, 3),
            "false_positive_on_genuine": round(float((p_real >= threshold).mean()), 3),
            "detected_on_held_out": round(float((held_scores >= threshold).mean()), 3),
            "n_held_out": int(len(held_scores)),
        }

    out = ROOT / "results" / "logo_artifact.json"
    out.write_text(json.dumps(results, indent=1))
    print(json.dumps(results, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
