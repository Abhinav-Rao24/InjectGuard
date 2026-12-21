#!/usr/bin/env bash
# Keep the sandbox awake while the suite runs, and hold the media cache in check.
# Prints one line of progress so a poll is cheap to read.
cd /workspace/uidai-session-capture || exit 1
sleep "${1:-100}"
size_mb=$(du -sm /tmp 2>/dev/null | cut -f1)
if [ "${size_mb:-0}" -gt 6000 ]; then
  find /tmp/sbc-media-cache -maxdepth 1 -mindepth 1 ! -newermt '-35 minutes' -exec rm -rf {} + 2>/dev/null
  find /tmp/sbc-harness -maxdepth 1 -mindepth 1 ! -newermt '-15 minutes' -exec rm -rf {} + 2>/dev/null
  size_mb=$(du -sm /tmp 2>/dev/null | cut -f1)
fi
calib=$(wc -l < results/calib.jsonl 2>/dev/null || echo 0)
test=$(wc -l < results/test.jsonl 2>/dev/null || echo 0)
alive=$(pgrep -cf "[h]arness.suite")
echo "calib=$calib test=$test suite_procs=$alive tmp_mb=$size_mb $(date +%H:%M:%S)"
