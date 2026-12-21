"""Scenario media: turn corpus clips into the stream a capture device would emit.

Every scenario ends up as a Y4M video and a 16-bit PCM WAV, which is exactly what
Chromium's file-backed capture device consumes. The browser therefore performs a
real getUserMedia capture of whatever the scenario produced, and the client code
path is identical for a genuine user and an attacker.
"""
from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import cv2
import numpy as np

FFMPEG = shutil.which("ffmpeg") or "/opt/instinct/media/bin/ffmpeg"
WIDTH, HEIGHT, FPS = 640, 480, 25


def _run(args: list[str]) -> None:
    res = subprocess.run(args, capture_output=True, text=True)
    if res.returncode != 0:
        raise RuntimeError(f"ffmpeg failed: {' '.join(args[:6])}: {res.stderr[:400]}")


def to_y4m(src: Path, out: Path, seconds: float = 5.0) -> None:
    _run([FFMPEG, "-y", "-v", "error", "-stream_loop", "-1", "-i", str(src), "-t", f"{seconds}",
          "-vf", f"scale={WIDTH}:{HEIGHT}:force_original_aspect_ratio=increase,crop={WIDTH}:{HEIGHT},fps={FPS}",
          "-pix_fmt", "yuv420p", "-f", "yuv4mpegpipe", str(out)])


def to_wav(src: Path, out: Path, seconds: float = 5.0) -> None:
    _run([FFMPEG, "-y", "-v", "error", "-stream_loop", "-1", "-i", str(src), "-t", f"{seconds}",
          "-vn", "-ac", "1", "-ar", "48000", "-acodec", "pcm_s16le", str(out)])


def frames(src: Path, seconds: float = 5.0) -> list[np.ndarray]:
    cap = cv2.VideoCapture(str(src))
    out: list[np.ndarray] = []
    while cap.isOpened() and len(out) < int(seconds * FPS):
        ok, frame = cap.read()
        if not ok:
            break
        out.append(cv2.resize(frame, (WIDTH, HEIGHT)))
    cap.release()
    if not out:
        raise RuntimeError(f"no frames read from {src}")
    return out


def write_video(frames_list: list[np.ndarray], out: Path, audio: Path | None, seconds: float) -> None:
    """Encode frames to a temporary mp4, then convert to the Y4M the device reads."""
    tmp = out.with_suffix(".mp4")
    raw = out.with_suffix(".raw.mp4")
    fourcc = cv2.VideoWriter_fourcc(*"mp4v")
    writer = cv2.VideoWriter(str(raw), fourcc, FPS, (WIDTH, HEIGHT))
    for f in frames_list:
        writer.write(f)
    writer.release()
    if audio is not None:
        _run([FFMPEG, "-y", "-v", "error", "-i", str(raw), "-i", str(audio), "-t", f"{seconds}",
              "-map", "0:v:0", "-map", "1:a:0", "-c:v", "libx264", "-pix_fmt", "yuv420p",
              "-c:a", "aac", "-shortest", str(tmp)])
    else:
        _run([FFMPEG, "-y", "-v", "error", "-i", str(raw), "-c:v", "libx264", "-pix_fmt", "yuv420p", str(tmp)])
    to_y4m(tmp, out, seconds)
    raw.unlink(missing_ok=True)


def reencode_replay(src: Path, out_y4m: Path, out_wav: Path, seconds: float = 5.0) -> None:
    """A recording played back through a virtual camera: re-encoded, frame-duplicated
    to a different rate, and re-timed. Nothing is forged in the pixels; the stream
    simply did not come from a camera in this session."""
    tmp = out_y4m.with_suffix(".mp4")
    _run([FFMPEG, "-y", "-v", "error", "-stream_loop", "-1", "-i", str(src), "-t", f"{seconds}",
          "-vf", f"scale=480:360,fps=60,scale={WIDTH}:{HEIGHT}",
          "-c:v", "libx264", "-b:v", "400k", "-pix_fmt", "yuv420p",
          "-c:a", "aac", "-b:a", "64k", str(tmp)])
    to_y4m(tmp, out_y4m, seconds)
    to_wav(tmp, out_wav, seconds)
    tmp.unlink(missing_ok=True)


def screen_recapture(src: Path, out_y4m: Path, out_wav: Path, seconds: float = 5.0) -> None:
    """A phone filming a laptop screen: perspective, moire, blur, sensor noise,
    brightness falloff and a device bezel. Simulated rather than filmed, and
    labelled as such in the results."""
    src_frames = frames(src, seconds)
    rng = np.random.default_rng(7)
    h, w = HEIGHT, WIDTH
    src_quad = np.float32([[0, 0], [w, 0], [w, h], [0, h]])
    inset = 26
    dst_quad = np.float32([
        [inset + 18, inset + 8], [w - inset - 6, inset + 16],
        [w - inset - 20, h - inset - 4], [inset + 4, h - inset - 14],
    ])
    persp = cv2.getPerspectiveTransform(src_quad, dst_quad)
    out = []
    for i, f in enumerate(src_frames):
        warped = cv2.warpPerspective(f, persp, (w, h), borderMode=cv2.BORDER_CONSTANT, borderValue=(12, 12, 14))
        warped = cv2.GaussianBlur(warped, (3, 3), 0.8)
        # Moire: a slowly drifting high-frequency grid, the signature of filming a
        # pixel grid with another sensor.
        xs = np.arange(w)[None, :]
        ys = np.arange(h)[:, None]
        phase = 0.35 * i
        grid = 12 * (np.sin((xs * 0.9 + ys * 0.35) + phase) * np.sin(ys * 0.7))
        grid = cv2.GaussianBlur(np.float32(grid), (3, 3), 0)
        warped = np.clip(warped.astype(np.float32) + grid[:, :, None], 0, 255).astype(np.uint8)
        vignette = 1.0 - 0.35 * (((xs - w / 2) / (w / 2)) ** 2 + ((ys - h / 2) / (h / 2)) ** 2)
        warped = np.clip(warped.astype(np.float32) * np.clip(vignette, 0.3, 1.0)[:, :, None], 0, 255)
        warped = np.clip(warped + rng.normal(0, 3.5, warped.shape), 0, 255).astype(np.uint8)
        out.append(warped)
    write_video(out, out_y4m, src, seconds)
    to_wav(src, out_wav, seconds)


def face_swap(src: Path, donor: Path, out_y4m: Path, out_wav: Path, seconds: float = 5.0) -> None:
    """A classical face swap: the donor's face is aligned onto the target face box
    and blended with a feathered elliptical mask. No neural model, and the results
    say so; it is the weak end of the swap family."""
    cascade = cv2.CascadeClassifier(cv2.data.haarcascades + "haarcascade_frontalface_default.xml")
    donor_img = cv2.imread(str(donor))
    if donor_img is None:
        # A video donor: take its first frame with a face in it.
        cap = cv2.VideoCapture(str(donor))
        donor_img = None
        for _ in range(60):
            ok, frame = cap.read()
            if not ok:
                break
            donor_img = frame
            if len(cascade.detectMultiScale(cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY), 1.1, 5,
                                            minSize=(60, 60))) > 0:
                break
        cap.release()
    if donor_img is None:
        raise RuntimeError(f"donor unreadable: {donor}")
    donor_faces = cascade.detectMultiScale(cv2.cvtColor(donor_img, cv2.COLOR_BGR2GRAY), 1.1, 5, minSize=(60, 60))
    if len(donor_faces) == 0:
        raise RuntimeError("no donor face")
    dx, dy, dw, dh = max(donor_faces, key=lambda b: int(b[2]) * int(b[3]))
    donor_face = donor_img[dy:dy + dh, dx:dx + dw]

    out = []
    for f in frames(src, seconds):
        grey = cv2.cvtColor(f, cv2.COLOR_BGR2GRAY)
        faces = cascade.detectMultiScale(grey, 1.1, 5, minSize=(60, 60))
        if len(faces) == 0:
            out.append(f)
            continue
        x, y, w, h = max(faces, key=lambda b: int(b[2]) * int(b[3]))
        resized = cv2.resize(donor_face, (w, h))
        mask = np.zeros((h, w), dtype=np.uint8)
        cv2.ellipse(mask, (w // 2, h // 2), (int(w * 0.46), int(h * 0.5)), 0, 0, 360, 255, -1)
        mask = cv2.GaussianBlur(mask, (21, 21), 0)
        roi = f[y:y + h, x:x + w].astype(np.float32)
        alpha = (mask.astype(np.float32) / 255.0)[:, :, None]
        blended = resized.astype(np.float32) * alpha + roi * (1 - alpha)
        f = f.copy()
        f[y:y + h, x:x + w] = np.clip(blended, 0, 255).astype(np.uint8)
        out.append(f)
    write_video(out, out_y4m, src, seconds)
    to_wav(src, out_wav, seconds)


def still_with_tts(src: Path, tts_wav: Path, out_y4m: Path, out_wav: Path, seconds: float = 5.0) -> None:
    """Audio injection: a still frame on the video track and synthesized speech on
    the audio track."""
    first = frames(src, 1.0)[0]
    out = [first.copy() for _ in range(int(seconds * FPS))]
    write_video(out, out_y4m, tts_wav, seconds)
    to_wav(tts_wav, out_wav, seconds)
