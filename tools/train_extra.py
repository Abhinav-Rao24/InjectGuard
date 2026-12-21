"""Train the boundary and compression-history checks.

Boundary: genuine versus face-swapped clips.
Compression: genuine versus re-encoded clips.

Both use the harness's own pipelines to build the positive class, so the models
learn this harness's artifacts. That is stated in the README; the point of these
checks is to show the signal exists and can be separated, not to claim a
production-grade detector.

    python tools/train_extra.py [budget]
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "verifier"))
sys.path.insert(0, str(ROOT))

from checks import boundary, compression  # noqa: E402
from harness import media as M  # noqa: E402
from media import extract_frames  # noqa: E402

CACHE = ROOT / "results" / "extra_features.json"
WORK = Path("/tmp/sbc-extra")


def frames_for(clip: Path, tag: str, donor: Path | None = None) -> list[Path]:
    out = WORK / f"{clip.stem}-{tag}"
    if tag == "genuine":
        return extract_frames(clip, out, fps=12.0, size=(256, 256))
    y4m = WORK / f"{clip.stem}-{tag}.y4m"
    wav = WORK / f"{clip.stem}-{tag}.wav"
    y4m.parent.mkdir(parents=True, exist_ok=True)
    if tag == "swap":
        M.face_swap(clip, donor, y4m, wav, seconds=4.0)
    else:
        M.reencode_replay(clip, y4m, wav, seconds=4.0)
    return extract_frames(y4m, out, fps=12.0, size=(256, 256))


def fit(X: np.ndarray, y: np.ndarray) -> tuple[np.ndarray, float]:
    w = np.zeros(X.shape[1])
    b = 0.0
    lr = 0.4
    for _ in range(4000):
        p = 1.0 / (1.0 + np.exp(-(X @ w + b)))
        w -= lr * (X.T @ (p - y) / len(y) + 1e-3 * w)
        b -= lr * float((p - y).mean())
    return w, b


def build(check, tag: str, clips: list[Path], budget: int, cache: dict) -> tuple[list, list]:
    rows, labels = [], []
    for idx, clip in enumerate(clips):
        donor = clips[(idx + 1) % len(clips)]
        for label, this_tag in ((0, "genuine"), (1, tag)):
            key = f"{check}:{clip.name}:{this_tag}"
            if key not in cache:
                if budget <= 0:
                    return rows, labels
                frames = frames_for(clip, this_tag, donor)
                cache[key] = check.video_features(frames)
                CACHE.write_text(json.dumps(cache, indent=1))
                budget -= 1
            rows.append([cache[key].get(f, 0.0) for f in check.FEATURES])
            labels.append(label)
    return rows, labels


def train_one(check, tag: str, clips: list[Path], out_name: str, budget: int, cache: dict) -> bool:
    rows, labels = build(check, tag, clips, budget, cache)
    if len(set(labels)) < 2 or min(labels.count(0), labels.count(1)) < 3:
        print(f"{out_name}: not enough data ({labels.count(0)} genuine, {labels.count(1)} {tag})")
        return False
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
        "features": check.FEATURES,
        "mean": mean.tolist(),
        "std": std.tolist(),
        "weights": w.tolist(),
        "bias": b,
        "threshold": threshold,
        "train_accuracy": acc,
        "n_genuine": int((y == 0).sum()),
        "n_positive": int(y.sum()),
        "note": f"trained on the harness {tag} pipeline",
    }
    out = ROOT / "verifier" / "models" / out_name
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(model, indent=1))
    print(f"{out_name}: {int((y == 0).sum())} genuine vs {int(y.sum())} {tag}, "
          f"train accuracy {acc:.3f}, threshold {threshold:.3f}")
    return True


def main(argv: list[str]) -> int:
    budget = int(argv[1]) if len(argv) > 1 else 30
    splits = json.loads((ROOT / "media" / "splits.json").read_text())
    clips = [ROOT / "media" / "real" / n for n in splits["train"] if (ROOT / "media" / "real" / n).exists()]
    cache = json.loads(CACHE.read_text()) if CACHE.exists() else {}
    ok1 = train_one(boundary, "swap", clips, "boundary_lr.json", budget, cache)
    ok2 = train_one(compression, "reencode", clips, "compression_lr.json", budget, cache)
    return 0 if (ok1 and ok2) else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
