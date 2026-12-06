import json

import pytest

from climbing.holds import Hold, load_holds, parse_holds


def write_labels(path, image_size, holds):
    """Write a labels file shaped like the ones hold_labeler.py saves."""
    path.write_text(json.dumps({"photo": "climb-first-frame.png",
                                "image_size": image_size, "holds": holds}))
    return path


def test_load_holds_converts_pixels_to_fractions(tmp_path):
    labels = write_labels(tmp_path / "labels.json", [200, 100], [
        {"type": "jug", "box_xyxy": [20, 10, 60, 30]},
        {"type": "sloper", "box_xyxy": [100, 50, 200, 100]},
    ])

    holds = load_holds(labels, (200, 100))

    assert holds == [
        Hold(type="jug", left=0.1, top=0.1, right=0.3, bottom=0.3),
        Hold(type="sloper", left=0.5, top=0.5, right=1.0, bottom=1.0),
    ]


def test_load_holds_with_no_holds(tmp_path):
    labels = write_labels(tmp_path / "labels.json", [200, 100], [])

    assert load_holds(labels, (200, 100)) == []


def test_load_holds_rejects_labels_from_another_size(tmp_path):
    labels = write_labels(tmp_path / "labels.json", [1920, 1080], [
        {"type": "jug", "box_xyxy": [0, 0, 10, 10]},
    ])

    with pytest.raises(ValueError, match="1920x1080"):
        load_holds(labels, (1080, 1920))  # same video, but filmed upright


@pytest.mark.parametrize("data", [
    {"holds": []},                                                    # no image_size
    {"image_size": [200, 100], "holds": [{"box_xyxy": [0, 0, 1, 1]}]},  # no type
    {"image_size": [200, 100], "holds": [{"type": "jug", "box_xyxy": [0, 0, 1]}]},
    {"image_size": [200, 100], "holds": [{"type": "jug", "box_xyxy": ["a", 0, 1, 1]}]},
    ["not", "a", "dict"],
])
def test_parse_holds_rejects_files_that_arent_labels(data):
    with pytest.raises(ValueError, match="isn't a hold labels file"):
        parse_holds(data, (200, 100))
