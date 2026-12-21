"""Capture-pipeline attestation.

These signals describe the pipeline that produced the stream, not its content:
which device the browser was reading, whether the frame clock looks like a
camera or a file, and whether the WebRTC transport the client reported is the
one the media came through.

On this build box every presentation is fed to Chromium by a file-backed fake
device, so the device-label signal fires on every class. That is reported
honestly in the results: the label check is a real detector, but it cannot
separate classes when both classes share a transport. The timing and
resolution-consistency signals still vary by class.
"""
from __future__ import annotations

import statistics

VIRTUAL_HINTS = (
    "fake", "virtual", "obs", "manycam", "snap camera", "droidcam", "epoccam",
    "iriun", "camo", "mmhmm", "screen", ".y4m", ".mp4", "/tmp/", "\\",
)


def _looks_virtual(label: str) -> bool:
    low = (label or "").lower()
    return any(h in low for h in VIRTUAL_HINTS)


def run(metadata: dict) -> dict:
    device = metadata.get("device", {}) or {}
    timing = metadata.get("timing", {}) or {}
    webrtc = metadata.get("webrtc", {}) or {}
    resolution = metadata.get("resolution", {}) or {}
    settings = device.get("settings", {}) or {}

    flags: list[str] = []
    details: dict = {}

    video_label = str(device.get("video_label", ""))
    audio_label = str(device.get("audio_label", ""))
    if _looks_virtual(video_label):
        flags.append("virtual_video_device")
    if _looks_virtual(audio_label):
        flags.append("virtual_audio_device")
    details["video_label"] = video_label
    details["audio_label"] = audio_label

    intervals = [float(x) for x in timing.get("intervals_ms", []) if x is not None]
    timestamps = [float(x) for x in timing.get("timestamps_ms", []) if x is not None]
    if len(intervals) >= 8:
        median = statistics.median(intervals)
        mean = statistics.fmean(intervals)
        stdev = statistics.pstdev(intervals)
        cv = stdev / mean if mean else 0.0
        rounded = [round(i, 1) for i in intervals]
        mode_frac = max(rounded.count(v) for v in set(rounded)) / len(rounded)
        details.update({"frame_interval_median_ms": round(median, 2), "frame_interval_cv": round(cv, 4),
                        "frame_interval_mode_fraction": round(mode_frac, 3)})
        if cv < 0.02 and mode_frac > 0.5:
            flags.append("frame_clock_too_regular")
        gaps = sum(1 for i in intervals if median and i > 3 * median)
        if gaps >= 2:
            flags.append("frame_clock_gaps")
    else:
        flags.append("too_few_frame_intervals")

    if timestamps:
        if any(b < a for a, b in zip(timestamps, timestamps[1:])):
            flags.append("non_monotonic_frame_clock")
        span = (timestamps[-1] - timestamps[0]) / 1000.0
        expected = float(metadata.get("duration_ms", 0)) / 1000.0
        details["clock_span_s"] = round(span, 2)
        if expected and span < 0.6 * expected:
            flags.append("frame_clock_span_short")

    if not str(webrtc.get("dtls_fingerprint", "")).startswith("sha-256"):
        flags.append("missing_dtls_fingerprint")
    details["dtls_state"] = webrtc.get("dtls_state", "")
    inbound = webrtc.get("inbound_video", {}) or {}
    if int(inbound.get("framesReceived", 0) or 0) <= 0:
        flags.append("no_inbound_rtp_frames")

    claimed = float(settings.get("frameRate") or resolution.get("frame_rate") or 0)
    if claimed and len(intervals) >= 8:
        observed = 1000.0 / statistics.median(intervals)
        details["observed_fps"] = round(observed, 2)
        details["claimed_fps"] = round(claimed, 2)
        if abs(observed - claimed) / claimed > 0.25:
            flags.append("frame_rate_mismatch")
    if int(settings.get("width") or 0) and int(resolution.get("width") or 0):
        if int(settings["width"]) != int(resolution["width"]):
            flags.append("resolution_mismatch")

    # Score: share of independent signals that look like a camera.
    checks = 5
    hard = {
        "virtual_video_device", "frame_clock_too_regular", "frame_clock_gaps",
        "missing_dtls_fingerprint", "no_inbound_rtp_frames",
    }
    hits = len([f for f in flags if f in hard])
    score = max(0.0, 1.0 - hits / checks)
    return {
        "name": "attestation",
        "passed": hits == 0,
        "score": round(score, 4),
        "flags": flags,
        "details": details,
    }
