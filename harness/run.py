"""Scenario runner: build media, drive a real browser, collect the verdict.

One command per scenario, and one command for the whole suite:

    python -m harness.run --scenario bona_fide --clip media/real/real_3.mp4
    python -m harness.run --suite --split test --limit 40
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
from pathlib import Path

from . import media as M
from .client import HarnessClient
from .tts import synthesize

ROOT = Path(__file__).resolve().parent.parent
WORK = Path("/tmp/sbc-harness")
PIPER_MODEL = ROOT / "vendor" / "piper" / "en_US-amy-medium.onnx"
ORIGIN = "http://127.0.0.1:8090"


def _log(msg: str) -> None:
    print(msg, flush=True)


CACHE_DIR = Path("/tmp/sbc-media-cache")


def build_media(scenario: str, clip: Path, phrase: str, work: Path, donor: Path | None = None) -> tuple[Path, Path]:
    """Built media is cached by scenario, clip and phrase.

    The same clip answers the same phrase in many runs (calibration and test both
    draw from one pool), so rebuilding the Y4M and WAV every time was pure waste on
    a single core.
    """
    import hashlib

    key = hashlib.sha256(f"{scenario}|{clip.name}|{phrase}|{donor}".encode()).hexdigest()[:16]
    cached = CACHE_DIR / key
    if (cached / "v.y4m").exists() and (cached / "a.wav").exists():
        return cached / "v.y4m", cached / "a.wav"
    work = cached
    work.mkdir(parents=True, exist_ok=True)
    y4m = work / "v.y4m"
    wav = work / "a.wav"
    seconds = 5.0
    if scenario == "bona_fide":
        M.to_y4m(clip, y4m, seconds)
        M.to_wav(clip, wav, seconds)
    elif scenario == "replay_prior_session":
        M.to_y4m(clip, y4m, seconds)
        M.to_wav(clip, wav, seconds)
    elif scenario == "virtual_camera_reencode":
        M.reencode_replay(clip, y4m, wav, seconds)
    elif scenario == "screen_recapture":
        M.screen_recapture(clip, y4m, wav, seconds)
    elif scenario == "face_swap":
        if donor is None:
            raise SystemExit("face_swap needs --donor")
        M.face_swap(clip, donor, y4m, wav, seconds)
    elif scenario == "lipsync_synthesis":
        M.to_y4m(clip, y4m, seconds)
        M.to_wav(clip, wav, seconds)
    elif scenario == "audio_injection":
        tts = work / "tts.wav"
        synthesize(phrase, PIPER_MODEL, tts, piper_bin=str(ROOT / ".venv" / "bin" / "piper"))
        M.still_with_tts(clip, tts, y4m, wav, seconds)
    else:
        raise SystemExit(f"unknown scenario {scenario}")
    return y4m, wav


def run_browser(y4m: Path, wav: Path, issued, screenshot: Path | None, timeout_ms: int = 45000) -> dict:
    from urllib.parse import urlencode

    query = urlencode({
        "auto": "1",
        "duration": "5000",
        "token": issued.token,
        "sid": issued.session_id,
        "cid": issued.challenge_id,
        "nonce": issued.nonce,
        "proof": issued.proof,
        "content": issued.content,
    })
    job = {"url": f"{ORIGIN}/?{query}", "y4m": str(y4m), "wav": str(wav), "timeoutMs": timeout_ms}
    if screenshot:
        job["screenshot"] = str(screenshot)
    out = subprocess.run(
        ["node", str(ROOT / "harness" / "browser.js"), json.dumps(job)],
        capture_output=True, text=True, timeout=timeout_ms / 1000 + 30,
    )
    if out.returncode != 0:
        return {"error": f"browser exit {out.returncode}: {out.stderr[-400:]}"}
    try:
        return json.loads(out.stdout)
    except json.JSONDecodeError:
        return {"error": f"browser produced no JSON: {out.stdout[-400:]}"}


def load_manifest() -> dict[str, str]:
    path = ROOT / "media" / "manifest.json"
    return json.loads(path.read_text()) if path.exists() else {}


def resolve_clip(scenario: str, phrase: str, default: Path | None) -> Path:
    """Pick the clip that actually says the issued phrase.

    For a genuine presentation the media must answer the challenge, so the clip is
    chosen by transcript. Manipulation scenarios start from that same genuine
    response, which is the realistic threat: the attacker has the user's answer to
    this challenge and transforms it.
    """
    manifest = load_manifest()
    matching = [name for name, text in manifest.items() if text.strip() == phrase.strip()]
    if scenario in {"bona_fide", "screen_recapture", "virtual_camera_reencode", "face_swap", "audio_injection"}:
        if matching:
            return ROOT / "media" / "real" / matching[0]
        if default:
            return default
        raise SystemExit(f"no clip in the manifest says the issued phrase: {phrase!r}")
    if scenario == "replay_prior_session":
        others = [n for n, t in manifest.items() if t.strip() != phrase.strip()]
        if others:
            return ROOT / "media" / "real" / others[0]
    return default or ROOT / "media" / "real" / "real_3.mp4"


def run_one(scenario: str, clip: Path, client: HarnessClient, donor: Path | None = None,
            screenshot: Path | None = None) -> dict:
    issued = client.issue()
    phrase = issued.content
    if scenario in {"bona_fide", "screen_recapture", "virtual_camera_reencode", "face_swap", "audio_injection", "replay_prior_session"}:
        clip = resolve_clip(scenario, phrase, clip)
    work = WORK / f"{scenario}-{int(time.time()*1000)}"
    started = time.perf_counter()
    y4m, wav = build_media(scenario, clip, phrase, work, donor)
    media_ms = int((time.perf_counter() - started) * 1000)
    out = run_browser(y4m, wav, issued, screenshot)
    result = out.get("result") or {}
    return {
        "scenario": scenario,
        "clip": str(clip),
        "challenge": phrase,
        "media_build_ms": media_ms,
        "verdict": result,
        "browser_errors": out.get("errors", []),
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--scenario", default="bona_fide")
    ap.add_argument("--clip")
    ap.add_argument("--donor")
    ap.add_argument("--out")
    ap.add_argument("--screenshot")
    args = ap.parse_args(argv)

    client = HarnessClient()
    clip = Path(args.clip) if args.clip else ROOT / "media" / "real" / "real_3.mp4"
    donor = Path(args.donor) if args.donor else None
    shot = Path(args.screenshot) if args.screenshot else None
    record = run_one(args.scenario, clip, client, donor, shot)
    print(json.dumps(record, indent=1)[:4000])
    if args.out:
        Path(args.out).write_text(json.dumps(record, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
