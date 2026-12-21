# Results (calib split)

Genuine presentations: 25. Attack presentations: 150.
Operating point: accept at 0.108, abstain below it down to 0.007.
BPCER 4.0%; genuine abstention 4.0%.

| attack class | n | APCER (accepted) | 95% CI | abstain |
| --- | --- | --- | --- | --- |
| audio_injection | 25 | 0.0% | [0.0%, 0.0%] | 0.0% |
| face_swap | 25 | 76.0% | [56.0%, 92.0%] | 24.0% |
| lipsync_synthesis | 25 | 4.0% | [0.0%, 12.0%] | 80.0% |
| replay_prior_session | 25 | 0.0% | [0.0%, 0.0%] | 100.0% |
| screen_recapture | 25 | 12.0% | [0.0%, 24.0%] | 44.0% |
| virtual_camera_reencode | 25 | 80.0% | [64.0%, 96.0%] | 16.0% |

## Trade curve (threshold re-set on this split)

| BPCER target | accept threshold | pooled attack accept rate |
| --- | --- | --- |
| 5% | 0.146 | 26.0% |
| 10% | 0.157 | 23.3% |
| 20% | 0.172 | 21.3% |
| 40% | 0.194 | 17.3% |

Decision latency: median 4659 ms, p95 6488 ms.

## Ablation (fusion with one check removed, threshold re-set to 10% BPCER)

| removed check | audio_injection | face_swap | lipsync_synthesis | replay_prior_session | screen_recapture | virtual_camera_reencode |
| --- | --- | --- | --- | --- | --- | --- |
| challenge_response | 0.0% | 60.0% | 32.0% | 4.0% | 8.0% | 68.0% |
| av_agreement | 0.0% | 60.0% | 0.0% | 0.0% | 12.0% | 68.0% |
| attestation | 0.0% | 60.0% | 0.0% | 0.0% | 12.0% | 68.0% |
| artifact | 0.0% | 60.0% | 0.0% | 0.0% | 12.0% | 68.0% |
| recapture | 0.0% | 72.0% | 0.0% | 0.0% | 84.0% | 72.0% |
| boundary | 0.0% | 52.0% | 0.0% | 0.0% | 8.0% | 64.0% |
