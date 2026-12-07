"""Grab still frames from a climbing video, e.g. to label holds on."""
from pathlib import Path

import cv2

from climbing.pose import VideoError


def export_first_frame(video, output=None):
    """Save the first frame of a video as a PNG and return its path.

    The default name is "<video>-first-frame.png" next to the video. The PNG has
    exactly the pixels that pose detection sees (same size, same rotation), so hold
    boxes drawn on it line up with every frame of a tripod clip.
    """
    video = Path(video)
    output = Path(output) if output else video.with_name(video.stem + "-first-frame.png")
    if not video.is_file():
        # Without this, OpenCV just "can't read" it and we'd blame the video format.
        raise FileNotFoundError(f"No such file: {video}")
    cap = cv2.VideoCapture(str(video))
    try:
        ok, image = cap.read()
    finally:
        cap.release()
    if not ok:
        raise VideoError("Could not read a frame from this clip. Try exporting it as an MP4.")
    if not cv2.imwrite(str(output), image):
        raise OSError(f"Could not save the frame to {output}")
    return output


if __name__ == "__main__":
    import sys
    if len(sys.argv) != 2:
        sys.exit("Usage: python -m climbing.frames path/to/climb.mov")
    try:
        print(f"Saved {export_first_frame(Path(sys.argv[1]).expanduser())}")
    except (ValueError, OSError, cv2.error) as error:
        sys.exit(str(error))  # one clear line instead of a traceback
