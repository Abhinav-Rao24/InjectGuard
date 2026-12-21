# Results (test split)

Genuine presentations: 13. Attack presentations: 42.
Operating point: accept at 0.175, abstain below it down to 0.061.
BPCER 15.4%; genuine abstention 15.4%.

| attack class | n | APCER (accepted) | 95% CI | abstain |
| --- | --- | --- | --- | --- |
| face_swap | 3 | 100.0% | [100.0%, 100.0%] | 0.0% |
| lipsync_synthesis | 1 | 0.0% | [0.0%, 0.0%] | 100.0% |
| replay_prior_session | 13 | 7.7% | [0.0%, 23.1%] | 53.8% |
| screen_recapture | 12 | 100.0% | [100.0%, 100.0%] | 0.0% |
| virtual_camera_reencode | 13 | 84.6% | [61.5%, 100.0%] | 15.4% |

Decision latency: median 3704 ms, p95 7309 ms.

## Ablation (fusion with one check removed, threshold re-set to 1% BPCER)

| removed check | face_swap | lipsync_synthesis | replay_prior_session | screen_recapture | virtual_camera_reencode |
| --- | --- | --- | --- | --- | --- |
| challenge_response | 100.0% | 100.0% | 7.7% | 100.0% | 100.0% |
| av_agreement | 100.0% | 100.0% | 7.7% | 100.0% | 100.0% |
| attestation | 100.0% | 100.0% | 7.7% | 100.0% | 100.0% |
| artifact | 100.0% | 0.0% | 0.0% | 100.0% | 92.3% |
