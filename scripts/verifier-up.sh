#!/usr/bin/env bash
# Start just the verifier, detached, and wait for its health check.
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
export VERIFIER_TOKEN="${VERIFIER_TOKEN:-dev-verifier-token}"
cd "$ROOT/verifier"
setsid env \
  VERIFIER_TOKEN="$VERIFIER_TOKEN" \
  CHALLENGE_BASE="http://127.0.0.1:8090" \
  VOSK_MODEL_PATH="$ROOT/vendor/vosk-model-small-en-us-0.15" \
  ARTIFACT_MODEL="$ROOT/verifier/models/artifact_lr.json" \
  FUSION_MODEL="$ROOT/verifier/models/fusion.json" \
  RECAPTURE_MODEL="$ROOT/verifier/models/recapture_lr.json" \
  BOUNDARY_MODEL="$ROOT/verifier/models/boundary_lr.json" \
  ALLOWED_ORIGINS="http://127.0.0.1:8090" \
  "$ROOT/.venv/bin/python" -m uvicorn app:app --host 127.0.0.1 --port 8000 \
  > "$ROOT/logs/verifier.log" 2>&1 < /dev/null &
for _ in $(seq 1 40); do
  if curl -sf http://127.0.0.1:8000/v1/health > /dev/null; then
    echo "verifier ready"
    exit 0
  fi
  sleep 0.5
done
echo "verifier did not start" >&2
tail -5 "$ROOT/logs/verifier.log" >&2
exit 1
