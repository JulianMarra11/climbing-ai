"""Draw a single climber's pose on a local video."""
import math
import sys
from collections import deque
from pathlib import Path
from tempfile import NamedTemporaryFile

import cv2
import mediapipe as mp

MODEL = Path(__file__).with_name("pose_landmarker_lite.task")
# Landmark numbers are MediaPipe's left/right shoulder, elbow, wrist,
# hip, knee, ankle, heel and toe indices.
BONES = [(11, 12), (11, 13), (13, 15), (12, 14), (14, 16),
         (11, 23), (12, 24), (23, 24), (23, 25), (25, 27),
         (24, 26), (26, 28), (27, 29), (29, 31), (28, 30), (30, 32)]


def draw_pose(frame, landmarks, trail):
    height, width = frame.shape[:2]
    points = {}
    for index, mark in enumerate(landmarks):
        if (mark.visibility >= 0.5 and mark.presence >= 0.5
                and 0 <= mark.x < 1 and 0 <= mark.y < 1):
            points[index] = (int(mark.x * width), int(mark.y * height))
    for start, end in BONES:
        if start in points and end in points:
            cv2.line(frame, points[start], points[end], (0, 200, 0), 3)
    for index in range(11, 33):
        if index in points:
            cv2.circle(frame, points[index], 4, (255, 255, 255), -1)
    if 23 in points and 24 in points:
        x1, y1 = points[23]
        x2, y2 = points[24]
        trail.append(((x1 + x2) // 2, (y1 + y2) // 2))
        for a, b in zip(trail, list(trail)[1:]):
            cv2.line(frame, a, b, (0, 165, 255), 3)
    else:
        trail.clear()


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


def main():
    if len(sys.argv) > 1:
        filename = sys.argv[1]
    else:
        import tkinter as tk
        from tkinter import filedialog
        root = tk.Tk()
        root.withdraw()
        try:
            filename = filedialog.askopenfilename(title="Choose a climbing video")
        finally:
            root.destroy()
    if filename:
        analyze(Path(filename).expanduser().resolve())


if __name__ == "__main__":
    try:
        main()
    except (ValueError, RuntimeError, OSError, cv2.error) as error:
        sys.exit(str(error))
