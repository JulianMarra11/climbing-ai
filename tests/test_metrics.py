import numpy as np
import pytest

from climbing.metrics import (SEGMENTS, centre_of_mass, fill_gaps, find_pauses, find_stretches, joint_angle, limb_angles,
                              path_efficiency, path_length, segment_point, smooth, speeds)

nan = np.nan  # shorthand so the test data is easy to read


# fill_gaps

def test_fill_gaps_fills_a_short_gap():
    result = fill_gaps([1, nan, nan, 4])

    # A straight line from 1 to 4 passes through 2 and 3.
    np.testing.assert_allclose(result, [1, 2, 3, 4])


def test_fill_gaps_fills_each_gap_separately():
    result = fill_gaps([0, nan, 2, 2, nan, 0])

    # Each gap uses its own neighbours, not the ends of the whole array.
    np.testing.assert_allclose(result, [0, 1, 2, 2, 1, 0])


def test_fill_gaps_leaves_long_gaps_alone():
    values = [1] + [nan] * 6 + [8]

    result = fill_gaps(values, max_gap=5)

    # Six missing frames is more than max_gap: probably not a glitch, so don't guess.
    np.testing.assert_allclose(result, values)


def test_fill_gaps_fills_a_gap_exactly_max_gap_long():
    result = fill_gaps([0, nan, nan, 3], max_gap=2)

    # "At most max_gap" includes max_gap itself (catches < vs <= mistakes).
    np.testing.assert_allclose(result, [0, 1, 2, 3])


def test_fill_gaps_leaves_gaps_at_the_edges_alone():
    values = [nan, 2, 3, nan]

    result = fill_gaps(values)

    # Nothing before the first gap or after the last one to draw a line to.
    np.testing.assert_allclose(result, values)


def test_fill_gaps_does_not_modify_its_input():
    original = np.array([1, nan, 3])

    fill_gaps(original)

    assert np.isnan(original[1])  # the caller's array still has its gap


# smooth

def test_smooth_keeps_a_constant_signal():
    result = smooth([5, 5, 5, 5])

    np.testing.assert_allclose(result, [5, 5, 5, 5])


def test_smooth_spreads_out_a_spike():
    result = smooth([0, 0, 3, 0, 0], window=3)

    # Each value is the mean of itself and its neighbours: 3 / 3 = 1 near the spike.
    np.testing.assert_allclose(result, [0, 1, 1, 1, 0])


def test_smooth_uses_a_smaller_window_at_the_edges():
    result = smooth([3, 0, 0, 0], window=3)

    # Index 0 only has [3, 0] to average (no value before it), so 1.5, not 1.
    np.testing.assert_allclose(result, [1.5, 1, 0, 0])


def test_smooth_keeps_gaps_and_ignores_them_in_averages():
    result = smooth([2, nan, 4, 6], window=3)

    # A missing frame stays missing; its neighbours average only the real values.
    np.testing.assert_allclose(result, [2, nan, 5, 5])


def slow_smooth(values, window=5):
    """smooth() as it first was: one Python loop step per frame. Kept as the
    reference the fast version must match."""
    values = np.array(values, dtype=float)
    result = np.full(len(values), np.nan)
    half = window // 2
    for i in range(len(values)):
        if not np.isnan(values[i]):
            result[i] = np.nanmean(values[max(0, i - half): i + half + 1])
    return result


@pytest.mark.parametrize("window", [1, 3, 5, 4])  # 4: an even window acts like 5
def test_smooth_matches_the_simple_loop_exactly(window):
    rng = np.random.default_rng(0)
    values = rng.normal(size=500)
    values[rng.random(500) < 0.2] = nan  # missing frames, some in runs
    values[:3] = nan                     # and at both ends
    values[-2:] = nan

    np.testing.assert_array_equal(smooth(values, window), slow_smooth(values, window))


def test_smooth_handles_empty_and_all_missing():
    assert len(smooth([])) == 0
    np.testing.assert_array_equal(smooth([nan, nan, nan]), [nan, nan, nan])


def test_smooth_does_not_modify_its_input():
    original = np.array([0.0, 0.0, 3.0, 0.0, 0.0])

    smooth(original, window=3)

    np.testing.assert_allclose(original, [0, 0, 3, 0, 0])


# centre of mass

def standing_pose():
    """A rough upright climber, facing the camera, as a (33, 2) array of (x, y).
    Remember image y points down: the head has the smallest y."""
    points = np.full((33, 2), 0.5)
    for left, right, y in [
        (7, 8, 0.10),    # ears
        (11, 12, 0.20),  # shoulders
        (13, 14, 0.35),  # elbows
        (15, 16, 0.50),  # wrists
        (17, 18, 0.55),  # pinky knuckles
        (19, 20, 0.55),  # index knuckles
        (23, 24, 0.55),  # hips
        (25, 26, 0.75),  # knees
        (27, 28, 0.95),  # ankles
        (29, 30, 0.97),  # heels
        (31, 32, 0.97),  # toes
    ]:
        points[left] = (0.45, y)
        points[right] = (0.55, y)
    return points


def test_segment_point_quarter_way():
    result = segment_point(np.array([0, 0]), np.array([10, 0]), 0.25)

    np.testing.assert_allclose(result, [2.5, 0])


def test_segment_point_ends():
    start, end = np.array([1, 2]), np.array([3, 6])

    # 0 is the start, 1 is the end: checks the fraction is measured from start.
    np.testing.assert_allclose(segment_point(start, end, 0), [1, 2])
    np.testing.assert_allclose(segment_point(start, end, 1), [3, 6])


def test_segment_masses_add_up_to_the_whole_body():
    # Each SEGMENTS entry is (start_landmarks, end_landmarks, mass, com_fraction).
    total = sum(mass for _start, _end, mass, _fraction in SEGMENTS)

    assert abs(total - 1.0) < 0.001


def test_centre_of_mass_of_a_body_squashed_to_one_point():
    points = np.full((33, 2), [0.3, 0.7])

    np.testing.assert_allclose(centre_of_mass(points), [0.3, 0.7])


def test_centre_of_mass_moves_with_the_body():
    pose = standing_pose()

    before = centre_of_mass(pose)
    after = centre_of_mass(pose + [0.1, -0.2])

    np.testing.assert_allclose(after - before, [0.1, -0.2], atol=1e-9)


def test_centre_of_mass_of_a_symmetric_pose_is_on_the_middle_line():
    pose = standing_pose()

    # standing_pose mirrors every left landmark onto its right partner around x = 0.5.
    assert abs(centre_of_mass(pose)[0] - 0.5) < 1e-9


def test_centre_of_mass_uses_the_de_leva_numbers():
    # Everything at (0, 0) except the left knee, moved to (1, 0).
    points = np.zeros((33, 2))
    points[25] = (1, 0)

    # Only two segments touch the left knee:
    #   left thigh  (hip -> knee):   CoM at 0.4095 of the way, so x = 0.4095,     mass 0.1416
    #   left shank (knee -> ankle):  CoM at 0.4459 of the way, so x = 1 - 0.4459, mass 0.0433
    expected_x = 0.1416 * 0.4095 + 0.0433 * (1 - 0.4459)

    np.testing.assert_allclose(centre_of_mass(points), [expected_x, 0], rtol=1e-3, atol=1e-9)


def test_raising_the_arms_raises_the_centre_of_mass():
    pose = standing_pose()
    arms_up = pose.copy()
    arms_up[13:23, 1] -= 0.4  # elbows, wrists and hands (landmarks 13-22) move up the frame

    # Up the frame means a smaller y.
    assert centre_of_mass(arms_up)[1] < centre_of_mass(pose)[1]


def test_centre_of_mass_is_nan_when_a_needed_landmark_is_missing():
    pose = standing_pose()
    pose[25] = nan  # left knee lost

    assert np.isnan(centre_of_mass(pose)).all()


def test_centre_of_mass_ignores_landmarks_it_does_not_use():
    pose = standing_pose()
    pose[0] = nan  # the nose isn't part of any segment

    assert not np.isnan(centre_of_mass(pose)).any()


def test_centre_of_mass_of_a_clip_matches_one_frame_at_a_time():
    rng = np.random.default_rng(0)
    clip = standing_pose() + rng.normal(scale=0.02, size=(50, 33, 2))  # 50 wobbly frames
    clip[10, 25] = nan  # a frame with a knee missing
    clip[20] = nan      # a frame with no climber at all

    result = centre_of_mass(clip)

    assert result.shape == (50, 2)
    np.testing.assert_array_equal(result, [centre_of_mass(frame) for frame in clip])
    assert np.isnan(result[[10, 20]]).all()


def test_centre_of_mass_of_an_empty_clip():
    assert centre_of_mass(np.empty((0, 33, 2))).shape == (0, 2)


# joint angles

def test_joint_angle_of_a_straight_limb_is_180():
    assert joint_angle([0, 0], [1, 0], [2, 0]) == 180


def test_joint_angle_right_angle():
    np.testing.assert_allclose(joint_angle([0, 0], [1, 0], [1, 1]), 90)


def test_joint_angle_45_degrees():
    np.testing.assert_allclose(joint_angle([1, 0], [0, 0], [1, 1]), 45)


def test_joint_angle_fully_folded_is_0():
    # Wrist back on top of the shoulder.
    np.testing.assert_allclose(joint_angle([0, 0], [1, 0], [0, 0]), 0, atol=1e-6)


def test_joint_angle_does_not_care_which_end_comes_first():
    a, b, c = [0.2, 0.1], [0.5, 0.5], [0.9, 0.4]

    np.testing.assert_allclose(joint_angle(a, b, c), joint_angle(c, b, a))


def test_joint_angle_is_nan_when_a_point_is_missing():
    assert np.isnan(joint_angle([0, 0], [nan, nan], [2, 0]))


def test_joint_angle_is_nan_for_a_zero_length_limb():
    # Elbow exactly on the shoulder: there's no direction, so no angle.
    assert np.isnan(joint_angle([1, 1], [1, 1], [2, 0]))


def test_limb_angles_of_a_straight_standing_pose():
    angles = limb_angles(standing_pose(), width=1000, height=1000)

    assert set(angles) == {"left_elbow", "right_elbow", "left_knee", "right_knee"}
    for name, angle in angles.items():
        np.testing.assert_allclose(angle, 180, err_msg=name)


def test_limb_angles_sees_a_bent_left_arm():
    pose = standing_pose()
    # Left elbow is at (0.45, 0.35) below the shoulder; swing the wrist out sideways.
    pose[15] = (0.60, 0.35)

    angles = limb_angles(pose, width=1000, height=1000)

    np.testing.assert_allclose(angles["left_elbow"], 90)
    np.testing.assert_allclose(angles["right_elbow"], 180)


def test_limb_angles_measures_in_pixels_not_fractions():
    # Landmarks are fractions of the frame, but a portrait video is twice as tall as
    # it is wide, so 0.1 of the height is twice as many pixels as 0.1 of the width.
    pose = standing_pose()
    pose[11] = (0.5, 0.4)  # left shoulder
    pose[13] = (0.5, 0.5)  # left elbow
    pose[15] = (0.6, 0.6)  # left wrist: 135 degrees if you (wrongly) use fractions

    angles = limb_angles(pose, width=1000, height=2000)

    # In pixels the wrist is 100 px right and 200 px down: 180 - atan(100/200).
    np.testing.assert_allclose(angles["left_elbow"], 180 - np.degrees(np.arctan(0.5)))


# speed and pauses

def test_speeds_of_a_still_point_are_zero():
    result = speeds([[5, 5], [5, 5], [5, 5]], fps=30)

    # Frame 0 has no previous frame to compare with, so its speed is unknown.
    np.testing.assert_allclose(result, [nan, 0, 0])


def test_speeds_in_units_per_second():
    # Each frame moves 3 right and 4 down: 5 units per frame (a 3-4-5 triangle).
    result = speeds([[0, 0], [3, 4], [6, 8]], fps=10)

    # 5 units per frame x 10 frames per second = 50 units per second.
    np.testing.assert_allclose(result, [nan, 50, 50])


def test_speeds_unknown_around_a_missing_point():
    result = speeds([[0, 0], [nan, nan], [2, 0], [3, 0]], fps=1)

    # Frames 1 and 2 both need the missing point.
    np.testing.assert_allclose(result, [nan, nan, nan, 1])


FPS = 10  # with min_seconds=0.5, a pause must last at least 5 frames


def test_find_stretches_of_true():
    condition = [False, True, True, True, False, True]

    # min 2 frames: the first stretch counts, the single True at the end doesn't.
    assert find_stretches(condition, fps=10, min_seconds=0.2) == [(1, 4)]


def test_find_stretches_runs_to_the_end():
    assert find_stretches([False, True, True], fps=10, min_seconds=0.2) == [(1, 3)]


def test_find_pauses_whole_clip_still():
    assert find_pauses([0.0] * 8, fps=FPS, threshold=1) == [(0, 8)]


def test_find_pauses_ignores_a_short_stop():
    stop_4_frames = [9, 0, 0, 0, 0, 9, 9]

    assert find_pauses(stop_4_frames, fps=FPS, threshold=1) == []


def test_find_pauses_counts_a_stop_exactly_min_seconds_long():
    stop_5_frames = [9, 0, 0, 0, 0, 0, 9]

    # (start, end) works like a slice: frames 1 to 5, stopping before 6.
    assert find_pauses(stop_5_frames, fps=FPS, threshold=1) == [(1, 6)]


def test_find_pauses_finds_each_pause():
    speeds_ = [0] * 5 + [9] * 3 + [0] * 6

    assert find_pauses(speeds_, fps=FPS, threshold=1) == [(0, 5), (8, 14)]


def test_find_pauses_threshold_is_strictly_below():
    assert find_pauses([1.0] * 8, fps=FPS, threshold=1) == []


def test_find_pauses_unknown_speed_breaks_a_pause():
    # A tracking dropout in the middle: we can't claim the climber was still through it.
    speeds_ = [0, 0, 0, nan, 0, 0, 0]

    assert find_pauses(speeds_, fps=FPS, threshold=1) == []


def test_find_pauses_uses_min_seconds():
    assert find_pauses([0] * 3 + [9], fps=FPS, threshold=1, min_seconds=0.3) == [(0, 3)]


# path efficiency

def test_path_length_adds_up_each_step():
    # 5 (a 3-4-5 triangle) then 10 straight down.
    assert path_length([[0, 0], [3, 4], [3, 14]]) == 15


def test_path_length_joins_across_missing_points():
    # Tracking dropped out in the middle: count the straight jump across the gap.
    assert path_length([[0, 0], [nan, nan], [3, 4]]) == 5


def test_path_length_of_a_single_point_is_0():
    assert path_length([[1, 1], [nan, nan]]) == 0


def test_path_efficiency_of_a_straight_line_is_1():
    np.testing.assert_allclose(path_efficiency([[0, 0], [1, 1], [2, 2], [5, 5]]), 1)


def test_path_efficiency_of_a_detour():
    # Over 3 then up 4 is 7 travelled, but the start and end are only 5 apart.
    np.testing.assert_allclose(path_efficiency([[0, 0], [3, 0], [3, 4]]), 5 / 7)


def test_path_efficiency_zigzag_is_worse_than_straight():
    straight = [[0, 0], [0, 1], [0, 2], [0, 3]]
    zigzag = [[0, 0], [1, 1], [-1, 2], [0, 3]]

    assert path_efficiency(zigzag) < path_efficiency(straight)


def test_path_efficiency_of_a_round_trip_is_0():
    # Climbed up and back down to the start: lots of movement, no progress.
    np.testing.assert_allclose(path_efficiency([[0, 0], [0, 5], [0, 0]]), 0)


def test_path_efficiency_is_nan_when_nothing_moved():
    # 0 / 0: no path to judge.
    assert np.isnan(path_efficiency([[2, 2], [2, 2], [2, 2]]))
