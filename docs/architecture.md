# Architecture

## Components

```mermaid
flowchart LR
  subgraph Browser["Capture client (React + TypeScript)"]
    A1[WebCrypto P-256 credential]
    A2[getUserMedia capture]
    A3[Loopback RTCPeerConnection<br/>DTLS fingerprint, RTP counters]
    A4[requestVideoFrameCallback<br/>frame clock]
    A5[MediaRecorder<br/>one audio+video stream]
  end

  subgraph Go["Challenge service (Go)"]
    C1[POST /v1/session<br/>register credential]
    C2[POST /v1/challenge<br/>sign nonce + content + origin + cred + TTL]
    C3[POST /v1/presentation<br/>verify, then consume once]
    C4[(SQLite<br/>sessions, challenges, audit)]
  end

  subgraph Py["Verifier (FastAPI)"]
    V0[present token]
    V1[challenge-response<br/>Vosk]
    V2[audio-visual agreement<br/>optical flow vs envelope]
    V3[pipeline attestation<br/>labels, clock, DTLS, RTP]
    V4[artifact score<br/>frequency-domain model]
    V5[fusion + abstain band]
  end

  A1 --> C1
  C1 --> C2
  C2 --> A2
  A2 --> A3
  A2 --> A4
  A3 --> A5
  A4 --> A5
  A5 -->|media + metadata + token| V0
  V0 --> C3
  C3 --> C4
  V0 --> V1
  V0 --> V2
  V0 --> V3
  V0 --> V4
  V1 --> V5
  V2 --> V5
  V3 --> V5
  V4 --> V5
  V5 -->|accept / retry / reject + reason codes| C4
```

## Why the challenge is the load-bearing part

The verifier cannot see the camera. Everything it knows about the capture arrives
as metadata the client reports, and metadata is cheap to forge. What an attacker
cannot forge is a signature over content the server chose *after* the recording
would have had to start. That is the freshness invariant: the challenge is issued
before capture, bound to the session, the origin, the device credential and a
128-bit nonce, and consumed exactly once.

Single use is enforced by an atomic `UPDATE ... WHERE consumed_ms = 0`, so two
simultaneous presentations cannot both win; the loser gets `challenge_already_consumed`.
The frame clock must be monotonic and inside the challenge window, which rejects a
stream that was assembled before the challenge existed.

## Decision path

```
presentation ok?  --no--> reject (presentation_rejected), score 0
      |
     yes
      v
challenge_response  -> log-odds
av_agreement        -> log-odds   --> logistic fusion (non-negative weights,
attestation         -> log-odds       calibrated on a disjoint split)
artifact            -> log-odds
      |
      v
score >= t_accept  -> accept
t_reject <= score < t_accept -> retry (abstain)
score < t_reject   -> reject
```

Reason codes are emitted per check, so a rejection can be explained to a reviewer
without re-running anything: `challenge_response_failed`, `av_no_mouth_motion`,
`att_virtual_video_device`, `artifact_high`, and so on.

## Harness

```
harness/media.py   builds each attack class as Y4M video + WAV audio
harness/browser.js launches Chromium with --use-file-for-fake-video-capture
                   and --use-file-for-fake-audio-capture
harness/run.py     pre-issues a challenge (the device file must be chosen before
                   launch), then drives one capture and collects the verdict
harness/suite.py   runs a split, one JSONL line per presentation, resumable
```

The browser path is the same for a genuine user and an attacker: a real
`getUserMedia` capture, a real loopback peer connection, a real `MediaRecorder`
stream. The only thing the harness does differently is choose the media before the
browser starts, because a file-backed capture device cannot be swapped mid-session.
