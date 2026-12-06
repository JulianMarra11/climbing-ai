"""Load the hold boxes saved by hold_labeler.py, in the same units as pose landmarks."""
import json
from pathlib import Path
from typing import NamedTuple


class Hold(NamedTuple):
    """One labelled hold. The box edges are fractions (0 to 1) of the frame's width
    and height, like Landmark.x and Landmark.y, so the two can be compared directly."""
    type: str
    left: float
    top: float
    right: float
    bottom: float


def load_holds(path, frame_size):
    """Read a <frame>.holds.json file and return its holds as a list of Hold.

    frame_size is (width, height) in pixels of the video the labels will be used
    with, e.g. extract_poses()["width"] and ["height"]. Labels drawn on an image
    of another size would land in the wrong place, so that raises ValueError.
    """
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    width, height = frame_size
    if list(data["image_size"]) != [width, height]:
        raise ValueError(
            f"These labels were drawn on a {data['image_size'][0]}x{data['image_size'][1]} "
            f"image but the video is {width}x{height}. Label a frame from this video.")
    holds = []
    for hold in data["holds"]:
        left, top, right, bottom = hold["box_xyxy"]
        holds.append(Hold(hold["type"], left / width, top / height,
                          right / width, bottom / height))
    return holds
