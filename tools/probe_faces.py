"""Probe face-detection rate per clip so the AV check uses a setting that works."""
import glob
import sys

import cv2

casc = cv2.CascadeClassifier(cv2.data.haarcascades + "haarcascade_frontalface_default.xml")
alt = cv2.CascadeClassifier(cv2.data.haarcascades + "haarcascade_frontalface_alt2.xml")
prof = cv2.CascadeClassifier(cv2.data.haarcascades + "haarcascade_profileface.xml")

for clip in sorted(glob.glob("media/real/*.mp4")):
    cap = cv2.VideoCapture(clip)
    hits = {"default": 0, "alt2": 0, "profile": 0, "any": 0}
    n = 0
    while True:
        ok, frame = cap.read()
        if not ok or n >= 30:
            break
        n += 1
        grey = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        grey = cv2.resize(grey, (480, 480))
        d = casc.detectMultiScale(grey, 1.05, 4, minSize=(48, 48))
        a = alt.detectMultiScale(grey, 1.05, 4, minSize=(48, 48))
        p = prof.detectMultiScale(grey, 1.05, 4, minSize=(48, 48))
        hits["default"] += len(d) > 0
        hits["alt2"] += len(a) > 0
        hits["profile"] += len(p) > 0
        hits["any"] += (len(d) + len(a) + len(p)) > 0
    cap.release()
    print(clip, n, hits, flush=True)
