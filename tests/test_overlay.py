import numpy as np

from climbing.overlay import FONT, draw_tips, messages_at, tip_windows, wrap_text
import cv2


def tip(time_s, message="tip"):
    return {"rule": "r", "message": message, "time_s": time_s, "evidence": {}}


# tip_windows / messages_at

def test_timed_tip_shows_for_show_s():
    windows = tip_windows([tip(2.0, "pause")], duration_s=20, show_s=4)

    assert windows == [(2.0, 6.0, "pause")]
    assert messages_at(windows, 1.9) == []
    assert messages_at(windows, 2.0) == ["pause"]
    assert messages_at(windows, 5.9) == ["pause"]
    assert messages_at(windows, 6.0) == []  # the end works like a slice


def test_whole_climb_tip_shows_at_the_end():
    assert tip_windows([tip(None, "arms")], duration_s=20, show_s=4) == [(16.0, 20.0, "arms")]


def test_whole_climb_tip_on_a_short_clip_starts_at_zero():
    assert tip_windows([tip(None)], duration_s=2, show_s=4) == [(0.0, 4.0, "tip")]


def test_overlapping_tips_show_together():
    windows = tip_windows([tip(1.0, "a"), tip(3.0, "b")], duration_s=20, show_s=4)

    assert messages_at(windows, 3.5) == ["a", "b"]


# wrap_text

def test_wrap_text_keeps_lines_inside_the_width():
    text = "Step your feet up first so the hold comes to you, instead of stretching for it."

    lines = wrap_text(text, max_width=200, scale=0.5, thickness=1)

    assert len(lines) > 1
    assert " ".join(lines) == text  # nothing lost or reordered
    for line in lines:
        assert cv2.getTextSize(line, FONT, 0.5, 1)[0][0] <= 200


def test_wrap_text_short_text_is_one_line():
    assert wrap_text("Keep moving.", max_width=500, scale=0.5, thickness=1) == ["Keep moving."]


# draw_tips

def test_draw_tips_darkens_top_and_writes_text():
    frame = np.full((200, 300, 3), 200, np.uint8)  # plain light grey

    draw_tips(frame, ["Keep moving."])

    top, bottom = frame[:20], frame[-20:]
    assert top.min() < 200          # the band was darkened
    assert top.max() > 200          # white text on it
    assert (bottom == 200).all()    # the rest of the climb is untouched


def test_draw_tips_with_nothing_to_say_leaves_frame_alone():
    frame = np.full((200, 300, 3), 200, np.uint8)

    draw_tips(frame, [])

    assert (frame == 200).all()
