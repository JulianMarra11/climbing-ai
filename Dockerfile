# The API server as a container image, for hosting (see render.yaml).
FROM python:3.14-slim

# System libraries the slim image leaves out: OpenCV needs libgl1 and libglib2.0-0;
# MediaPipe loads libEGL and libGLESv2 even when it runs on the CPU.
RUN apt-get update \
    && apt-get install -y --no-install-recommends libgl1 libglib2.0-0 libegl1 libgles2 \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# Dependencies first: Docker caches each step, so editing code later doesn't
# reinstall everything.
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# The pose model isn't in git, so download it, and refuse to build if the file
# isn't exactly the one we tested with.
ARG MODEL_URL=https://storage.googleapis.com/mediapipe-models/pose_landmarker/pose_landmarker_lite/float16/1/pose_landmarker_lite.task
ARG MODEL_SHA256=59929e1d1ee95287735ddd833b19cf4ac46d29bc7afddbbf6753c459690d574a
RUN python -c "import hashlib, sys, urllib.request; \
data = urllib.request.urlopen(sys.argv[1]).read(); \
assert hashlib.sha256(data).hexdigest() == sys.argv[2], 'pose model checksum mismatch'; \
open('pose_landmarker_lite.task', 'wb').write(data)" "$MODEL_URL" "$MODEL_SHA256"

COPY climbing climbing
COPY backend backend

# Run as a normal user, not root, so a bug in the server can't change the image.
# It may write only data/, where analyzed climbs are saved.
RUN useradd --create-home app && mkdir data && chown app data
USER app

# Render tells the server which port to use in $PORT; 8000 when run by hand.
CMD ["sh", "-c", "uvicorn backend.main:app --host 0.0.0.0 --port ${PORT:-8000}"]
