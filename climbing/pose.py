"""Detect a climber's pose in every frame of a video, without drawing anything."""
import math
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import NamedTuple

import cv2
import mediapipe as mp

# The model lives in the project root, one folder above this package.
MODEL = Path(__file__).resolve().parent.parent / "pose_landmarker_lite.task"


class VideoError(ValueError):
    """The video itself can't be used (unreadable, empty). The uploader's problem, not the server's."""


def frame_step(fps, target_fps=None):
    """Analyze every step-th frame to get about target_fps frames a second
    (never fewer than every frame). None means every frame."""
    if target_fps is None or target_fps >= fps:
        return 1
    return max(1, round(fps / target_fps))


class Landmark(NamedTuple):
    """One body point. x and y are fractions (0 to 1) of the frame's width and height."""
    x: float
    y: float
    z: float
    visibility: float
    presence: float


@dataclass
class PoseFrame:
    index: int
    t_ms: int
    landmarks: list[Landmark] | None  # None when no climber was found in this frame

    def to_dict(self):
        landmarks = None
        if self.landmarks is not None:
            # 4 decimals is ~0.2 px on a 1080p frame, far finer than MediaPipe's accuracy,
            # and roughly halves the size of the JSON.
            landmarks = [{name: round(value, 4) for name, value in mark._asdict().items()}
                         for mark in self.landmarks]
        return {"index": self.index, "t_ms": self.t_ms, "landmarks": landmarks}


@contextmanager
def pose_stream(source, target_fps=None):
    """Open a video for pose detection, one frame at a time.

        with pose_stream(path) as (fps, frames):
            for image, pose in frames:
                ...

    image is the full-size BGR frame from OpenCV and pose is a PoseFrame.

    Pose detection is the slow part, so for speed it can skip frames: with
    target_fps (see frame_step) you get about that many frames a second, and the
    fps yielded is their rate (15 for a 30 fps clip with target_fps=15), so
    "frames / fps" still gives seconds. Frames aren't shrunk: on a real clip
    that barely saved time and lost a third of the moves, because the climber
    is only a small part of the frame.
    """
    if not Path(source).is_file():
        # Without this, OpenCV just "can't read" it and we'd blame the video format.
        raise FileNotFoundError(f"No such file: {source}")
    if not MODEL.is_file():
        raise ValueError(f"Download the pose model into this folder first: {MODEL.parent}")
    vision = mp.tasks.vision
    options = vision.PoseLandmarkerOptions(
        base_options=mp.tasks.BaseOptions(model_asset_path=str(MODEL)),
        running_mode=vision.RunningMode.VIDEO, num_poses=1)
    cap = cv2.VideoCapture(str(source))
    try:
        fps = cap.get(cv2.CAP_PROP_FPS)
        if not cap.isOpened() or not math.isfinite(fps) or fps <= 0:
            raise VideoError("Could not read this clip. Try exporting it as an MP4.")
        step = frame_step(fps, target_fps)
        with vision.PoseLandmarker.create_from_options(options) as detector:
            yield fps / step, _frames(cap, detector, fps, step)
    finally:
        cap.release()


def _frames(cap, detector, fps, step=1):
    index = 0  # frame number in the video, counting skipped frames too
    last_time = -1
    while True:
        # grab() only moves to the next frame; retrieve() then decodes it into
        # pixels, which is only worth doing for the frames we analyze.
        if not cap.grab():
            break
        if index % step:
            index += 1
            continue
        ok, image = cap.retrieve()
        if not ok:
            break
        rgb = cv2.cvtColor(image, cv2.COLOR_BGR2RGB)
        mp_image = mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb)
        # MediaPipe needs strictly increasing timestamps; some clips report
        # broken ones, so fall back to the frame number.
        elapsed = cap.get(cv2.CAP_PROP_POS_MSEC)
        if not math.isfinite(elapsed) or elapsed <= last_time:
            elapsed = index * 1000 / fps
        timestamp = max(last_time + 1, round(elapsed))
        result = detector.detect_for_video(mp_image, timestamp)
        last_time = timestamp
        landmarks = None
        if result.pose_landmarks:
            landmarks = [Landmark(m.x, m.y, m.z, m.visibility, m.presence)
                         for m in result.pose_landmarks[0]]
        yield image, PoseFrame(index, timestamp, landmarks)
        index += 1
    if index == 0:
        raise VideoError("The clip contained no readable frames.")


def extract_poses(source, target_fps=None, max_frames=None):
    """Return {"fps", "width", "height", "poses"} for a clip.

    poses has one dict per analyzed frame: {"index", "t_ms", "landmarks"} (landmarks
    None if no climber). By default that's every frame; target_fps skips frames
    for speed (see pose_stream), and fps is then the rate of the analyzed frames.
    width and height are the video's full size in pixels, read from the frames
    themselves because phone videos can be stored sideways and rotated on playback.

    max_frames stops with VideoError once a clip has more analyzed frames than that,
    so a very long video can't keep the server busy for hours."""
    width = height = None
    with pose_stream(source, target_fps) as (fps, frames):
        poses = []
        for image, pose in frames:
            if max_frames is not None and len(poses) >= max_frames:
                raise VideoError("This clip is too long. Trim it to just the climb and try again.")
            height, width = image.shape[:2]
            poses.append(pose.to_dict())
    return {"fps": fps, "width": width, "height": height, "poses": poses}
