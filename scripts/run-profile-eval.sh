#!/usr/bin/env bash
# Fill the profile-condition result files: the same splits as the baseline run, with
# the device profile loaded by the verifier. Loops the suite until every class
# reaches the target, restarting the stack with the profile if it is not answering.
set -uo pipefail
ROOT=/workspace/uidai-session-capture
cd "$ROOT" || exit 1
export DEVICE_PROFILE="$ROOT/verifier/models/device_profile.json"
export VERIFIER_BASE=http://127.0.0.1:8000
TARGET="${TARGET:-25}"

ensure_up() {
  if curl -sf -m 3 http://127.0.0.1:8000/v1/health > /dev/null; then
    return 0
  fi
  timeout 40 bash scripts/dev.sh restart > /tmp/dev-restart.log 2>&1
  for _ in $(seq 1 30); do
    curl -sf -m 2 http://127.0.0.1:8000/v1/health > /dev/null && return 0
    sleep 4
  done
  return 1
}

for split in calib test; do
  out="results/${split}-profile.jsonl"
  for attempt in $(seq 1 14); do
    ensure_up || { echo "$split: stack did not come up $(date -Is)" >> logs/profile-driver.log; break; }
    .venv/bin/python -m harness.suite --split "$split" --target-per-class "$TARGET" \
      --budget-seconds 1400 --max-runs 200 --out "$out" >> "logs/${split}-profile.log" 2>&1
    rem="$(tail -1 "logs/${split}-profile.log" | grep -o 'remaining=[0-9]*' | cut -d= -f2)"
    echo "$split attempt $attempt remaining=${rem:-?} $(date -Is)" >> logs/profile-driver.log
    [ "${rem:-1}" = "0" ] && break
    sleep 2
  done
done
echo "profile driver done $(date -Is)" >> logs/profile-driver.log
