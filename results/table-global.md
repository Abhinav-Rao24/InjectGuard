# Results (test split)

Genuine presentations: 25. Attack presentations: 150.
Artifact check mode: none=175.
Operating point: accept at 0.108, abstain below it down to 0.007.
BPCER 8.0%; genuine abstention 8.0%.

| attack class | n | APCER (accepted) | 95% CI | abstain | artifact confidence (median) |
| --- | --- | --- | --- | --- | --- |
| audio_injection | 25 | 0.0% | [0.0%, 0.0%] | 0.0% | 1.00 |
| face_swap | 25 | 92.0% | [80.0%, 100.0%] | 8.0% | 1.00 |
| lipsync_synthesis | 25 | 4.0% | [0.0%, 12.0%] | 80.0% | 1.00 |
| replay_prior_session | 25 | 0.0% | [0.0%, 0.0%] | 100.0% | 1.00 |
| screen_recapture | 25 | 8.0% | [0.0%, 20.0%] | 72.0% | 1.00 |
| virtual_camera_reencode | 25 | 92.0% | [80.0%, 100.0%] | 4.0% | 1.00 |

## Trade curve (threshold re-set on this split)

| BPCER target | accept threshold | pooled attack accept rate |
| --- | --- | --- |
| 5% | 0.113 | 32.7% |
| 10% | 0.138 | 32.7% |
| 20% | 0.152 | 32.7% |
| 40% | 0.184 | 32.7% |

Decision latency: median 4498 ms, p95 5682 ms.

## Ablation (fusion with one check removed, threshold re-set to 10% BPCER)

| removed check | audio_injection | face_swap | lipsync_synthesis | replay_prior_session | screen_recapture | virtual_camera_reencode |
| --- | --- | --- | --- | --- | --- | --- |
| challenge_response | 0.0% | 88.0% | 20.0% | 0.0% | 4.0% | 68.0% |
| av_agreement | 0.0% | 92.0% | 0.0% | 0.0% | 8.0% | 84.0% |
| attestation | 0.0% | 92.0% | 0.0% | 0.0% | 8.0% | 84.0% |
| artifact | 0.0% | 88.0% | 0.0% | 0.0% | 8.0% | 80.0% |
| recapture | 0.0% | 96.0% | 0.0% | 0.0% | 92.0% | 80.0% |
| boundary | 0.0% | 84.0% | 0.0% | 0.0% | 4.0% | 84.0% |
