import subprocess
import sys
from pathlib import Path

import cv2
import numpy as np
import pytest

from climbing.frames import export_first_frame
from climbing.pose import VideoError


def write_video(path, colours, size=(64, 48)):
    """Write a tiny clip with one solid-colour frame per entry in colours (BGR)."""
    width, height = size
    writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"MJPG"), 10, size)
    for colour in colours:
        writer.write(np.full((height, width, 3), colour, np.uint8))
    writer.release()


def test_export_first_frame_saves_first_frame_next_to_video(tmp_path):
    video = tmp_path / "climb.avi"
    write_video(video, [(0, 0, 255), (255, 0, 0), (255, 0, 0)])  # red, then blue

    output = export_first_frame(video)

    assert output == tmp_path / "climb-first-frame.png"
    image = cv2.imread(str(output))
    assert image.shape == (48, 64, 3)  # same size as the video frames
    # MJPG is lossy, so compare the average colour with some tolerance.
    blue, green, red = image.reshape(-1, 3).mean(axis=0)
    assert red > 200 and blue < 50  # the red first frame, not a later blue one


def test_export_first_frame_custom_output(tmp_path):
    video = tmp_path / "climb.avi"
    write_video(video, [(0, 255, 0)])

    output = export_first_frame(video, tmp_path / "wall.png")

    assert output == tmp_path / "wall.png"
    assert output.is_file()


def test_export_first_frame_unreadable_video(tmp_path):
    video = tmp_path / "broken.mp4"
    video.write_bytes(b"not a video")

    with pytest.raises(VideoError):
        export_first_frame(video)


def test_export_first_frame_missing_file(tmp_path):
    with pytest.raises(FileNotFoundError, match="No such file"):
        export_first_frame(tmp_path / "climb.mov")


def test_frames_command_prints_one_line_for_missing_file(tmp_path):
    result = subprocess.run([sys.executable, "-m", "climbing.frames", str(tmp_path / "climb.mov")],
                            capture_output=True, text=True, cwd=Path(__file__).parent.parent)

    assert result.returncode == 1
    assert result.stderr.strip() == f"No such file: {tmp_path / 'climb.mov'}"  # no traceback
