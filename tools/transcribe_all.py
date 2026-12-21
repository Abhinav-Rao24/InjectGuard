"""Transcribe every real clip once and cache the transcripts in media/manifest.json."""
import json
import sys
from pathlib import Path

ROOT = Path("/workspace/uidai-session-capture")
sys.path.insert(0, str(ROOT / "verifier"))
sys.path.insert(0, str(ROOT))

from checks.challenge_response import transcribe  # noqa: E402
from media import extract_audio  # noqa: E402

MANIFEST = ROOT / "media" / "manifest.json"
manifest = json.loads(MANIFEST.read_text()) if MANIFEST.exists() else {}
budget = int(sys.argv[1]) if len(sys.argv) > 1 else 10
done = 0
for clip in sorted((ROOT / "media" / "real").glob("*.mp4")):
    if clip.name in manifest:
        continue
    if done >= budget:
        print(f"budget reached ({done}); rerun to continue")
        break
    wav = Path("/tmp/transcribe") / f"{clip.stem}.wav"
    extract_audio(clip, wav)
    manifest[clip.name] = transcribe(wav, str(ROOT / "vendor" / "vosk-model-small-en-us-0.15"))
    MANIFEST.write_text(json.dumps(manifest, indent=1))
    done += 1
    print(clip.name, "|", manifest[clip.name][:70], flush=True)
print("total in manifest:", len(manifest))
