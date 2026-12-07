import numpy as np
import pytest

from climbing.holds import Hold
from climbing.metrics import climber_height
from climbing.moves import hand_route_length, hold_centre, move_sequence

# Three holds on a 100 x 100 frame, centred at (20, 80), (20, 50) and (60, 80) pixels.
HOLDS = [
    Hold("jug", 0.1, 0.7, 0.3, 0.9),
    Hold("edge", 0.1, 0.4, 0.3, 0.6),
    Hold("sloper", 0.5, 0.7, 0.7, 0.9),
]


def standing_pose():
    """One frame: ankles at y=0.9, knees 0.7, hips 0.5, shoulders 0.2."""
    points = np.full((1, 33, 2), np.nan)
    for ankle, knee, hip, shoulder, x in [(27, 25, 23, 11, 0.45), (28, 26, 24, 12, 0.55)]:
        points[0, ankle] = (x, 0.9)
        points[0, knee] = (x, 0.7)
        points[0, hip] = (x, 0.5)
        points[0, shoulder] = (x, 0.2)
    return points


# climber_height

def test_climber_height_from_shin_thigh_and_trunk():
    # On a 100 x 100 frame: shin 20 + thigh 20 + trunk 30 = 70 px of the 0.779 they cover.
    assert climber_height(standing_pose(), 100, 100) == pytest.approx(70 / 0.779)


def test_climber_height_ignores_one_bad_frame():
    good = standing_pose()
    bad = standing_pose()
    bad[0, 25] = (0.45, 0.1)  # left knee flung far away for one frame
    points = np.concatenate([good, good, bad])

    assert climber_height(points, 100, 100) == pytest.approx(70 / 0.779)


def test_climber_height_ignores_foreshortened_frames():
    straight = standing_pose()
    towards_camera = standing_pose()
    for ankle, knee in [(27, 25), (28, 26)]:
        towards_camera[0, ankle, 1] = 0.8   # shin looks 15 long instead of 20
        towards_camera[0, knee, 1] = 0.65   # thigh looks 15 long instead of 20
    points = np.concatenate([straight, straight, towards_camera, towards_camera])

    # Half the frames look short. The median would land between short and true
    # (shin + thigh 35 instead of 40); a high percentile still finds the true length.
    assert climber_height(points, 100, 100) == pytest.approx(70 / 0.779)


def test_climber_height_unknown_without_legs():
    points = standing_pose()
    points[0, 25:29] = np.nan  # both knees and ankles missing

    assert np.isnan(climber_height(points, 100, 100))


# move_sequence

def test_hold_centre_in_pixels():
    assert hold_centre(HOLDS[0], 100, 100) == pytest.approx((20, 80))


def test_move_sequence_orders_moves_and_measures_reach():
    contacts = {
        "left_hand": [(0, 0, 10), (1, 15, 30)],  # jug -> edge: 30 px up
        "right_foot": [(2, 5, 40)],
    }

    moves = move_sequence(contacts, HOLDS, 100, 100, climber_height=150)

    assert [(move["limb"], move["start"]) for move in moves] == [
        ("left_hand", 0), ("right_foot", 5), ("left_hand", 15)]
    assert moves[0]["from_hold"] is None and moves[0]["reach"] is None
    assert moves[2]["from_hold"] == 0
    assert moves[2]["reach"] == pytest.approx(30 / 150)


def test_move_sequence_reach_is_diagonal_distance():
    contacts = {"right_hand": [(1, 0, 5), (2, 10, 20)]}  # (20, 50) -> (60, 80): 3-4-5 triangle

    moves = move_sequence(contacts, HOLDS, 100, 100, climber_height=100)

    assert moves[1]["reach"] == pytest.approx(0.5)


def test_move_sequence_unknown_height_gives_no_reach():
    contacts = {"left_hand": [(0, 0, 10), (1, 15, 30)]}

    moves = move_sequence(contacts, HOLDS, 100, 100, climber_height=np.nan)

    assert moves[1]["from_hold"] == 0
    assert moves[1]["reach"] is None


# hand_route_length (HOLDS centres: 0 at (20, 80), 1 at (20, 50), 2 at (60, 80))

def hand(limb, hold, start):
    return {"limb": limb, "hold": hold, "start": start}


def test_hand_route_length_follows_the_hands():
    moves = [hand("left_hand", 0, 0), hand("right_hand", 1, 5), hand("left_hand", 2, 9)]

    # (20, 80) -> (20, 50) is 30 px, then (20, 50) -> (60, 80) is 50 px.
    assert hand_route_length(moves, HOLDS, 100, 100) == pytest.approx(80)


def test_hand_route_length_skips_matching_and_feet():
    moves = [hand("left_hand", 0, 0), hand("right_hand", 0, 2),   # matched on hold 0
             hand("left_foot", 2, 3),                              # feet don't count
             hand("left_hand", 1, 6), hand("left_hand", 1, 9)]     # re-grip on hold 1

    assert hand_route_length(moves, HOLDS, 100, 100) == pytest.approx(30)


def test_hand_route_length_one_hold_is_zero():
    assert hand_route_length([hand("left_hand", 0, 0)], HOLDS, 100, 100) == 0
