# Results (test split)

Genuine presentations: 10. Attack presentations: 59.
Operating point: accept at 0.162, abstain below it down to 0.045.
BPCER 0.0%; genuine abstention 0.0%.

| attack class | n | APCER (accepted) | 95% CI | abstain |
| --- | --- | --- | --- | --- |
| audio_injection | 10 | 0.0% | [0.0%, 0.0%] | 0.0% |
| face_swap | 10 | 80.0% | [50.0%, 100.0%] | 20.0% |
| lipsync_synthesis | 9 | 0.0% | [0.0%, 0.0%] | 55.6% |
| replay_prior_session | 10 | 0.0% | [0.0%, 0.0%] | 40.0% |
| screen_recapture | 10 | 30.0% | [0.0%, 60.0%] | 70.0% |
| virtual_camera_reencode | 10 | 70.0% | [40.0%, 100.0%] | 30.0% |

Decision latency: median 4075 ms, p95 7051 ms.

## Ablation (fusion with one check removed, threshold re-set to 1% BPCER)

| removed check | audio_injection | face_swap | lipsync_synthesis | replay_prior_session | screen_recapture | virtual_camera_reencode |
| --- | --- | --- | --- | --- | --- | --- |
| challenge_response | 0.0% | 90.0% | 88.9% | 100.0% | 0.0% | 80.0% |
| av_agreement | 0.0% | 60.0% | 0.0% | 0.0% | 0.0% | 70.0% |
| attestation | 0.0% | 60.0% | 0.0% | 0.0% | 0.0% | 70.0% |
| artifact | 0.0% | 60.0% | 0.0% | 0.0% | 0.0% | 70.0% |
| recapture | 0.0% | 70.0% | 0.0% | 0.0% | 80.0% | 70.0% |
