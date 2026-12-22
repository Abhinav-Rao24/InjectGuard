#!/usr/bin/env bash
# Restart the stack with the device profile enabled, then run one genuine capture
# and print the artifact check's view of it.
set -uo pipefail
ROOT=/workspace/uidai-session-capture
cd "$ROOT" || exit 1
export DEVICE_PROFILE="$ROOT/verifier/models/device_profile.json"
export VERIFIER_BASE=http://127.0.0.1:8000
timeout 40 bash scripts/dev.sh restart > /tmp/dev.log 2>&1
for _ in $(seq 1 30); do
  h=$(curl -s -m 2 http://127.0.0.1:8000/v1/health)
  [ -n "$h" ] && break
  sleep 4
done
echo "health: ${h:-none}"
.venv/bin/python -m harness.run --scenario "${1:-bona_fide}" --clip "${2:-media/real/real_105.mp4}" > /tmp/run3.log 2>&1
grep -E '"decision"|"score"|"confidence"|"distance"|"profile_id"|"mode"|"fused_score"' /tmp/run3.log | head -14
