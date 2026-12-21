"""Train the screen-recapture detector on recaptured versus genuine clips only.

    python tools/train_recapture.py [budget]

Recapture examples are produced with the same simulation the harness uses, so the
model learns this pipeline's artifacts. That is stated in the README and the
numbers are reported as an upper bound for a detector trained on real phone-filmed
screens.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "verifier"))
sys.path.insert(0, str(ROOT))

from checks.recapture import FEATURES, video_features  # noqa: E402
from harness import media as M  # noqa: E402
from media import extract_frames  # noqa: E402

CACHE = ROOT / "results" / "recapture_features.json"


def features_of(clip: Path, tag: str) -> dict:
    cache = json.loads(CACHE.read_text()) if CACHE.exists() else {}
    key = f"{clip.name}:{tag}"
    if key in cache:
        return cache[key]
    if tag == "genuine":
        frames = extract_frames(clip, Path("/tmp/sbc-rec") / f"{clip.stem}-g", fps=12.0, size=(256, 256))
    else:
        out = Path("/tmp/sbc-rec") / f"{clip.stem}-r.y4m"
        wav = Path("/tmp/sbc-rec") / f"{clip.stem}-r.wav"
        out.parent.mkdir(parents=True, exist_ok=True)
        M.screen_recapture(clip, out, wav, seconds=4.0)
        frames = extract_frames(out, Path("/tmp/sbc-rec") / f"{clip.stem}-rf", fps=12.0, size=(256, 256))
    feats = video_features(frames)
    cache = json.loads(CACHE.read_text()) if CACHE.exists() else {}
    cache[key] = feats
    CACHE.parent.mkdir(parents=True, exist_ok=True)
    CACHE.write_text(json.dumps(cache, indent=1))
    return feats


def fit(X: np.ndarray, y: np.ndarray) -> tuple[np.ndarray, float]:
    w = np.zeros(X.shape[1])
    b = 0.0
    lr = 0.4
    for _ in range(4000):
        p = 1.0 / (1.0 + np.exp(-(X @ w + b)))
        w -= lr * (X.T @ (p - y) / len(y) + 1e-3 * w)
        b -= lr * float((p - y).mean())
    return w, b


def main(argv: list[str]) -> int:
    budget = int(argv[1]) if len(argv) > 1 else 8
    splits = json.loads((ROOT / "media" / "splits.json").read_text())
    names = splits["train"]
    rows, labels = [], []
    for name in names:
        clip = ROOT / "media" / "real" / name
        if not clip.exists():
            continue
        rows.append([features_of(clip, "genuine").get(f, 0.0) for f in FEATURES])
        labels.append(0)
        rows.append([features_of(clip, "recapture").get(f, 0.0) for f in FEATURES])
        labels.append(1)
    if len(set(labels)) < 2 or min(labels.count(0), labels.count(1)) < 3:
        print(f"not enough clips: {labels.count(0)} genuine, {labels.count(1)} recapture")
        return 1
    X = np.asarray(rows, dtype=float)
    y = np.asarray(labels, dtype=float)
    mean, std = X.mean(axis=0), X.std(axis=0)
    std[std < 1e-9] = 1.0
    Z = (X - mean) / std
    w, b = fit(Z, y)
    p = 1.0 / (1.0 + np.exp(-(Z @ w + b)))
    acc = float(((p > 0.5).astype(float) == y).mean())
    genuine = p[y == 0]
    threshold = float(max(0.5, np.quantile(genuine, 0.90))) if genuine.size else 0.5
    model = {
        "features": FEATURES,
        "mean": mean.tolist(),
        "std": std.tolist(),
        "weights": w.tolist(),
        "bias": b,
        "threshold": threshold,
        "train_accuracy": acc,
        "n_genuine": int((y == 0).sum()),
        "n_recapture": int(y.sum()),
        "clips": names,
        "note": "trained on the harness recapture simulation",
    }
    out = ROOT / "verifier" / "models" / "recapture_lr.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(model, indent=1))
    print(f"trained on {int((y == 0).sum())} genuine and {int(y.sum())} recaptured clips, "
          f"train accuracy {acc:.3f}, threshold {threshold:.3f} -> {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
