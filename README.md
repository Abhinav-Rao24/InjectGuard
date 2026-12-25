# InjectGuard: Session-Bound Capture Against Injected Video

Remote face verification has a structural weakness that no image classifier fixes:
the verifier never sees the camera. It sees a stream of pixels that a browser
handed it, and a stream can come from a file, a virtual device, a re-filmed screen
or a generator. The 2024-2026 literature on presentation-attack detection is
mostly aimed at physical spoofs and image forgeries, while the attack that is
cheap in 2026 is neither: it is a clean, correctly encoded video that never
touched a sensor.

InjectGuard treats the capture pipeline as the thing to defend. A server issues a
single-use challenge bound to the session, the origin and a device credential; the
user answers it out loud; and the verifier decides from six independent signals
whether what arrived is a live person answering this challenge right now. When the
evidence is thin it abstains and asks for a retry, because a confident wrong
accept is the failure that becomes a fraud case.

The repository is at [github.com/Abhinav-Rao24/InjectGuard](https://github.com/Abhinav-Rao24/InjectGuard).

Everything in this repository was built and run on one core of a laptop-class
machine with no GPU and no camera. The numbers below come from those runs; the
commands that produced them are in the README and the harness is one command.

## What is here

| component | language | role |
| --- | --- | --- |
| `challenge-service/` | Go | issues Ed25519-signed, single-use challenges bound to session, origin, nonce and device credential; enforces TTL, frame-clock chain and replay rejection; writes the decision audit log |
| `capture-client/` | TypeScript, React | WebCrypto device credential, `getUserMedia`, a real loopback `RTCPeerConnection` for DTLS and RTP evidence, frame-timing capture, one synchronised audio-video recording |
| `verifier/` | Python, FastAPI | six scored checks plus one diagnostic, calibrated fusion, abstain band, reason codes |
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
| artifact score | generator and re-encoder fingerprints in the frequency domain, measured against a per-device calibration profile when one is loaded | RepGhostFAS (IEEE IoT Journal 2026, doi 10.1109/jiot.2026.3733820), used only as a secondary signal |
| abstention | when to say "I do not know" | Confidence Aware FAS (IEEE TIFS 2025, doi 10.1109/tifs.2025.3564878), Mahalanobis-style capability boundary translated into an explicit accept/retry/reject band |
| screen-recapture detection | the frame carries the marks of a screen filmed by a camera: moire, bezel edge, rolling-shutter banding | joint spoofing and forgery benchmark (IEEE TDSC 2024, doi 10.1109/tdsc.2024.3352049) for the presentation-attack taxonomy |
| face-boundary consistency | the region where a swapped face is blended into the head leaves a seam, a blur ring, or a colour step | RepGhostFAS (IEEE IoT Journal 2026, doi 10.1109/jiot.2026.3733820) for the frequency-domain seam evidence |

## Results

Every row below is a real capture in a real browser through the harness, scored by
`tools/evaluate.py` from `results/test.jsonl`. Fusion was calibrated on a disjoint
split of 25 genuine and 150 attack presentations; the artifact, recapture and
boundary models were trained on a third split. No clip used to train anything is
evaluated.

| attack class | n | APCER (accepted) | 95% CI | abstain |
| --- | --- | --- | --- | --- |
| replay of a prior session | 25 | 0.0% | [0.0, 0.0] | 100.0% |
| lip-synced synthesis | 25 | 4.0% | [0.0, 12.0] | 80.0% |
| audio injection (still frame + TTS) | 25 | 0.0% | [0.0, 0.0] | 0.0% |
| screen recapture | 25 | 8.0% | [0.0, 20.0] | 72.0% |
| face swap | 25 | 92.0% | [80.0, 100.0] | 8.0% |
| virtual-camera re-encode | 25 | 92.0% | [80.0, 100.0] | 4.0% |

Genuine presentations: 25. **BPCER 8.0%**, genuine abstention 8.0%. Operating
point: accept at 0.108, reject below 0.007. Decision latency: median 4498 ms,
95th percentile 5682 ms on one core with no GPU.

Read the two halves of that table together. The session-bound checks do their job:
replay never gets in, lip-sync is accepted 4% of the time and abstains 80% of the
time, audio injection is rejected outright, screen recapture is accepted 8% of the
time. The two classes that defeat the system are the ones with no session and no
camera in them at all: a face swapped onto a real recording is accepted 92% of the
time, and a virtual camera replaying a re-encoded file is accepted 92% of the time.

That is a change from the previous run, where face swap sat at 60% and re-encode at
80%, and the reason is the operating point, not a regression in the checks. The
previous threshold was the 10th percentile of a 20-presentation calibration sample
and landed at 0.538; the threshold now comes from repeated resplits at a stated
BPCER target and lands at 0.108. Lowering the bar that far lets the hard classes
through. Both numbers are honest; they are different points on one curve, and the
curve is below.

### Trade curve

The operating point is a policy decision, so here is what the alternatives cost.
Each row re-sets the accept threshold to a stated BPCER target on this split's
genuine presentations and reads the pooled attack accept rate at that threshold
(`results/summary.json`, `trade_curve`):

| BPCER target | accept threshold | pooled attack accept rate |
| --- | --- | --- |
| 5% | 0.113 | 32.0% |
| 10% | 0.138 | 30.0% |
| 20% | 0.152 | 24.7% |
| 40% | 0.184 | 18.7% |

The trade is shallow on the attack side and steep on the genuine side: moving from
a 5% to a 40% BPCER target buys 13 points of pooled APCER and costs 35 points of
genuine acceptance. That asymmetry is the finding. The fused score separates
replay, lip-sync and recapture cleanly, and does not separate face swap or
re-encode at any threshold in this range, so raising the bar mostly turns away real
people.

### How the operating point is chosen

The accept threshold is not a percentile of one small calibration sample. The
calibration split is resplit into five folds forty times; in each resplit every
presentation is scored by a model fitted without it, and the threshold that meets
the stated BPCER target is read off those pooled held-out scores. The threshold
stored in the model is the smallest across resplits, so the target holds in the
worst resplit rather than on average. `tools/calibrate.py` prints the spread and
writes it into `verifier/models/fusion.json`.

Measured on the calibration split: the threshold spread across resplits is
0.108 / 0.149 / 0.162 (minimum / median / maximum, standard deviation 0.011), the
cross-validated BPCER is 5.2% on average and 12% in the worst resplit, and the
cross-validated pooled APCER at the chosen threshold is 43.8% on average. The
chosen threshold is the minimum of that spread, and on the held-out test split it
delivers the 8.0% BPCER in the table above.

Two things about this are worth stating plainly:

- **The target is 10% BPCER, not the 1% in the brief.** At 25 genuine calibration
  presentations, a 1% target sits at the single lowest score in the split and moves
  by tens of percent with any resplit. 10% is the tightest target this sample
  supports; the achieved BPCER is reported above, and the spread shows how far the
  threshold itself travels.
- **The error rate is read on pooled held-out scores, not per fold.** Five held-out
  genuine presentations per fold can only produce BPCER values of 0, 20 or 40
  percent, so a 10% per-fold target is not expressible at that granularity.

### Per-device calibration, illumination and confidence

A single artifact model trained on a public corpus answers the wrong question for a
deployment: "does this look like the average fake in that corpus" rather than "does
this look like this camera, in this room, behaving as it usually does". Three layers
fix that, and they are separate so each can be measured and dropped.

**1. A calibration profile per device and lighting condition.** `tools/build_profile.py`
takes a handful of genuine captures from one device and writes a profile the verifier
loads:

```bash
.venv/bin/python tools/build_profile.py --split train \
  --out verifier/models/device_profile.json \
  --device "chromium file-backed capture device" --lighting "indoor, single source"
DEVICE_PROFILE=$PWD/verifier/models/device_profile.json scripts/dev.sh restart
```

The profile records the device's feature baseline, its noise floor (robust spread,
1.4826 x median absolute deviation, with a floor so a suspiciously tight baseline
cannot make every later capture look fake), the reference distance between a genuine
capture and a profile built without it (leave-one-out, so it is measured rather than
assumed), and its provenance: the clips and their hashes, the command, the commit, the
split and the timestamp. A profile is data about a device, and it travels with the
evidence for itself.

**2. Illumination normalisation before the score.** Frames are grey-world
white-balanced, contrast-equalised, and rescaled to the profile's reference luma
before any feature is computed, so a colour cast and a dim room stop reading as
compression artefacts. The score is then the distance from the profile in noise-floor
units, read against the reference distance: a genuine capture has to sit well outside
its own device's normal range before the artifact cue starts calling it fake.

**3. Confidence-weighted fusion.** The artifact check reports a confidence built from
how many frames it saw and whether they agreed with each other, which is what a change
of light or a partly synthetic stream looks like from the inside. Fusion multiplies
each check's weight by its confidence, so a measurement the check does not trust
cannot decide the outcome. If a rejection would rest on a low-confidence artifact cue,
the decision becomes a retry with the reason code `artifact_low_confidence` instead of
turning the person away, provided the other cues would have cleared the reject band.

None of this is free: the profile path costs a few milliseconds per capture and one
extra file to ship. It is on when `DEVICE_PROFILE` points at a profile and off when it
does not, and the verdict says which mode scored the artifact check (`artifact.mode`,
`artifact.profile_id`).

### What the profile is worth

Measured, not asserted: the same test split, captured twice, once with the profile
loaded and once without. Both runs are in the repository (`results/test.jsonl`,
`results/test-profile.jsonl`), 25 presentations per class each.

Decisions:

| | without profile | with profile |
| --- | --- | --- |
| BPCER | **8.0%** | 24.0% |
| genuine abstention | 8.0% | 20.0% |
| replay accepted | 0.0% | 0.0% |
| lip-synced synthesis accepted | 4.0% | 0.0% |
| audio injection accepted | 0.0% | 0.0% |
| screen recapture accepted | 8.0% | 12.0% |
| face swap accepted | 92.0% | 76.0% |
| virtual-camera re-encode accepted | 92.0% | 92.0% |

The artifact cue on its own, as AUC against the genuine presentations of the same
split (0.5 is a coin flip; `tools/artifact_cue_report.py`):

| attack class | AUC without profile | AUC with profile |
| --- | --- | --- |
| replay of a prior session | 0.960 | 0.161 |
| lip-synced synthesis | 0.766 | 0.326 |
| audio injection | 0.478 | 0.638 |
| screen recapture | 0.194 | 0.610 |
| face swap | 0.368 | 0.448 |
| virtual-camera re-encode | 0.421 | 0.525 |

**It does not help, and it is off by default.** Three things say so.

1. The cue loses the separation it had. Replay drops from 0.960 to 0.161 and
   lip-sync from 0.766 to 0.326. The reason is the normalisation: the evidence those
   attacks leave is recompression structure and generator fingerprints, and grey-world
   balancing plus CLAHE is exactly the processing that removes them. Distance from a
   device baseline also answers a different question from the one that matters. It
   measures "is this unlike this device", and a replay of this device's own recording
   is not unlike it at all.
2. The fused model gives the cue zero weight when it is refitted on the profile
   condition, so no decision depends on it. The face-swap improvement in the table
   above (92% to 76%) therefore cannot be credited to the profile: it comes from
   re-fitting the other checks and moving the operating point on a different score
   distribution, which is calibration movement, not new information.
3. What the layer costs is real and what it buys is not. Genuine rejection goes from
   8% to 24% and genuine abstention from 8% to 20%.

The confidence-weighted fusion is a separate question and is also inert here. The
mechanism works and is covered by tests: a check's weight is multiplied by its
confidence, and a rejection that would rest on a low-confidence artifact cue becomes
a retry with reason `artifact_low_confidence`. On this corpus the artifact cue either
reports full confidence (global model) or carries zero weight (profile model), so the
rule changes no decision. It is kept because it is the right shape for real captures:
with a webcam on a real device, the artifact cue will be measured against an actual
baseline, its confidence will vary with light and motion, and a rule that stops a
weak measurement from deciding is worth having before that data exists.

What would make the profile useful is a corpus of real captures from the device it is
built for, which is what the webcam recordings are for: the machinery, the tests and
the provenance format are in place, and `DEVICE_PROFILE` turns it on when there is
something real to point it at.

### Ablation

Fusion with one check removed, threshold re-set to 10% BPCER on genuine
presentations:

| removed check | replay of a prior session | lip-synced synthesis | audio injection | screen recapture | virtual-camera re-encode | face swap |
| --- | --- | --- | --- | --- | --- | --- |
| challenge_response | 0.0% | 20.0% | 0.0% | 4.0% | 68.0% | 88.0% |
| av_agreement | 0.0% | 0.0% | 0.0% | 8.0% | 84.0% | 88.0% |
| attestation | 0.0% | 0.0% | 0.0% | 8.0% | 84.0% | 88.0% |
| artifact | 0.0% | 0.0% | 0.0% | 8.0% | 80.0% | 88.0% |
| recapture | 0.0% | 0.0% | 0.0% | 92.0% | 80.0% | 96.0% |
| boundary | 0.0% | 0.0% | 0.0% | 4.0% | 84.0% | 84.0% |

Reading it:

- **Challenge-response carries lip-sync.** Remove it and lip-synced synthesis goes
  from 4% to 20% accepted. Replay stays at zero in every row because the replay
  attack reuses an expired token, which the service rejects before any check runs.
- **Screen recapture is caught by the dedicated detector.** Remove it and the class
  goes from 8% to 92% accepted. This is the clearest single-check result in the
  table.
- **Audio injection is caught by a decisive rule**, not a weight: a video track with
  no mouth motion is a still image and is rejected outright, so it stays at 0% in
  every ablation row.
- **The boundary check does not earn its place at this operating point.** Removing
  it makes face swap slightly easier to catch (84% accepted against 92%) and
  re-encode slightly harder (84% against 92%). At 25 presentations per class those
  differences sit inside the confidence interval, which is the honest way to say
  it: on this data the check is not doing measurable work. It is kept because it is
  the only check aimed at the swap seam at all, and dropping it should be decided on
  more data, not less.
- **Face swap and virtual-camera re-encode are the open classes.** No combination of
  the six checks separates them from genuine presentations at a threshold that also
  accepts real people, and the limitations list says why.

### Passive artifact model, pooled versus leave-one-generator-out

Trained on real clips plus generated clips from three generators. The held-out
columns train on the other two generators only, so they answer "does it catch a
generator it has never seen":

| model | false positive on genuine | LivePortrait | Hallo2 | AniPortraitAudio |
| --- | --- | --- | --- | --- |
| pooled (all three) | 16.7% | 85.7% | 100.0% | 100.0% |
| without LivePortrait | 16.7% | 85.7% | - | - |
| without Hallo2 | 16.7% | - | 100.0% | - |
| without AniPortraitAudio | 16.7% | - | - | 64.3% |

The model generalises to an unseen generator at 64-100% detection with a 16.7%
false-positive rate on genuine clips. It is a real signal, not a memorised pipeline,
and the false-positive rate is high enough that it cannot stand alone.

### Hard rules next to the learned fusion

Two decisions are not scores:

- a video track with no mouth motion (`av_no_mouth_motion`) is rejected outright;
- a presentation whose challenge token fails verification is rejected before any
  check runs, with score 0.

### The check that was dropped

Compression history is still computed and still returned in the verdict, marked
`diagnostic: true`, but it carries no weight in the fused score. On the calibration
split its score distributions for re-encoded captures and genuine captures overlap
completely, so a weight fitted on it was fitting noise: it had already gone to zero
in the previous run, and this run removes it from the model rather than carrying a
check that pretends to work.

The class it was aimed at stays open, and the reason is structural. A virtual camera
can be configured to match the encoder profile of a real one, and a re-encode can be
done at the quality a webcam produces. There is no bitstream property that
distinguishes "encoded once by a camera" from "encoded once by ffmpeg to look like a
camera" that does not also appear in some genuine capture. The signal is weak by
construction, so the honest answer is to report the class as undetected and say what
would actually catch it: attestation from a device that cannot be emulated, which
needs a real camera and a real driver to test.

## Limitations

These are the honest edges of the work, in order of how much they matter.

1. **Face swap and virtual-camera re-encode are not detected at this operating
   point.** They are accepted 92% of the time each. The threshold that would catch
   them turns away 40% of real people, which is not a trade a national system can
   make. Face swap here is the classical alignment-and-blend attack, so a neural
   swap would be harder still; re-encode is undetectable by construction without
   device attestation, as "The check that was dropped" explains. These two classes
   are the reason this is a research prototype and not a deployed verifier.
2. **The calibration profile was built from corpus clips, not from a real device.**
   It was built from 12 genuine clips of the same corpus, captured through the same
   file-backed device as everything else, so it describes that pipeline and not a
   phone. The measurement in "What the profile is worth" therefore answers "does
   per-device calibration help on this corpus", and the answer is no. It does not
   answer what a profile built from real webcam captures of one device would do,
   which is the experiment the webcam recordings make possible.
3. **No camera on the build machine.** Every presentation, genuine and attack,
   arrives through Chromium's file-backed capture device. The attestation check
   therefore fires on both classes: it reports a real signal (the device label is
   the media path) but it cannot separate classes here, and the fusion gives it
   zero weight as a result. Testing it properly needs the same harness run on a
   laptop with a webcam and a real virtual-camera driver (OBS, ManyCam), which is
   a day of work and no new code.
4. **The audio-visual check does not work on this corpus.** Genuine clips score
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
5. **Sample size.** 74 corpus clips qualify for a checkable phrase, split 24/25/25.
   Confidence intervals are correspondingly wide. The operating point is built to a
   10% BPCER target, not the 1% figure the brief quotes, because with 25 genuine
   calibration presentations a 1% target puts the threshold at the single lowest
   score in the split and it moves with every resplit. Reaching 1% honestly needs
   roughly an order of magnitude more genuine presentations, which at this corpus
   size means more subjects rather than more clips from the same subjects.
6. **Alignment window.** The brief specifies +/-120 ms. The implementation searches
   +/-200 ms because corpus clips carry an intrinsic audio/video offset of up to
   200 ms; tightening the window rejects genuine clips.
7. **Challenge content is a phrase from the clip's own transcript, not a random
   six-digit string.** Digit mode is implemented and tested at the protocol level,
   but a corpus clip cannot answer a random digit string, so the evaluation runs in
   phrase mode. Live use should run digit mode, which is the default.
8. **Attacks are partly simulated.** Screen recapture is a physical simulation
   (perspective, moire, blur, sensor noise, vignette), not a phone filming a
   laptop. Face swap is classical alignment and blending, not a neural swap.
   Lip-sync uses real generator output from a public benchmark rather than a fresh
   generation of the issued phrase.
9. **Audio injection is a still image plus synthetic speech.** The class is
   caught by the no-mouth-motion rule, which means it is caught by the construction
   of the attack, not by a learned signal. A better attack would animate the mouth
   from the injected audio; the corpus has no such sample, so the class is reported
   with that limit attached.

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

## Deploy

The whole deployment is one file, `render.yaml`, and one action:

**Render dashboard -> New -> Blueprint -> pick this repository -> Apply.**

Render reads `render.yaml`, builds both images, publishes the static client, and
generates the shared service token. Nothing is typed in by hand and nothing needs
a local Docker daemon.

It creates three services:

| service | what it is | URL |
| --- | --- | --- |
| `injectguard-challenge` | Go challenge service; also serves the capture client at its own origin | `https://injectguard-challenge.onrender.com` |
| `injectguard-verifier` | FastAPI verifier with the Vosk model and the four JSON models baked in | `https://injectguard-verifier.onrender.com` |
| `injectguard-client` | static build of the client, for hosting it separately | `https://injectguard-client.onrender.com` |

Open the challenge service URL and the whole flow works: it serves the client, the
client learns the verifier's address from `/config.js` at load time, and the two
services authenticate to each other with the generated token. The static client is
redundant for that path; it exists for hosting the UI on its own domain, or on
GitHub Pages.

These three services run on Render's free tier, so they sleep when nobody is using
them. The first request after a quiet period can take up to a minute and may return
a 503 while the instance wakes. Reload and it comes up. Nothing is broken; that is
the free tier.

### Environment variables

Only one value is a secret. Everything else is a URL or a tuning knob.

`injectguard-challenge`

| variable | value | secret | who sets it |
| --- | --- | --- | --- |
| `VERIFIER_TOKEN` | random | **yes** | Render generates it; the verifier reads it from here |
| `VERIFIER_BASE` | `https://injectguard-verifier.onrender.com` | no | blueprint |
| `ORIGIN_ALLOWLIST` | the challenge and client URLs, comma separated | no | blueprint |
| `STATE_DIR` | `/app/state` | no | blueprint |
| `CHALLENGE_MODE` | `digits` | no | blueprint |
| `CHALLENGE_TTL_SECONDS` | `60` | no | blueprint |
| `LISTEN_ADDR` | `:8090` | no | blueprint |

`injectguard-verifier`

| variable | value | secret | who sets it |
| --- | --- | --- | --- |
| `VERIFIER_TOKEN` | same value as above | **yes** | blueprint, `fromService` reference |
| `CHALLENGE_BASE` | `https://injectguard-challenge.onrender.com` | no | blueprint |
| `ALLOWED_ORIGINS` | the challenge and client URLs | no | blueprint |
| `VOSK_MODEL_PATH` | `/models/vosk-model-small-en-us-0.15` | no | image |
| `DEVICE_PROFILE` | `/models/device_profile.json`, or empty to use the global artifact model | no | blueprint |
| `ARTIFACT_MODEL`, `FUSION_MODEL`, `RECAPTURE_MODEL`, `BOUNDARY_MODEL`, `COMPRESSION_MODEL` | `/models/*.json` | no | image |

`injectguard-client` (static)

| variable | value | secret | who sets it |
| --- | --- | --- | --- |
| `VITE_CHALLENGE_BASE` | `https://injectguard-challenge.onrender.com` | no | blueprint |
| `VITE_VERIFIER_BASE` | `https://injectguard-verifier.onrender.com` | no | blueprint |

If you rename a service in `render.yaml`, the two `*.onrender.com` URLs above have
to be edited to match; Render does not substitute service names into values.

### What it costs

Prices from render.com/pricing, checked while writing this.

| setup | monthly |
| --- | --- |
| everything on the free plan (`plan: free` on the verifier) | **$0** |
| as shipped: challenge free, verifier 0.5 CPU / 512 MB | **$7** |
| challenge and verifier both on 1 CPU / 2 GB | **$32** |
| optional persistent disk for the challenge service | +$0.25 per GB |

The free plan is genuinely enough for the client and the challenge service: the Go
service uses about 20 MB and answers in milliseconds. It is a compromise for the
verifier. The verifier peaks at about 250 MB resident, which fits in 512 MB, but the
free plan gives it 0.1 CPU, and decoding a five-second video plus running the checks
takes about 4.5 s on a full core, so on the free plan expect roughly a minute per
verification. That is why the blueprint ships the verifier on the $7 plan and says
so in a comment: set `plan: free` on it to spend nothing and accept the wait.

Two free-plan behaviours to know before demoing: a free web service spins down
after 15 minutes without traffic and takes about a minute to come back, and its
filesystem is ephemeral, so the challenge service's SQLite state and signing key
are regenerated on every restart. Sessions and challenges live for 60 seconds
anyway, so the effect is that a ceremony started after a cold spell may need one
retry. A paid service with a 1 GB disk at `/app/state` removes that.

### GitHub Pages

The client can go on GitHub Pages with **no credentials and no secrets**: it is a
static build, and its only two settings are public URLs. What it needs is the
repository in your GitHub account and the workflow file added once through the web
UI (Add file -> Create new file -> `.github/workflows/pages.yml`, paste the block in
`docs/deploy.md`), because GitHub refuses to accept a workflow file pushed with a
token that lacks Workflows write. That is your account action, not a credential the
site needs.

## Reproduce

```bash
# 1. services (no Docker needed; the Go binary is built from source)
(cd challenge-service && go build -o ../bin/challenge-service .)
scripts/dev.sh restart          # challenge service on :8090, verifier on :8000

# 2. one scenario end to end
.venv/bin/python -m harness.run --scenario bona_fide --clip media/real/real_1.mp4

# 3. the whole evaluation, 25 presentations per class in each split
.venv/bin/python -m harness.suite --split calib --target-per-class 25 --out results/calib.jsonl
.venv/bin/python tools/calibrate.py calib
.venv/bin/python -m harness.suite --split test --target-per-class 25 --out results/test.jsonl
.venv/bin/python tools/evaluate.py test
```

`scripts/run-splits.sh` runs step 3 in the right order and loops the suite until
every class reaches its target, which is how the numbers in this README were
produced: on one core, a suite run is about 20 seconds per presentation.

`docker-compose.yml` is written and **not executed** on this machine: there is no
Docker daemon here. It is the deployment path, and it is marked as untested rather
than presented as working.

## Tests

```bash
(cd challenge-service && go test ./...)      # 14 tests: binding, replay, expiry, origin, credential, nonce, clock
(cd verifier && ../.venv/bin/python -m pytest)  # 23 tests: digits, coverage, abstention, fusion, reason codes, operating-point selection, profile and confidence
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
