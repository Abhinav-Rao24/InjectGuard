#!/usr/bin/env bash
# Bring the stack up locally without Docker.
#
#   scripts/dev.sh up      start the challenge service and the verifier
#   scripts/dev.sh down    stop both
#   scripts/dev.sh wait    block until both answer their health check
#
# Port 8090 for the challenge service because the build sandbox already uses 8080.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
export VERIFIER_TOKEN="${VERIFIER_TOKEN:-dev-verifier-token}"
CHALLENGE_ADDR="${CHALLENGE_ADDR:-127.0.0.1:8090}"
VERIFIER_ADDR="${VERIFIER_ADDR:-127.0.0.1:8000}"
mkdir -p "$ROOT/logs" "$ROOT/state"

up() {
  ( cd "$ROOT" && CHALLENGE_MODE="${CHALLENGE_MODE:-phrase}" \
      PHRASE_POOL_FILE="${PHRASE_POOL_FILE:-media/phrases.txt}" \
      VERIFIER_TOKEN="$VERIFIER_TOKEN" \
      ORIGIN_ALLOWLIST="http://127.0.0.1:${CHALLENGE_ADDR##*:},http://localhost:${CHALLENGE_ADDR##*:}" \
      STATE_DIR=state \
      setsid ./bin/challenge-service --listen "$CHALLENGE_ADDR" > logs/challenge.log 2>&1 < /dev/null & )
  ( cd "$ROOT/verifier" && VERIFIER_TOKEN="$VERIFIER_TOKEN" \
      CHALLENGE_BASE="http://$CHALLENGE_ADDR" \
      VOSK_MODEL_PATH="$ROOT/vendor/vosk-model-small-en-us-0.15" \
      ARTIFACT_MODEL="$ROOT/verifier/models/artifact_lr.json" \
      FUSION_MODEL="$ROOT/verifier/models/fusion.json" \
      RECAPTURE_MODEL="$ROOT/verifier/models/recapture_lr.json" \
      BOUNDARY_MODEL="$ROOT/verifier/models/boundary_lr.json" \
      COMPRESSION_MODEL="$ROOT/verifier/models/compression_lr.json" \
      DEVICE_PROFILE="${DEVICE_PROFILE:-}" \
      ALLOWED_ORIGINS="http://127.0.0.1:${CHALLENGE_ADDR##*:}" \
      "$ROOT/.venv/bin/python" -m uvicorn app:app --host 127.0.0.1 --port "${VERIFIER_ADDR##*:}" \
      > "$ROOT/logs/verifier.log" 2>&1 < /dev/null & )
}

down() {
  # Bracket the first character so the pattern does not match this script's own
  # command line, which is what killed the previous version of this helper.
  pkill -f '[c]hallenge-service --listen' 2>/dev/null || true
  pkill -f '[u]vicorn app:app' 2>/dev/null || true
}

wait_ready() {
  for _ in $(seq 1 40); do
    if curl -sf "http://$CHALLENGE_ADDR/v1/health" >/dev/null && curl -sf "http://$VERIFIER_ADDR/v1/health" >/dev/null; then
      echo "stack ready: challenge $CHALLENGE_ADDR, verifier $VERIFIER_ADDR"
      return 0
    fi
    sleep 0.5
  done
  echo "stack did not come up; see logs/" >&2
  return 1
}

case "${1:-up}" in
  up) up ;;
  down) down ;;
  wait) wait_ready ;;
  restart) down; sleep 1; up; wait_ready ;;
  *) echo "usage: $0 {up|down|wait|restart}" >&2; exit 2 ;;
esac
