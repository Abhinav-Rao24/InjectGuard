"""Run a whole split: every genuine clip plus every attack class, one JSONL line each.

    python -m harness.suite --split test --limit 10
    python -m harness.suite --split calib --classes lipsync_synthesis,audio_injection
"""
from __future__ import annotations

import argparse
import json
import random
import sys
import time
from pathlib import Path

from .client import HarnessClient
from .run import ROOT, run_one

SPLITS = Path(__file__).resolve().parent.parent / "media" / "splits.json"
RESULTS = Path(__file__).resolve().parent.parent / "results"
CLASSES = [
    "bona_fide",
    "replay_prior_session",
    "virtual_camera_reencode",
    "screen_recapture",
    "lipsync_synthesis",
    "face_swap",
    "audio_injection",
]
FAKE_DIRS = {
    "lipsync_synthesis": ["LivePortrait", "Hallo2", "AniPortraitAudio"],
}


def load_splits() -> dict:
    return json.loads(SPLITS.read_text())


def fake_clips(generator: str) -> list[Path]:
    return sorted((ROOT / "media" / "fake").glob(f"{generator}_*.mp4"))


def plan(split: str, limit: int | None, classes: list[str], seed: int = 11) -> list[dict]:
    splits = load_splits()
    reals = [ROOT / "media" / "real" / name for name in splits[split]]
    if limit:
        reals = reals[:limit]
    rng = random.Random(seed)
    jobs: list[dict] = []
    for idx, clip in enumerate(reals):
        jobs.append({"scenario": "bona_fide", "clip": clip})
        for cls in classes:
            if cls == "bona_fide":
                continue
            if cls in FAKE_DIRS:
                pool = []
                for gen in FAKE_DIRS[cls]:
                    pool.extend(fake_clips(gen))
                if not pool:
                    continue
                # Cycle through the generator pool so consecutive clips do not
                # collapse onto the same generated file (which would silently
                # shrink the class).
                jobs.append({"scenario": cls, "clip": pool[idx % len(pool)], "is_fake_media": True})
                continue
            donor = reals[(idx + 3) % len(reals)]
            jobs.append({"scenario": cls, "clip": clip, "donor": donor})
    return jobs


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--split", default="test")
    ap.add_argument("--limit", type=int, default=None)
    ap.add_argument("--classes", default="")
    ap.add_argument("--out", default="")
    ap.add_argument("--budget-seconds", type=float, default=100.0)
    ap.add_argument("--max-runs", type=int, default=99)
    args = ap.parse_args(argv)

    classes = [c.strip() for c in args.classes.split(",") if c.strip()] or CLASSES
    jobs = plan(args.split, args.limit, classes)
    out_path = Path(args.out) if args.out else RESULTS / f"{args.split}.jsonl"
    out_path.parent.mkdir(parents=True, exist_ok=True)

    done_keys = set()
    if out_path.exists():
        for line in out_path.read_text().splitlines():
            try:
                row = json.loads(line)
            except json.JSONDecodeError:
                continue
            done_keys.add((row["scenario"], row["clip"], row.get("donor", "")))

    client = HarnessClient()
    started = time.time()
    ran = 0
    for job in jobs:
        key = (job["scenario"], str(job["clip"]), str(job.get("donor", "")))
        if key in done_keys:
            continue
        if ran >= args.max_runs or time.time() - started > args.budget_seconds:
            break
        try:
            record = run_one(job["scenario"], job["clip"], client, job.get("donor"))
        except Exception as exc:  # one broken scenario must not stop the suite
            record = {"scenario": job["scenario"], "clip": str(job["clip"]),
                      "verdict": {"error": f"{type(exc).__name__}: {exc}"}, "browser_errors": []}
        record["split"] = args.split
        record["fake_media"] = bool(job.get("is_fake_media", False))
        record["donor"] = str(job.get("donor", ""))
        record["ts"] = int(time.time())
        with out_path.open("a") as fh:
            fh.write(json.dumps(record) + "\n")
        ran += 1
        verdict = record.get("verdict") or {}
        print(
            f"{record['scenario']:24s} {Path(record['clip']).name:28s} "
            f"{verdict.get('decision','-'):7s} {verdict.get('fused_score','-')} "
            f"{','.join(verdict.get('reason_codes', []))[:60]}",
            flush=True,
        )
    remaining = len(jobs) - len(done_keys) - ran
    print(f"ran={ran} remaining={remaining} out={out_path}", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
