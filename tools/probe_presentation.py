"""Debug helper: present a challenge directly and print the service's answer."""
import sys
import time

import httpx

sys.path.insert(0, "/workspace/uidai-session-capture")
from harness.client import HarnessClient, ORIGIN  # noqa: E402

c = HarnessClient()
i = c.issue()
now = int(time.time() * 1000)
body = {
    "token": i.token,
    "origin": ORIGIN,
    "proof_signature": i.proof,
    "timestamps_ms": [now - 2000 + 40 * k for k in range(20)],
}
r = httpx.post(
    "http://127.0.0.1:8090/v1/presentation",
    json=body,
    headers={"X-Service-Token": "dev-verifier-token"},
    timeout=10,
)
print(r.status_code, r.text[:500])
