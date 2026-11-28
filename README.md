# Climbing AI
Climbing AI uses MediaPipe to track one climber in a recorded video and saves an MP4 replay with a pose overlay and a trail showing hip movement.
From the project root, run .venv/bin/python analyze_climb.py "path/to/climb.mov" with the path to your video.
The next milestone is a local FastAPI backend with a tested /healthz endpoint before connecting video uploads to the analyzer.
## Pose model
- Model: Google MediaPipe Pose Landmarker Lite, float16, asset version 1.
- Source: [Download the Google MediaPipe pose model](https://storage.googleapis.com/mediapipe-models/pose_landmarker/pose_landmarker_lite/float16/1/pose_landmarker_lite.task)- Location: Save the download as pose_landmarker_lite.task beside analyze_climb.py.
Tested environment
The script has been launched from the VS Code terminal on a MacBook Air running macOS, using a local Python virtual environment (.venv). End-to-end video processing and the exact package versions have yet to be confirmed.

To report the environment used for a successful replay, run these from the project root:
