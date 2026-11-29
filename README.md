# Climbing AI

Climbing AI uses MediaPipe to track one climber in a recorded video and saves an MP4 replay with a pose overlay and a trail showing hip movement.

## Analyze a climb

From the project root, run this with the path to your video:

```bash
.venv/bin/python analyze_climb.py "path/to/climb.mov"
```

## Pose model

- Model: Google MediaPipe Pose Landmarker Lite, float16, asset version 1.
- Source: [Download the Google MediaPipe pose model](https://storage.googleapis.com/mediapipe-models/pose_landmarker/pose_landmarker_lite/float16/1/pose_landmarker_lite.task)
- Location: Save the download as `pose_landmarker_lite.task` beside `analyze_climb.py`.

## Backend

A local FastAPI backend with a tested `/healthz` endpoint. The next milestone is connecting video uploads to the analyzer.

Start the server:

```bash
.venv/bin/uvicorn backend.main:app --reload
```

Run the tests:

```bash
.venv/bin/python -m pytest
```

## Tested environment

The script has been launched from the VS Code terminal on a MacBook Air running macOS, using a local Python virtual environment (`.venv`). End-to-end video processing and the exact package versions have yet to be confirmed.

To report the environment used for a successful replay, run these from the project root:

```bash
.venv/bin/python --version
.venv/bin/python -m pip show mediapipe opencv-python
```

## Roadmap

Planned work is tracked as [roadmap issues](https://github.com/JulianMarra11/climbing-ai/issues?q=label%3Aroadmap).
