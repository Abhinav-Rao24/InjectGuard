"""Rebuild phrase pool and splits from clips that can answer a challenge cleanly.

Two conditions: the transcript is 3-14 words (so the recogniser can be held to it),
and the clip is no longer than the capture window, so the media is not truncated
mid-phrase. Both are properties of the corpus, not of the verifier.
"""
import json
import pathlib
import re
import subprocess

ROOT = pathlib.Path("/workspace/uidai-session-capture")
manifest = json.loads((ROOT / "media" / "manifest.json").read_text())
CAPTURE_S = 5.0


def tokens(text: str) -> list[str]:
    return re.findall(r"[a-z0-9']+", text.lower())


def duration(path: pathlib.Path) -> float:
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)],
        capture_output=True, text=True,
    )
    try:
        return float(out.stdout.strip())
    except ValueError:
        return 99.0


usable = {}
for name, text in sorted(manifest.items()):
    path = ROOT / "media" / "real" / name
    if not path.exists():
        continue
    dur = duration(path)
    if 3 <= len(tokens(text)) <= 14 and dur <= CAPTURE_S + 0.4:
        usable[name] = text
        print(f"  {name:14s} {dur:4.1f}s  {text[:60]}")

print("usable clips:", len(usable), "of", len(manifest))
names = sorted(usable)
n = len(names)
splits = {
    "train": names[: max(1, n // 3)],
    "calib": names[max(1, n // 3): max(2, 2 * n // 3)],
    "test": names[max(2, 2 * n // 3):],
}
(ROOT / "media" / "splits.json").write_text(json.dumps(splits, indent=1))
(ROOT / "media" / "phrases.txt").write_text("\n".join(usable[x] for x in names) + "\n")
print({k: len(v) for k, v in splits.items()})
