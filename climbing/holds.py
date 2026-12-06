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
    See parse_holds for frame_size and errors."""
    return parse_holds(json.loads(Path(path).read_text(encoding="utf-8")), frame_size)


def parse_holds(data, frame_size):
    """Holds from the already-decoded JSON of a labels file (e.g. an upload).

    frame_size is (width, height) in pixels of the video the labels will be used
    with, e.g. extract_poses()["width"] and ["height"]. Labels drawn on an image
    of another size would land in the wrong place, so that raises ValueError,
    as does anything that isn't shaped like a hold_labeler.py file.
    """
    width, height = frame_size
    try:
        image_size = list(data["image_size"])
        holds = []
        for hold in data["holds"]:
            left, top, right, bottom = hold["box_xyxy"]  # ValueError if not exactly 4
            holds.append(Hold(hold["type"], left / width, top / height,
                              right / width, bottom / height))  # TypeError if not numbers
    except (KeyError, TypeError, ValueError):
        raise ValueError("This isn't a hold labels file from hold_labeler.py.") from None
    if image_size != [width, height]:
        drawn_on = "x".join(str(value) for value in image_size)
        raise ValueError(f"These labels were drawn on a {drawn_on} image but the video "
                         f"is {width}x{height}. Label a frame from this video.")
    return holds
