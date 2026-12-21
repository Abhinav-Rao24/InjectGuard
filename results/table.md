# Results (test split)

Genuine presentations: 10. Attack presentations: 31.
Operating point: accept at 0.162, abstain below it down to 0.045.
BPCER 0.0%; genuine abstention 0.0%.

| attack class | n | APCER (accepted) | 95% CI | abstain |
| --- | --- | --- | --- | --- |
| face_swap | 6 | 100.0% | [100.0%, 100.0%] | 0.0% |
| lipsync_synthesis | 1 | 0.0% | [0.0%, 0.0%] | 0.0% |
| replay_prior_session | 10 | 0.0% | [0.0%, 0.0%] | 40.0% |
| screen_recapture | 10 | 30.0% | [0.0%, 60.0%] | 70.0% |
| virtual_camera_reencode | 4 | 75.0% | [25.0%, 100.0%] | 25.0% |

Decision latency: median 4203 ms, p95 5710 ms.

## Ablation (fusion with one check removed, threshold re-set to 1% BPCER)

| removed check | face_swap | lipsync_synthesis | replay_prior_session | screen_recapture | virtual_camera_reencode |
| --- | --- | --- | --- | --- | --- |
| challenge_response | 83.3% | 0.0% | 100.0% | 0.0% | 100.0% |
| av_agreement | 66.7% | 0.0% | 0.0% | 0.0% | 75.0% |
| attestation | 66.7% | 0.0% | 0.0% | 0.0% | 75.0% |
| artifact | 66.7% | 0.0% | 0.0% | 0.0% | 75.0% |
| recapture | 83.3% | 0.0% | 0.0% | 80.0% | 75.0% |
