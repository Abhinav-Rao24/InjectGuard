# Results (test-profile split)

Genuine presentations: 25. Attack presentations: 150.
Artifact check mode: profile=175.
Operating point: accept at 0.097, abstain below it down to 0.002.
BPCER 24.0%; genuine abstention 20.0%.

| attack class | n | APCER (accepted) | 95% CI | abstain | artifact confidence (median) |
| --- | --- | --- | --- | --- | --- |
| audio_injection | 25 | 0.0% | [0.0%, 0.0%] | 0.0% | 1.00 |
| face_swap | 25 | 76.0% | [60.0%, 92.0%] | 16.0% | 1.00 |
| lipsync_synthesis | 25 | 0.0% | [0.0%, 0.0%] | 88.0% | 1.00 |
| replay_prior_session | 25 | 0.0% | [0.0%, 0.0%] | 100.0% | 1.00 |
| screen_recapture | 25 | 12.0% | [0.0%, 24.0%] | 52.0% | 1.00 |
| virtual_camera_reencode | 25 | 92.0% | [80.0%, 100.0%] | 8.0% | 1.00 |

## Trade curve (threshold re-set on this split)

| BPCER target | accept threshold | pooled attack accept rate |
| --- | --- | --- |
| 5% | 0.017 | 30.0% |
| 10% | 0.023 | 30.0% |
| 20% | 0.060 | 30.0% |
| 40% | 0.176 | 30.0% |

Decision latency: median 4637 ms, p95 5691 ms.

## Ablation (fusion with one check removed, threshold re-set to 10% BPCER)

| removed check | audio_injection | face_swap | lipsync_synthesis | replay_prior_session | screen_recapture | virtual_camera_reencode |
| --- | --- | --- | --- | --- | --- | --- |
| challenge_response | 0.0% | 88.0% | 80.0% | 100.0% | 20.0% | 100.0% |
| av_agreement | 0.0% | 92.0% | 76.0% | 100.0% | 20.0% | 100.0% |
| attestation | 0.0% | 92.0% | 76.0% | 100.0% | 20.0% | 100.0% |
| artifact | 0.0% | 92.0% | 76.0% | 100.0% | 20.0% | 100.0% |
| recapture | 0.0% | 80.0% | 0.0% | 0.0% | 96.0% | 96.0% |
| boundary | 0.0% | 92.0% | 76.0% | 100.0% | 20.0% | 100.0% |
