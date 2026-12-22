"""Build a per-device calibration profile from a handful of genuine captures.

    python tools/build_profile.py --split train --out verifier/models/device_profile.json \
        --device "chromium file-backed capture" --lighting "indoor, single source"

The profile is what turns the artifact score from "does this look like the average
fake in a public corpus" into "does this look like this camera, in this light,
behaving as it usually does". It needs genuine captures from one device and one
lighting condition, nothing else: no attacks, no labels beyond "these are real".

Everything that produced it is recorded with it: the clips, their hashes, the
command, the commit and the split, so a profile found in a deployment can be traced
back to the captures it came from.
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "verifier"))

from checks import artifact, profile as profile_mod  # noqa: E402
from media import extract_frames  # noqa: E402


def _commit() -> str:
    try:
        return subprocess.run(["git", "-C", str(ROOT), "rev-parse", "--short", "HEAD"],
                              capture_output=True, text=True, check=True).stdout.strip()
    except (subprocess.CalledProcessError, FileNotFoundError):
        return "unknown"


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()[:16]


def _mean_luma(frames: list[Path]) -> float:
    vals = []
    for p in frames[::5][:12]:
        img = cv2.imread(str(p), cv2.IMREAD_GRAYSCALE)
        if img is not None:
            vals.append(float(img.mean()))
    return float(np.mean(vals)) if vals else 0.0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--split", default="", help="split name from media/splits.json")
    ap.add_argument("--clips", nargs="*", default=[], help="explicit clip paths")
    ap.add_argument("--out", default=str(ROOT / "verifier/models/device_profile.json"))
    ap.add_argument("--device", default="unnamed device")
    ap.add_argument("--lighting", default="unnamed lighting")
    ap.add_argument("--fps", type=float, default=12.0)
    ap.add_argument("--limit", type=int, default=0, help="use at most N clips")
    args = ap.parse_args(argv)

    clips: list[Path] = [Path(c) for c in args.clips]
    if args.split:
        splits = json.loads((ROOT / "media/splits.json").read_text())
        if args.split not in splits:
            print(f"unknown split {args.split}; have {sorted(splits)}")
            return 1
        clips += [ROOT / "media/real" / name for name in splits[args.split]]
    clips = [c for c in clips if c.exists()]
    if args.limit:
        clips = clips[: args.limit]
    if len(clips) < 3:
        print(f"need at least three clips, got {len(clips)}")
        return 1

    per_clip: list[dict] = []
    hashes: list[str] = []
    lumas: list[float] = []
    frame_total = 0
    work = Path(tempfile.mkdtemp(prefix="profile-"))
    try:
        for clip in sorted(clips):
            frames = extract_frames(clip, work / clip.stem, fps=args.fps)
            frame_total += len(frames)
            feats = artifact.video_features(frames)
            per_clip.append(feats)
            hashes.append(f"{clip.name}:{_sha256(clip)}")
            lumas.append(_mean_luma(frames))
            print(f"  {clip.name:28s} " + " ".join(f"{k}={v:.4f}" for k, v in feats.items()))
    finally:
        shutil.rmtree(work, ignore_errors=True)

    prov = {
        "created_at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
        "command": " ".join(sys.argv),
        "commit": _commit(),
        "split": args.split or "explicit clips",
        "clips": [c.name for c in sorted(clips)],
        "clip_sha256": hashes,
        "frames": frame_total,
        "ref_luma": float(np.median(lumas)) if lumas else 0.0,
        "fps": args.fps,
    }
    prov["id"] = f"dev-{dt.datetime.now(dt.timezone.utc).strftime('%Y%m%dT%H%M%SZ')}"

    prof = profile_mod.build(
        per_clip,
        device={"label": args.device},
        lighting={"label": args.lighting},
        provenance=prov,
    )
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(prof, indent=1))
    print(json.dumps({k: prof[k] for k in ("id", "d_ref", "d_sigma", "ref_luma", "samples")} if "id" in prof
                     else {k: prof[k] for k in ("d_ref", "d_sigma", "ref_luma", "samples")}, indent=1))
    print(f"wrote {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
