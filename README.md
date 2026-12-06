# Climbing AI

Climbing AI uses MediaPipe to track one climber in a recorded video and saves an MP4 replay with a pose overlay and a trail showing hip movement.

## Setup

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
```

Then download the pose model (see [Pose model](#pose-model)).

## Analyze a climb

From the project root, run this with the path to your video:

```bash
.venv/bin/python analyze_climb.py "path/to/climb.mov"
```

## Use the pose data in Python

`extract_poses` returns the clip's `fps`, its `width` and `height` in pixels, and `poses`: one entry per frame, ready to turn into JSON. `landmarks` is `None` when no climber was found; otherwise it holds MediaPipe's 33 body points, with `x` and `y` as fractions of the frame size.

```python
from climbing.pose import extract_poses

clip = extract_poses("path/to/climb.mov")
clip["fps"], clip["width"], clip["height"]  # (30.0, 1080, 1920)
clip["poses"][0]  # {"index": 0, "t_ms": 0, "landmarks": [{"x": 0.51, "y": 0.42, "z": -0.1, "visibility": 0.99, "presence": 0.99}, ...]}
```

## Project layout

- `climbing/pose.py`: runs pose detection and returns landmarks per frame. No drawing.
- `climbing/overlay.py`: draws the skeleton and hip trail onto a frame.
- `climbing/replay.py`: combines the two to save the replay video.
- `analyze_climb.py`: command-line entry point.
- `hold_labeler.py`: tool for labelling holds on a wall photo.
- `backend/`: FastAPI server. `tests/`: pytest tests.

## Pose model

- Model: Google MediaPipe Pose Landmarker Lite, float16, asset version 1.
- Source: [Download the Google MediaPipe pose model](https://storage.googleapis.com/mediapipe-models/pose_landmarker/pose_landmarker_lite/float16/1/pose_landmarker_lite.task)
- Location: Save the download as `pose_landmarker_lite.task` in the project root, beside `analyze_climb.py`.

## Backend

A local FastAPI backend. `POST /analyze` takes a video upload and returns a summary of the climber's pose; add `?include_poses=true` for every frame's landmarks. Try it at http://127.0.0.1:8000/docs while the server runs.

```bash
.venv/bin/uvicorn backend.main:app --reload
```

## Tests

Tests cover the backend, the pose data format and the overlay drawing, using fake landmarks so no video is needed. They also run on GitHub Actions for every push.

```bash
.venv/bin/python -m pytest
```

## Tested environment

The script has been launched from the VS Code terminal on a MacBook Air running macOS, using a local Python virtual environment (`.venv`). End-to-end video processing and the exact package versions have yet to be confirmed.

To report the environment used for a successful replay, run these from the project root:

```bash
.venv/bin/python --version
.venv/bin/python -m pip show mediapipe opencv-contrib-python
```

## Roadmap

Planned work is tracked as [roadmap issues](https://github.com/JulianMarra11/climbing-ai/issues?q=label%3Aroadmap).
