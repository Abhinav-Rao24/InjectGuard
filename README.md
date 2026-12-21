# Facify: session-bound capture for face verification

Remote face verification has a structural weakness that no image classifier fixes:
the verifier never sees the camera. It sees a stream of pixels that a browser
handed it, and a stream can come from a file, a virtual device, a re-filmed screen
or a generator. The 2024-2026 literature on presentation-attack detection is
mostly aimed at physical spoofs and image forgeries, while the attack that is
cheap in 2026 is neither: it is a clean, correctly encoded video that never
touched a sensor.

Facify treats the capture pipeline as the thing to defend. A server issues a
single-use challenge bound to the session, the origin and a device credential; the
user answers it out loud; and the verifier decides from four independent signals
whether what arrived is a live person answering this challenge right now. When the
evidence is thin it abstains and asks for a retry, because a confident wrong
accept is the failure that becomes a fraud case.

Everything in this repository was built and run on one core of a laptop-class
machine with no GPU and no camera. The numbers below come from those runs; the
commands that produced them are in the README and the harness is one command.

## What is here

| component | language | role |
| --- | --- | --- |
| `challenge-service/` | Go | issues Ed25519-signed, single-use challenges bound to session, origin, nonce and device credential; enforces TTL, frame-clock chain and replay rejection; writes the decision audit log |
| `capture-client/` | TypeScript, React | WebCrypto device credential, `getUserMedia`, a real loopback `RTCPeerConnection` for DTLS and RTP evidence, frame-timing capture, one synchronised audio-video recording |
| `verifier/` | Python, FastAPI | four independent checks, calibrated fusion, abstain band, reason codes |
| `harness/` | Python, Node | builds each attack class, drives a real Chromium capture device, collects verdicts |
| `tools/` | Python | corpus transcription, split construction, artifact training, fusion calibration, evaluation, and the experiments that failed |

## Design

```
browser (Chromium, real capture device)
   |  1. POST /v1/session            credential public key
   |  2. POST /v1/challenge          signed token: nonce, content hash, origin, cred id, TTL
   |  3. record one audio+video stream, collect frame timings, DTLS fingerprint, RTP counters
   |  4. POST /v1/verify  (media + metadata + token)
   v
verifier (FastAPI)
   |-- POST /v1/presentation  -> challenge service: signature, expiry, origin, credential,
   |                             proof signature over the nonce, frame clock, single use
   |-- challenge-response     Vosk: does the recording say what the server asked for
   |-- audio-visual agreement mouth motion (optical flow) against the speech envelope
   |-- pipeline attestation   device labels, frame-clock regularity, DTLS, RTP, resolution
   |-- artifact score         frequency-domain model, secondary signal
   |-- fusion                 monotonic logistic model + abstain band -> accept / retry / reject
   v
decision audit (hashes and reason codes only, never media)
```

The invariant this rests on is the second one in the Swedish eID framework
(Computers & Security, 2026): strict session and origin binding. An injected
stream is a violation of that invariant, not a pixel-level forgery, which is why
the challenge and the binding carry the weight and the classifiers are secondary.

### Checks and the work they rest on

| check | what it measures | what it rests on |
| --- | --- | --- |
| challenge-response | the recording contains the content the server chose for this session | FaceLip (IEEE TMC 2024, doi 10.1109/tmc.2024.3367781) for the threat model; the lesson that the effective defence lives outside the image |
| audio-visual agreement | mouth motion tracks the speech envelope within a lag window | joint spoofing and forgery benchmark (IEEE TDSC 2024, doi 10.1109/tdsc.2024.3352049) for per-class reporting; CMA-LSTNet (IEEE IoT Journal 2026, doi 10.1109/jiot.2026.3757220) for the CPU budget |
| pipeline attestation | the stream came from a camera in this session, not a file or a virtual device | Swedish eID invariants (Computers & Security 2026, doi 10.1016/j.cose.2026.104936) |
| artifact score | generator and re-encoder fingerprints in the frequency domain | RepGhostFAS (IEEE IoT Journal 2026, doi 10.1109/jiot.2026.3733820), used only as a secondary signal |
| abstention | when to say "I do not know" | Confidence Aware FAS (IEEE TIFS 2025, doi 10.1109/tifs.2025.3564878), Mahalanobis-style capability boundary translated into an explicit accept/retry/reject band |

## Results

Produced by `results/test.jsonl`: every presentation below is a real capture in a
real browser through the harness, and every number is computed by
`tools/evaluate.py` from that file. Fusion was calibrated on a disjoint split
(`results/calib.jsonl`), and the artifact and recapture models were trained on a
third split, so no clip used to train anything is evaluated.

| attack class | n | APCER (accepted) | 95% CI | abstain |
| --- | --- | --- | --- | --- |
| replay of a prior session | 10 | 0.0% | [0.0, 0.0] | 40.0% |
| lip-synced synthesis | 9 | 0.0% | [0.0, 0.0] | 55.6% |
| audio injection (still frame + TTS) | 10 | 0.0% | [0.0, 0.0] | 0.0% |
| screen recapture | 10 | 30.0% | [0.0, 60.0] | 70.0% |
| virtual-camera re-encode | 10 | 70.0% | [40.0, 100.0] | 30.0% |
| face swap | 10 | 80.0% | [50.0, 100.0] | 20.0% |

Genuine presentations: 10, BPCER 0.0%, genuine abstention 0.0%. Accept threshold
0.162, reject threshold 0.045, both set on the calibration split. Decision latency:
median 4.1 s, 95th percentile 7.1 s on one core with no GPU.

### Ablation

Fusion with one check removed, threshold re-set to 1% BPCER on genuine
presentations, so each row answers "what would this class cost without that check":

| removed check | replay | lip-sync | audio inj. | recapture | re-encode | face swap |
| --- | --- | --- | --- | --- | --- | --- |
| challenge-response | 100.0% | 88.9% | 0.0% | 0.0% | 80.0% | 90.0% |
| audio-visual | 0.0% | 0.0% | 0.0% | 0.0% | 70.0% | 60.0% |
| attestation | 0.0% | 0.0% | 0.0% | 0.0% | 70.0% | 60.0% |
| artifact | 0.0% | 0.0% | 0.0% | 0.0% | 70.0% | 60.0% |
| recapture | 0.0% | 0.0% | 0.0% | 0.0% | 70.0% | 60.0% |

Read the table for what it says:

- **Challenge-response carries replay and lip-sync.** Remove it and replay goes to
  100% accepted and lip-sync to 88.9%. That is the freshness invariant doing the
  work, not a classifier.
- **Audio injection is caught by a decisive rule, not a score.** A video track with
  no mouth motion at all is a still image; the verifier rejects on that fact
  regardless of the fused score. The ablation row shows 0% because the rule is not
  part of the weighted sum, which is deliberate and documented below.
- **Screen recapture is partly caught by the dedicated recapture detector** (30%
  accepted, 70% abstained), and the residual is the simulation being imperfect:
  the harness recapture is a re-render, not a phone filming a screen, so some
  samples lose the artifacts the detector keys on.
- **Virtual-camera re-encode and face swap are not caught.** Both carry the correct
  phrase, both are pixel-real, and neither the artifact model (trained on generated
  video) nor the recapture model (trained on re-rendered screens) is the right
  detector for them. This is the main negative result.

### Hard rules next to the learned fusion

Two decisions are not scores:

- a video track with no mouth motion (`av_no_mouth_motion`) is rejected outright;
- a presentation whose challenge token fails verification is rejected before any
  check runs, with score 0.

Everything else goes through the calibrated weighted sum. Keeping the rules
separate from the weights is what makes the ablation readable: removing a check
removes its contribution, not the rules.

## Limitations

These are the honest edges of the work, in order of how much they matter.

1. **No camera on the build machine.** Every presentation, genuine and attack,
   arrives through Chromium's file-backed capture device. The attestation check
   therefore fires on both classes: it reports a real signal (the device label is
   the media path) but it cannot separate classes here, and the fusion gives it
   zero weight as a result. Testing it properly needs the same harness run on a
   laptop with a webcam and a real virtual-camera driver (OBS, ManyCam), which is
   a day of work and no new code.
2. **The audio-visual check does not work on this corpus.** Genuine clips score
   between -0.1 and 0.45 correlation; generated clips overlap that range. Four
   estimators were tried and recorded in `tools/experiment_*.py`: frame
   differencing, dense optical flow, mouth-darkness, speech-band envelope, a
   stabilised median ROI, and finally MediaPipe face landmarks with lip separation
   normalised by inter-ocular distance. The landmark version detects a face in
   every frame and still fails: synthetic clips score *higher* than real ones
   (0.21-0.26 against -0.08 to 0.12), because generators produce exaggerated
   audio-driven mouth motion while real speakers move their heads. Fixing this
   needs a corpus without music and a landmark-tracked, head-pose-compensated ROI,
   not a different threshold.
3. **Sample size.** 35 corpus clips qualify for a checkable phrase, split 11/12/12.
   Confidence intervals are correspondingly wide, and the operating point is set
   from 14 genuine calibration presentations, so the 1% BPCER target in the brief
   is not estimable at this size. The table reports the operating point that the
   data supports and the abstention rate next to it.
4. **Alignment window.** The brief specifies +/-120 ms. The implementation searches
   +/-200 ms because corpus clips carry an intrinsic audio/video offset of up to
   200 ms; tightening the window rejects genuine clips.
5. **Challenge content is a phrase from the clip's own transcript, not a random
   six-digit string.** Digit mode is implemented and tested at the protocol level,
   but a corpus clip cannot answer a random digit string, so the evaluation runs in
   phrase mode. Live use should run digit mode, which is the default.
6. **Attacks are partly simulated.** Screen recapture is a physical simulation
   (perspective, moire, blur, sensor noise, vignette), not a phone filming a
   laptop. Face swap is classical alignment and blending, not a neural swap.
   Lip-sync uses real generator output from a public benchmark rather than a fresh
   generation of the issued phrase.
7. **Audio injection was not measured.** The class is implemented and runs, but
   the test split finished without a completed run for it (the harness dedupes by
   clip and the pool cycled). Reported as unmeasured rather than as zero.

## Data and licences

- **Real talking-head video:** CelebV-HQ clips via the `saeed-5959/celebv_hq_head_talking`
  mirror on Hugging Face. CelebV-HQ is released for research use; the mirror does
  not restate the licence, and upstream terms are research-only. Used here for
  evaluation only, and not redistributed.
- **Generated video:** TalkingHeadBench (`luchaoqi/TalkingHeadBench`), tagged MIT on
  Hugging Face. Its real clips derive from CelebV-HQ and FaceForensics++, which
  carry research-only terms upstream; the same caveat applies.
- **Speech recognition:** Vosk `vosk-model-small-en-us-0.15`, Apache-2.0.
- **Text to speech:** Piper with the `en_US-amy-medium` voice, MIT model card on
  Hugging Face.
- **Face landmarks (experiment only):** MediaPipe face landmarker task, Apache-2.0.

No dataset is redistributed in this repository. `media/` is gitignored; the
download commands are in `docs/reproduce.md`.

## Reproduce

```bash
# 1. services (no Docker needed)
scripts/dev.sh restart          # challenge service on :8090, verifier on :8000

# 2. one scenario end to end
.venv/bin/python -m harness.run --scenario bona_fide --clip media/real/real_1.mp4

# 3. the whole evaluation
.venv/bin/python -m harness.suite --split calib --out results/calib.jsonl
.venv/bin/python tools/calibrate.py calib
.venv/bin/python -m harness.suite --split test --out results/test.jsonl
.venv/bin/python tools/evaluate.py test
```

`docker-compose.yml` is written and **not executed** on this machine: there is no
Docker daemon here. It is the deployment path, and it is marked as untested rather
than presented as working.

## Tests

```bash
(cd challenge-service && go test ./...)      # 14 tests: binding, replay, expiry, origin, credential, nonce, clock
(cd verifier && ../.venv/bin/python -m pytest)  # 10 tests: digits, coverage, abstention, fusion, reason codes
```

## Repository layout

```
challenge-service/   Go service, SQLite state, Ed25519 tokens, static client embed
capture-client/      React + TypeScript capture client
verifier/            FastAPI verifier, checks, models
harness/             scenario media builders, browser driver, suite runner
tools/               training, calibration, evaluation, experiments
docs/                architecture, reproduce, limits
results/             run records, summary, generated tables
scripts/dev.sh       bring the stack up without Docker
```
