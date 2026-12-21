# Reproducing the numbers

## 1. Environment

Go 1.26, Node 22, Python 3.10. No GPU. One core is enough; the whole evaluation
takes about 25 minutes at roughly 17 seconds per presentation.

```bash
python3 -m venv .venv && .venv/bin/pip install -r verifier/requirements.txt
npm install && (cd capture-client && npx vite build)
(cd challenge-service && go build -o ../bin/challenge-service .)
```

## 2. Data

```bash
# real talking-head clips (CelebV-HQ mirror, research use)
python - <<'PY'
import json, urllib.request, pathlib
api = json.load(urllib.request.urlopen("https://huggingface.co/api/datasets/saeed-5959/celebv_hq_head_talking"))
files = [s["rfilename"] for s in api["siblings"] if s["rfilename"].startswith("head_talk/")]
for i, f in enumerate(files[:70]):
    out = pathlib.Path(f"media/real/real_{i}.mp4")
    if not out.exists():
        urllib.request.urlretrieve(
            f"https://huggingface.co/datasets/saeed-5959/celebv_hq_head_talking/resolve/main/{f}", out)
PY

# generated talking heads (TalkingHeadBench, MIT-tagged)
python - <<'PY'
import json, urllib.request, pathlib
api = json.load(urllib.request.urlopen("https://huggingface.co/api/datasets/luchaoqi/TalkingHeadBench"))
files = [s["rfilename"] for s in api["siblings"]]
for gen in ("LivePortrait", "Hallo2", "AniPortraitAudio"):
    for f in [x for x in files if x.startswith(f"fake/{gen}/test/")][:14]:
        out = pathlib.Path("media/fake") / f"{gen}_{pathlib.Path(f).name}"
        if not out.exists():
            urllib.request.urlretrieve(
                f"https://huggingface.co/datasets/luchaoqi/TalkingHeadBench/resolve/main/{f}", out)
PY

# speech recognition model and TTS voice
curl -L -o vendor/vosk-model.zip https://alphacephei.com/vosk/models/vosk-model-small-en-us-0.15.zip
(cd vendor && unzip -q vosk-model.zip)
curl -L -o vendor/piper/en_US-amy-medium.onnx \
  https://huggingface.co/rhasspy/piper-voices/resolve/main/en/en_US/amy/medium/en_US-amy-medium.onnx
curl -L -o vendor/piper/en_US-amy-medium.onnx.json \
  https://huggingface.co/rhasspy/piper-voices/resolve/main/en/en_US/amy/medium/en_US-amy-medium.onnx.json
```

## 3. Transcribe, split, train

```bash
.venv/bin/python tools/transcribe_all.py 70   # rerun until it reports the full manifest
.venv/bin/python tools/rebuild_splits.py      # keeps clips whose transcript is checkable
.venv/bin/python tools/train_artifact.py 60   # rerun until it reports a trained model
```

## 4. Run the evaluation

```bash
scripts/dev.sh restart                        # must run in the same shell call as the suite
.venv/bin/python -m harness.suite --split calib --out results/calib.jsonl
.venv/bin/python tools/calibrate.py calib
.venv/bin/python -m harness.suite --split test --out results/test.jsonl
.venv/bin/python tools/evaluate.py test
```

The suite is resumable: it skips presentations already recorded in the JSONL file,
so a run interrupted by a shell timeout can be continued. Services do not survive
between shell calls in this sandbox, which is why every suite invocation restarts
them.

## 5. One scenario, for the demo

```bash
.venv/bin/python -m harness.run --scenario bona_fide --clip media/real/real_1.mp4 \
  --screenshot /tmp/genuine.png
.venv/bin/python -m harness.run --scenario replay_prior_session --clip media/real/real_1.mp4 \
  --screenshot /tmp/replay.png
```
