"""Held-out check for the recapture detector: test-split clips, genuine vs recaptured."""
import json
import sys
from pathlib import Path

import numpy as np

ROOT = Path("/workspace/uidai-session-capture")
sys.path.insert(0, str(ROOT / "verifier"))
sys.path.insert(0, str(ROOT))

from checks.recapture import FEATURES, video_features  # noqa: E402
from harness import media as M  # noqa: E402
from media import extract_frames  # noqa: E402

model = json.loads((ROOT / "verifier/models/recapture_lr.json").read_text())
splits = json.loads((ROOT / "media/splits.json").read_text())

rows = []
for name in splits["test"]:
    clip = ROOT / "media/real" / name
    if not clip.exists():
        continue
    for tag in ("genuine", "recapture"):
        if tag == "genuine":
            frames = extract_frames(clip, Path("/tmp/rec-eval") / f"{clip.stem}-g", fps=12.0, size=(256, 256))
        else:
            y4m = Path("/tmp/rec-eval") / f"{clip.stem}.y4m"
            wav = Path("/tmp/rec-eval") / f"{clip.stem}.wav"
            y4m.parent.mkdir(parents=True, exist_ok=True)
            M.screen_recapture(clip, y4m, wav, seconds=4.0)
            frames = extract_frames(y4m, Path("/tmp/rec-eval") / f"{clip.stem}-rf", fps=12.0, size=(256, 256))
        feats = video_features(frames)
        x = np.asarray([feats.get(n, 0.0) for n in model["features"]])
        z = float(((x - np.asarray(model["mean"])) / np.asarray(model["std"])) @ np.asarray(model["weights"]) + model["bias"])
        p = 1 / (1 + np.exp(-z))
        rows.append((name, tag, round(p, 3), p >= model["threshold"]))
        print(rows[-1], flush=True)

gen = [r for r in rows if r[1] == "genuine"]
rec = [r for r in rows if r[1] == "recapture"]
acc = sum((not g[3]) for g in gen) + sum(r[3] for r in rec)
print(f"\nheld-out accuracy {acc}/{len(rows)}; genuine flagged {sum(g[3] for g in gen)}/{len(gen)}; recapture caught {sum(r[3] for r in rec)}/{len(rec)}")
