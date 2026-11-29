"""Run pose detection over a video and save a replay with the pose drawn on."""
import math
import sys
from collections import deque
from pathlib import Path
from tempfile import NamedTemporaryFile

import cv2
import mediapipe as mp

from climbing.overlay import draw_pose

# The model lives in the project root, one folder above this package.
MODEL = Path(__file__).resolve().parent.parent / "pose_landmarker_lite.task"


def analyze(source):
    if not MODEL.is_file():
        raise ValueError(f"Download the pose model into this folder first: {MODEL.parent}")
    vision = mp.tasks.vision
    options = vision.PoseLandmarkerOptions(
        base_options=mp.tasks.BaseOptions(model_asset_path=str(MODEL)),
        running_mode=vision.RunningMode.VIDEO, num_poses=1)
    cap = cv2.VideoCapture(str(source))
    writer = None
    output = None
    frames = detections = 0
    try:
        fps = cap.get(cv2.CAP_PROP_FPS)
        if not cap.isOpened() or not math.isfinite(fps) or fps <= 0:
            raise ValueError("Could not read this clip. Try exporting it as an MP4.")
        trail = deque(maxlen=max(2, round(fps)))
        last_time = -1
        with vision.PoseLandmarker.create_from_options(options) as detector:
            while True:
                ok, frame = cap.read()
                if not ok:
                    break
                if writer is None:
                    with NamedTemporaryFile(dir=source.parent, prefix=source.stem + "-pose-",
                                            suffix=".mp4", delete=False) as f:
                        output = Path(f.name)
                    height, width = frame.shape[:2]
                    writer = cv2.VideoWriter(str(output), cv2.VideoWriter_fourcc(*"mp4v"),
                                             fps, (width, height))
                    if not writer.isOpened():
                        raise ValueError("Could not create the output MP4.")
                rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
                image = mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb)
                elapsed = cap.get(cv2.CAP_PROP_POS_MSEC)
                if not math.isfinite(elapsed) or elapsed <= last_time:
                    elapsed = frames * 1000 / fps
                timestamp = max(last_time + 1, round(elapsed))
                result = detector.detect_for_video(image, timestamp)
                last_time = timestamp
                if result.pose_landmarks:
                    draw_pose(frame, result.pose_landmarks[0], trail)
                    detections += 1
                else:
                    trail.clear()
                writer.write(frame)
                frames += 1
                if frames % 100 == 0:
                    print(f"Processed {frames} frames...", flush=True)
        if frames == 0:
            raise ValueError("The clip contained no readable frames.")
    finally:
        cap.release()
        if writer is not None:
            writer.release()
        if output is not None and sys.exc_info()[0] is not None:
            output.unlink(missing_ok=True)
    print(f"Pose detected in {detections} of {frames} frames. Video saved to:\n{output}")
