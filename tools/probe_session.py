import json
import urllib.request

body = json.dumps({
    "credential_pubkey": "MFkwEwYHKoZIzj0CAQYIKoZIzj0DAQcDQgAE",
    "client_time_ms": 0,
}).encode()
req = urllib.request.Request(
    "http://127.0.0.1:8090/v1/session",
    data=body,
    headers={"Content-Type": "application/json", "Origin": "http://127.0.0.1:8090"},
    method="POST",
)
try:
    with urllib.request.urlopen(req, timeout=10) as r:
        print(r.status, r.read()[:300])
except Exception as exc:
    print("ERR", type(exc).__name__, exc)
    try:
        print(exc.read()[:300])
    except Exception:
        pass
