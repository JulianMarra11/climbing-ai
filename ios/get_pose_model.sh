#!/bin/sh
# Puts MediaPipe's pose model inside the iPhone app, where Xcode bundles it.
# Model weights aren't kept in git, so run this once after cloning (CI runs it too).
# It copies the model from the project root if it's there, otherwise downloads it,
# and checks its SHA-256 either way (the same model and checksum as the Dockerfile).
set -eu

URL=https://storage.googleapis.com/mediapipe-models/pose_landmarker/pose_landmarker_lite/float16/1/pose_landmarker_lite.task
SHA256=59929e1d1ee95287735ddd833b19cf4ac46d29bc7afddbbf6753c459690d574a
HERE=$(cd "$(dirname "$0")" && pwd)
DEST="$HERE/ClimbAI/ClimbAI/pose_landmarker_lite.task"
LOCAL="$HERE/../pose_landmarker_lite.task"

matches() { echo "$SHA256  $1" | shasum -a 256 -c - >/dev/null 2>&1; }

if [ -f "$DEST" ] && matches "$DEST"; then
    echo "The pose model is already in the app."
    exit 0
fi

if [ -f "$LOCAL" ] && matches "$LOCAL"; then
    cp "$LOCAL" "$DEST"
else
    curl -fsSL "$URL" -o "$DEST.download"
    if ! matches "$DEST.download"; then
        rm -f "$DEST.download"
        echo "The downloaded pose model doesn't match its checksum." >&2
        exit 1
    fi
    mv "$DEST.download" "$DEST"
fi
echo "Added the pose model to the app."
