import json

import numpy as np

import climbing.summary

from climbing.holds import Hold
from climbing.summary import (climb_window, only_the_climb, poses_to_points, summarize, summarize_clip,
                              summarize_route)

nan = np.nan


def upright_climber(height_up=0.0):
    """33 landmark (x, y) fractions for an upright climber with straight arms and
    legs, shifted up the frame by height_up. Torso is 0.35 of the frame tall."""
    points = np.full((33, 2), 0.5)
    for left, right, y in [(7, 8, 0.10), (11, 12, 0.20), (13, 14, 0.35), (15, 16, 0.50),
                           (17, 18, 0.55), (19, 20, 0.55), (23, 24, 0.55), (25, 26, 0.75),
                           (27, 28, 0.95), (29, 30, 0.97), (31, 32, 0.97)]:
        points[left] = (0.45, y)
        points[right] = (0.55, y)
    points[:, 1] -= height_up
    return points


def as_pose(index, points, visibility=1.0):
    landmarks = [{"x": x, "y": y, "z": 0.0, "visibility": visibility, "presence": 1.0}
                 for x, y in points]
    return {"index": index, "t_ms": index * 100, "landmarks": landmarks}


def climb_then_rest(width=1000, height=1000):
    """10 fps: 2 s moving steadily up the frame, then 2 s holding still."""
    # 0.02 of the frame per frame is 0.2 per second, about 0.57 torso lengths per second.
    heights = [0.02 * i for i in range(20)] + [0.38] * 20
    poses = [as_pose(i, upright_climber(h)) for i, h in enumerate(heights)]
    return {"fps": 10.0, "width": width, "height": height, "poses": poses}


def test_poses_to_points_places_each_landmark():
    pose = as_pose(0, [(0.1, 0.2)] * 33)

    points = poses_to_points([pose])

    assert points.shape == (1, 33, 2)
    np.testing.assert_allclose(points[0, 5], [0.1, 0.2])


def test_poses_to_points_marks_missing_and_unsure_frames():
    no_climber = {"index": 0, "t_ms": 0, "landmarks": None}
    unsure = as_pose(1, [(0.1, 0.2)] * 33, visibility=0.3)

    points = poses_to_points([no_climber, unsure], min_visibility=0.5)

    assert np.isnan(points).all()


def test_summary_of_a_climb_then_a_rest():
    summary = summarize(climb_then_rest())

    assert summary["duration_s"] == 4
    assert summary["torso_length_px"] == 350
    # The climb goes straight up, so the centre of mass takes a direct path.
    assert summary["path_efficiency"] > 0.95
    # Exactly one pause, starting around when the climber stops at 2 s.
    [pause] = summary["pauses"]
    assert 1.8 <= pause["start_s"] <= 2.4
    assert pause["end_s"] == 4
    # Arms are straight the whole time.
    assert summary["straight_arm_share"] == {"left": 1, "right": 1}


def test_summary_does_not_depend_on_video_resolution():
    small = summarize(climb_then_rest(width=500, height=500))
    big = summarize(climb_then_rest(width=2000, height=2000))

    # Measuring in torso lengths cancels out the pixel size.
    for key in ("average_speed", "path_efficiency", "pauses", "time_paused_s"):
        assert small[key] == big[key], key


def test_summary_counts_bent_arms():
    clip = climb_then_rest()
    for pose in clip["poses"][:20]:
        # Swing the left wrist out to the side of the elbow: a 90 degree bend.
        pose["landmarks"][15]["x"] = 0.60
        pose["landmarks"][15]["y"] = pose["landmarks"][13]["y"]

    summary = summarize(clip)

    # Bent for the first half of the clip (smoothing blurs the switch by a frame or two).
    assert 0.4 <= summary["straight_arm_share"]["left"] <= 0.6
    assert summary["straight_arm_share"]["right"] == 1


def test_summary_without_a_climber_is_all_unknown():
    poses = [{"index": i, "t_ms": i * 100, "landmarks": None} for i in range(10)]

    summary = summarize({"fps": 10.0, "width": 1000, "height": 1000, "poses": poses})

    assert summary == {
        "duration_s": 1,
        "torso_length_px": None,
        "average_speed": None,
        "path_efficiency": None,
        "pauses": [],
        "time_paused_s": 0,
        "straight_arm_share": {"left": None, "right": None},
    }


def test_summary_is_valid_json():
    clip = climb_then_rest()
    clip["poses"][5]["landmarks"] = None  # a dropout, so some values are NaN inside

    # allow_nan=False makes json fail on NaN, which browsers can't parse.
    json.dumps(summarize(clip), allow_nan=False)


def test_summarize_route_on_a_still_climber():
    # 1 s of upright_climber on a 1000 x 1000 frame. Knuckles at x 0.45 / 0.55,
    # y 0.55; toes at x 0.45 / 0.55, y 0.97.
    clip = {"fps": 10.0, "width": 1000, "height": 1000,
            "poses": [as_pose(i, upright_climber()) for i in range(10)]}
    holds = [Hold("jug", 0.40, 0.50, 0.48, 0.60),     # left hand
             Hold("edge", 0.52, 0.50, 0.60, 0.60),    # right hand
             Hold("volume", 0.40, 0.95, 0.60, 1.00)]  # both feet

    route = summarize_route(clip, holds)

    # Shin 200 + thigh 200 + trunk 350 px is 0.779 of standing height.
    assert route["climber_height_px"] == round(750 / 0.779, 1)
    assert route["moves"] == [
        {"limb": limb, "hold": hold, "hold_type": kind, "from_hold": None,
         "start_s": 0, "end_s": 1, "reach": None}
        for limb, hold, kind in [("left_hand", 0, "jug"), ("right_hand", 1, "edge"),
                                 ("left_foot", 2, "volume"), ("right_foot", 2, "volume")]]
    # Symmetric body, so the centre of mass is at x=0.5, between the holds.
    assert route["off_balance_share"] == 0
    assert route["path_efficiency"] is None  # no hand went from one hold to another
    assert route["off_balance"] == []
    json.dumps(route)  # no NaN or numpy types that would break the API response


def test_summarize_route_finds_barn_door():
    # Same still climber, but only the left hand and left foot are on holds, and
    # those holds' centres are at x=0.39: the centre of mass (x=0.5) hangs to the right.
    clip = {"fps": 10.0, "width": 1000, "height": 1000,
            "poses": [as_pose(i, upright_climber()) for i in range(10)]}
    holds = [Hold("jug", 0.30, 0.50, 0.48, 0.60),
             Hold("edge", 0.30, 0.95, 0.48, 1.00)]

    route = summarize_route(clip, holds)

    assert route["off_balance_share"] == 1
    assert route["off_balance"] == [{"start_s": 0, "end_s": 1, "side": "right",
                                     "max_offset": round(110 / (750 / 0.779), 3)}]


# The climb window. upright_climber's toes are at y=0.97, so on this mat box when
# standing, and above it once the climber is 0.3 of the frame up the wall.
MAT = Hold("ground", 0.0, 0.9, 1.0, 1.0)
JUG = Hold("jug", 0.4, 0.2, 0.6, 0.3)


def walk_climb_walk(before=5, climbing=20, after=5):
    """10 fps: standing on the mat, then up the wall, then back down."""
    heights = [0.0] * before + [0.3] * climbing + [0.0] * after
    return np.array([upright_climber(h) for h in heights])


def test_climb_window_needs_a_ground_box():
    assert climb_window(walk_climb_walk(), [JUG], fps=10) is None


def test_climb_window_from_leaving_the_ground_to_landing():
    assert climb_window(walk_climb_walk(), [JUG, MAT], fps=10) == (5, 25)


def test_climb_window_ends_at_the_top_out():
    # The hands are on JUG for the whole climb (knuckles at y 0.25), then the
    # climber drops: off the hold but still in the air for 0.5 s before landing.
    heights = [0.0] * 5 + [0.3] * 20 + [0.15] * 5 + [0.0] * 5
    points = np.array([upright_climber(h) for h in heights])

    assert climb_window(points, [JUG, MAT], fps=10) == (5, 25)  # not (5, 30)


def test_climb_window_ignores_a_hop():
    # 0.5 s off the ground is under MIN_CLIMB_S.
    assert climb_window(walk_climb_walk(climbing=5), [MAT], fps=10) is None


def test_climb_window_survives_a_tracking_gap():
    points = walk_climb_walk(climbing=23)
    points[15:18] = nan  # climber lost for 0.3 s mid-climb

    # Two off-ground stretches either side of the gap: the climb runs first to last.
    assert climb_window(points, [MAT], fps=10) == (5, 28)


def test_only_the_climb_blanks_the_rest_and_keeps_times():
    poses = [as_pose(i, frame) for i, frame in enumerate(walk_climb_walk())]
    clip = {"fps": 10.0, "width": 1000, "height": 1000, "poses": poses}

    climb, window = only_the_climb(clip, [MAT])

    # (4, 26), not (5, 25): the points are smoothed first, which blurs the jump
    # off the mat by a frame at each end.
    assert window == (4, 26)
    assert [pose["landmarks"] is not None for pose in climb["poses"]] == \
        [False] * 4 + [True] * 22 + [False] * 4
    assert [pose["t_ms"] for pose in climb["poses"]] == [pose["t_ms"] for pose in poses]
    assert clip["poses"][0]["landmarks"] is not None  # the caller's clip is untouched


def test_only_the_climb_without_ground_returns_the_clip():
    clip = {"fps": 10.0, "width": 1000, "height": 1000,
            "poses": [as_pose(i, upright_climber()) for i in range(3)]}

    assert only_the_climb(clip, [JUG]) == (clip, None)


def test_summarize_clip_without_holds_is_just_metrics():
    assert summarize_clip(climb_then_rest()).keys() == {"metrics"}


def test_summarize_clip_reports_the_climb(monkeypatch):
    poses = [as_pose(i, frame) for i, frame in enumerate(walk_climb_walk())]
    clip = {"fps": 10.0, "width": 1000, "height": 1000, "poses": poses}
    seen = {}

    def spy_summarize(clip):
        seen["with_pose"] = sum(pose["landmarks"] is not None for pose in clip["poses"])
        return {}

    monkeypatch.setattr(climbing.summary, "summarize", spy_summarize)

    summary = summarize_clip(clip, [JUG, MAT])

    # Starts at 0.4 s (smoothed, as above) and ends at the top-out: smoothing also
    # pulls the knuckles off JUG's edge at 2.3 s, before the feet land at 2.6 s.
    assert summary["route"]["climb"] == {"start_s": 0.4, "end_s": 2.3}
    assert seen["with_pose"] == 19  # the metrics only saw the climb, not all 30 frames


def test_summarize_route_path_efficiency_against_the_holds():
    # 1 s on the start hold, then the whole body moves 0.2 of the frame straight up
    # and the left hand takes the next hold, 200 px above.
    heights = [0.0] * 10 + [0.2] * 10
    clip = {"fps": 10.0, "width": 1000, "height": 1000,
            "poses": [as_pose(i, upright_climber(h)) for i, h in enumerate(heights)]}
    holds = [Hold("jug", 0.40, 0.50, 0.50, 0.60),   # left knuckles at y 0.55
             Hold("jug", 0.40, 0.30, 0.50, 0.40)]   # left knuckles at y 0.35

    route = summarize_route(clip, holds)

    # Hips went 200 px straight up and the holds are 200 px apart: no wasted movement.
    assert route["path_efficiency"] == 1
