"""Save a replay of a climbing video with the pose drawn on."""
import sys
from collections import deque
from tempfile import NamedTemporaryFile
from pathlib import Path

import cv2

from climbing.overlay import draw_pose
from climbing.pose import pose_stream


def analyze(source):
    writer = None
    output = None
    frames = detections = 0
    try:
        with pose_stream(source) as (fps, poses):
            trail = deque(maxlen=max(2, round(fps)))
            for frame, pose in poses:
                if writer is None:
                    with NamedTemporaryFile(dir=source.parent, prefix=source.stem + "-pose-",
                                            suffix=".mp4", delete=False) as f:
                        output = Path(f.name)
                    height, width = frame.shape[:2]
                    writer = cv2.VideoWriter(str(output), cv2.VideoWriter_fourcc(*"mp4v"),
                                             fps, (width, height))
                    if not writer.isOpened():
                        raise ValueError("Could not create the output MP4.")
                if pose.landmarks:
                    draw_pose(frame, pose.landmarks, trail)
                    detections += 1
                else:
                    trail.clear()
                writer.write(frame)
                frames += 1
                if frames % 100 == 0:
                    print(f"Processed {frames} frames...", flush=True)
    finally:
        if writer is not None:
            writer.release()
        if output is not None and sys.exc_info()[0] is not None:
            output.unlink(missing_ok=True)
    print(f"Pose detected in {detections} of {frames} frames. Video saved to:\n{output}")
    return output
