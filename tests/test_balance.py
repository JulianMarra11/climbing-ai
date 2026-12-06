import math

import numpy as np
import pytest

from climbing.balance import balance_offsets, support_offset
from climbing.holds import Hold

# On a 100 x 100 frame these are centred at x = 20 and x = 60 pixels.
LEFT_HOLD = Hold("jug", 0.1, 0.1, 0.3, 0.3)
RIGHT_HOLD = Hold("edge", 0.5, 0.7, 0.7, 0.9)


# support_offset

def test_support_offset_inside_span():
    assert support_offset(50, [20, 60]) == 0


def test_support_offset_left_of_span():
    assert support_offset(10, [20, 60]) == -10


def test_support_offset_right_of_span():
    assert support_offset(70, [20, 60]) == 10


def test_support_offset_single_hold():
    assert support_offset(50, [60]) == -10


def test_support_offset_no_support():
    assert math.isnan(support_offset(50, []))


def test_support_offset_unknown_centre_of_mass():
    assert math.isnan(support_offset(math.nan, [20, 60]))


# balance_offsets

def body_at(x, n_frames):
    """Every landmark at (x, 0.5), so the centre of mass is exactly there too."""
    points = np.empty((n_frames, 33, 2))
    points[:] = (x, 0.5)
    return points


def test_balance_offsets_per_frame():
    contacts = {
        "left_hand": [(0, 0, 2)],   # left hold (x=20) on frames 0-1
        "right_foot": [(1, 0, 4)],  # right hold (x=60) on frames 0-3
    }

    offsets = balance_offsets(body_at(0.5, 5), contacts, [LEFT_HOLD, RIGHT_HOLD],
                              100, 100, climber_height=100)

    # Centre of mass at x=50: inside [20, 60], then 10 px left of the right hold
    # alone (0.1 of the height), then no holds at all.
    np.testing.assert_allclose(offsets, [0, 0, -0.1, -0.1, np.nan])


def test_balance_offsets_missing_landmark_is_nan():
    points = body_at(0.5, 1)
    points[0, 7] = np.nan  # left ear: the head segment is centred between the ears
    contacts = {"left_hand": [(0, 0, 1)]}

    offsets = balance_offsets(points, contacts, [LEFT_HOLD], 100, 100, climber_height=100)

    assert np.isnan(offsets[0])


def test_balance_offsets_unknown_height():
    contacts = {"left_hand": [(0, 0, 2)]}

    offsets = balance_offsets(body_at(0.5, 2), contacts, [LEFT_HOLD], 100, 100,
                              climber_height=np.nan)

    assert np.isnan(offsets).all()


def test_balance_offsets_scale_with_height():
    contacts = {"left_hand": [(0, 0, 1)]}  # x=20, centre of mass at x=50

    offsets = balance_offsets(body_at(0.5, 1), contacts, [LEFT_HOLD], 100, 100,
                              climber_height=150)

    assert offsets[0] == pytest.approx(30 / 150)
