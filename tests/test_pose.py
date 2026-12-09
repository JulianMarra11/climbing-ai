from collections import deque
from contextlib import contextmanager

import numpy as np
import pytest

from climbing.overlay import draw_pose
import climbing.pose
from climbing.pose import Landmark, PoseFrame, VideoError, extract_poses, frame_step, pose_stream

LEFT_HIP, RIGHT_HIP = 23, 24


def make_pose(left_hip, right_hip, hip_visibility=1.0):
    """33 landmarks in the middle of the frame, with the hips placed where we ask."""
    marks = [Landmark(x=0.5, y=0.5, z=0.0, visibility=1.0, presence=1.0)] * 33
    marks[LEFT_HIP] = Landmark(*left_hip, z=0.0, visibility=hip_visibility, presence=1.0)
    marks[RIGHT_HIP] = Landmark(*right_hip, z=0.0, visibility=hip_visibility, presence=1.0)
    return marks


def test_to_dict_without_climber():
    # Arrange: build the input
    pose = PoseFrame(index=3, t_ms=100, landmarks=None)
    # Act: call the thing you're testing
    result = pose.to_dict()
    # Assert: check the output is exactly what you expect
    assert result == {"index": 3, "t_ms": 100, "landmarks": None}


def test_to_dict_with_landmarks():
    # Every field gets a different value, so swapping two fields would fail the test.
    pose = PoseFrame(index=0, t_ms=33, landmarks=[
        Landmark(x=0.1, y=0.2, z=0.3, visibility=0.9, presence=0.8),
        Landmark(x=0.4, y=0.5, z=0.6, visibility=0.7, presence=0.6),
    ])

    result = pose.to_dict()

    assert result == {"index": 0, "t_ms": 33, "landmarks": [
        {"x": 0.1, "y": 0.2, "z": 0.3, "visibility": 0.9, "presence": 0.8},
        {"x": 0.4, "y": 0.5, "z": 0.6, "visibility": 0.7, "presence": 0.6},
    ]}


def test_to_dict_rounds_to_4_decimals():
    pose = PoseFrame(index=0, t_ms=0, landmarks=[
        Landmark(x=0.123456789, y=0.98765, z=-0.00001, visibility=0.99999, presence=1.0),
    ])

    result = pose.to_dict()

    assert result["landmarks"] == [
        {"x": 0.1235, "y": 0.9877, "z": -0.0, "visibility": 1.0, "presence": 1.0},
    ]


def test_draw_pose_adds_hip_midpoint_to_trail():
    image = np.zeros((100, 100, 3), np.uint8)  # 100 x 100 black image
    trail = deque()
    marks = make_pose(left_hip=(0.4, 0.5), right_hip=(0.6, 0.5))

    draw_pose(image, marks, trail)

    # Hips land on pixels (40, 50) and (60, 50); halfway between is (50, 50).
    assert list(trail) == [(50, 50)]
    assert image.any()  # something was drawn


def test_draw_pose_clears_trail_when_hips_hidden():
    image = np.zeros((100, 100, 3), np.uint8)
    trail = deque([(10, 10)])  # a trail left over from earlier frames
    marks = make_pose(left_hip=(0.4, 0.5), right_hip=(0.6, 0.5), hip_visibility=0.1)

    draw_pose(image, marks, trail)

    # Visibility 0.1 is below the 0.5 cut-off, so the hips are ignored
    # and the trail restarts instead of jumping across the gap.
    assert list(trail) == []


def test_extract_poses_reports_fps_and_frame_size(monkeypatch):
    @contextmanager
    def fake_stream(source, target_fps=None):
        image = np.zeros((1920, 1080, 3), np.uint8)  # numpy shape is (height, width, colours)
        frames = [(image, PoseFrame(0, 0, None)), (image, PoseFrame(1, 33, None))]
        yield 30.0, iter(frames)

    # Replace MediaPipe and OpenCV with two blank frames.
    monkeypatch.setattr(climbing.pose, "pose_stream", fake_stream)

    clip = extract_poses("climb.mp4")

    assert clip == {"fps": 30.0, "width": 1080, "height": 1920, "poses": [
        {"index": 0, "t_ms": 0, "landmarks": None},
        {"index": 1, "t_ms": 33, "landmarks": None},
    ]}


def test_extract_poses_stops_clips_that_are_too_long(monkeypatch):
    analyzed = []

    @contextmanager
    def endless_stream(source, target_fps=None):
        image = np.zeros((4, 4, 3), np.uint8)

        def frames():
            index = 0
            while True:  # a video that never ends
                analyzed.append(index)
                yield image, PoseFrame(index, index * 33, None)
                index += 1
        yield 30.0, frames()

    monkeypatch.setattr(climbing.pose, "pose_stream", endless_stream)

    with pytest.raises(VideoError, match="too long"):
        extract_poses("climb.mp4", max_frames=5)
    assert len(analyzed) == 6  # stopped at the first frame over the limit


def test_extract_poses_keeps_clips_at_the_limit(monkeypatch):
    @contextmanager
    def five_frames(source, target_fps=None):
        image = np.zeros((4, 4, 3), np.uint8)
        yield 30.0, iter([(image, PoseFrame(i, i * 33, None)) for i in range(5)])

    monkeypatch.setattr(climbing.pose, "pose_stream", five_frames)

    assert len(extract_poses("climb.mp4", max_frames=5)["poses"]) == 5


def test_pose_stream_missing_file(tmp_path):
    with pytest.raises(FileNotFoundError, match="No such file"):
        with pose_stream(tmp_path / "climb.mov"):
            pass


@pytest.mark.parametrize("fps, target, step", [
    (30, 15, 2),    # every 2nd frame
    (60, 15, 4),    # phones often film at 60
    (30, 10, 3),
    (25, 15, 2),    # 1.67 rounds to 2: 12.5 frames a second, the closest we can get
    (15, 15, 1),    # already at the target
    (10, 15, 1),    # slower than the target: never skip
    (30, None, 1),  # no target: every frame
])
def test_frame_step(fps, target, step):
    assert frame_step(fps, target) == step


class FakeCapture:
    """Stands in for cv2.VideoCapture: n blank 30 fps frames, counting decodes."""

    def __init__(self, n):
        self.left, self.decoded = n, 0

    def isOpened(self):
        return True

    def get(self, prop):
        return 30.0 if prop == climbing.pose.cv2.CAP_PROP_FPS else float("nan")

    def grab(self):
        self.left -= 1
        return self.left >= 0

    def retrieve(self):
        self.decoded += 1
        return True, np.zeros((4, 4, 3), np.uint8)

    def release(self):
        pass


class FakeDetector:
    """Stands in for MediaPipe's PoseLandmarker: never finds anyone."""

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def detect_for_video(self, image, timestamp):
        return type("Result", (), {"pose_landmarks": []})()


def test_pose_stream_skips_frames_to_reach_target_fps(monkeypatch, tmp_path):
    video = tmp_path / "climb.mp4"
    video.write_bytes(b"not read: the capture is fake")
    capture = FakeCapture(7)
    monkeypatch.setattr(climbing.pose, "MODEL", video)  # any existing file will do
    monkeypatch.setattr(climbing.pose.cv2, "VideoCapture", lambda path: capture)
    monkeypatch.setattr(climbing.pose.mp.tasks.vision.PoseLandmarker, "create_from_options",
                        lambda options: FakeDetector())
    # MediaPipe's real Image loads the Linux graphics library libEGL, which the
    # GitHub runner doesn't have, so stand in for that too.
    monkeypatch.setattr(climbing.pose.mp, "Image", lambda **kwargs: None)

    with pose_stream(video, target_fps=15) as (fps, frames):
        poses = [pose for image, pose in frames]

    assert fps == 15.0  # the rate of the frames we got, so frames / fps is still seconds
    assert [pose.index for pose in poses] == [0, 2, 4, 6]  # numbers in the original video
    assert [pose.t_ms for pose in poses] == [0, 67, 133, 200]
    assert capture.decoded == 4  # skipped frames were never decoded
