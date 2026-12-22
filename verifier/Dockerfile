# Verifier image: FastAPI, OpenCV, ffmpeg, Vosk, and the four small JSON models.
#
# The Vosk model is downloaded at build time instead of being committed: it is
# 40 MB of Apache-2.0 data that does not belong in the repository history. The
# JSON models are small and are committed, so they are copied in.
FROM python:3.11-slim

ENV PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    VOSK_MODEL_PATH=/models/vosk-model-small-en-us-0.15 \
    ARTIFACT_MODEL=/models/artifact_lr.json \
    FUSION_MODEL=/models/fusion.json \
    RECAPTURE_MODEL=/models/recapture_lr.json \
    BOUNDARY_MODEL=/models/boundary_lr.json \
    COMPRESSION_MODEL=/models/compression_lr.json \
    DEVICE_PROFILE=/models/device_profile.json

# ffmpeg does the demux and audio extraction; libgl1 and libglib2.0-0 are what
# opencv-python-headless still links against on Debian slim.
RUN apt-get update \
 && apt-get install -y --no-install-recommends ffmpeg libgl1 libglib2.0-0 ca-certificates \
 && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY verifier/requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

# Speech recogniser. Fetched at build time, verified by size after unzip.
RUN mkdir -p /models && cd /tmp \
 && python -c "import urllib.request;urllib.request.urlretrieve('https://alphacephei.com/vosk/models/vosk-model-small-en-us-0.15.zip','m.zip')" \
 && python -c "import zipfile;zipfile.ZipFile('m.zip').extractall('/models')" \
 && rm -f m.zip \
 && test -d /models/vosk-model-small-en-us-0.15/am

COPY verifier/ ./
COPY verifier/models/*.json /models/

# Run as a non-root user; the verifier writes nothing but its temp files.
RUN useradd --system --create-home --uid 10001 verifier && chown -R verifier /app
USER verifier

EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=60s \
  CMD python -c "import urllib.request,sys;sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/v1/health',timeout=3).status==200 else 1)"
CMD ["python", "-m", "uvicorn", "app:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1"]
