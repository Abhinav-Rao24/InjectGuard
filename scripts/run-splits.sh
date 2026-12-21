#!/usr/bin/env bash
# Fill the calibration and test result files to the target count per class.
# The suite stops itself after a wall-clock budget, so this loops it until every
# class in both splits has reached the target. Safe to re-run: the suite counts
# what is already in the output file and only runs what is missing.
set -uo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
TARGET="${TARGET:-25}"
cd "$ROOT"
for split in calib test; do
  for attempt in $(seq 1 12); do
    .venv/bin/python -m harness.suite --split "$split" --target-per-class "$TARGET" \
      --budget-seconds 1400 --max-runs 200 --out "results/$split.jsonl" >> "logs/$split.log" 2>&1
    rem="$(tail -1 "logs/$split.log" | grep -o 'remaining=[0-9]*' | cut -d= -f2)"
    echo "$split attempt $attempt remaining=${rem:-?} $(date -Is)" >> logs/driver.log
    if [ "${rem:-1}" = "0" ]; then break; fi
    sleep 2
  done
done
echo "driver done $(date -Is)" >> logs/driver.log
