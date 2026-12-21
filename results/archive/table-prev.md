# Results (test split)

Genuine presentations: 10. Attack presentations: 57.
Operating point: accept at 0.538, abstain below it down to 0.004.
BPCER 40.0%; genuine abstention 40.0%.

| attack class | n | APCER (accepted) | 95% CI | abstain |
| --- | --- | --- | --- | --- |
| audio_injection | 7 | 0.0% | [0.0%, 0.0%] | 0.0% |
| face_swap | 10 | 60.0% | [30.0%, 90.0%] | 40.0% |
| lipsync_synthesis | 10 | 0.0% | [0.0%, 0.0%] | 100.0% |
| replay_prior_session | 10 | 0.0% | [0.0%, 0.0%] | 100.0% |
| screen_recapture | 10 | 10.0% | [0.0%, 30.0%] | 30.0% |
| virtual_camera_reencode | 10 | 80.0% | [50.0%, 100.0%] | 20.0% |

Decision latency: median 6337 ms, p95 7822 ms.

## Ablation (fusion with one check removed, threshold re-set to 1% BPCER)

| removed check | audio_injection | face_swap | lipsync_synthesis | replay_prior_session | screen_recapture | virtual_camera_reencode |
| --- | --- | --- | --- | --- | --- | --- |
| challenge_response | 0.0% | 100.0% | 100.0% | 70.0% | 10.0% | 80.0% |
| av_agreement | 0.0% | 80.0% | 0.0% | 0.0% | 10.0% | 80.0% |
| attestation | 0.0% | 100.0% | 50.0% | 0.0% | 10.0% | 80.0% |
| artifact | 0.0% | 100.0% | 50.0% | 0.0% | 10.0% | 80.0% |
| recapture | 0.0% | 90.0% | 20.0% | 0.0% | 90.0% | 100.0% |
| boundary | 0.0% | 90.0% | 20.0% | 20.0% | 20.0% | 80.0% |
| compression | 0.0% | 100.0% | 50.0% | 0.0% | 10.0% | 80.0% |
