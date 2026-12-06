import numpy as np

from climbing.contacts import find_contacts, hold_at, in_hold, limb_contacts
from climbing.holds import Hold

JUG = Hold("jug", 0.4, 0.4, 0.6, 0.6)
CRIMP = Hold("edge", 0.7, 0.1, 0.8, 0.2)
ON_JUG = (0.5, 0.5)
ON_CRIMP = (0.75, 0.15)
OFF = (0.1, 0.9)
NAN = (np.nan, np.nan)


def test_in_hold_centre():
    assert in_hold(ON_JUG, JUG)


def test_in_hold_outside():
    assert not in_hold((0.7, 0.5), JUG)


def test_in_hold_edge_counts():
    assert in_hold((0.4, 0.5), JUG)


def test_in_hold_nan_point():
    assert not in_hold(NAN, JUG)


def test_hold_at_second_hold():
    assert hold_at(ON_CRIMP, [JUG, CRIMP]) == 1


def test_hold_at_no_hold():
    assert hold_at(OFF, [JUG, CRIMP]) is None


# fps=10 and min_seconds=0.3, so a contact needs 3 frames.

def test_find_contacts_one_contact():
    track = [OFF, ON_JUG, ON_JUG, ON_JUG, ON_JUG, ON_JUG, OFF]
    assert find_contacts(track, [JUG], fps=10) == [(0, 1, 6)]


def test_find_contacts_ignores_passing_through():
    track = [OFF, ON_JUG, ON_JUG, OFF]
    assert find_contacts(track, [JUG], fps=10) == []


def test_find_contacts_hold_to_hold_is_two_contacts():
    track = [ON_JUG] * 4 + [ON_CRIMP] * 4
    assert find_contacts(track, [JUG, CRIMP], fps=10) == [(0, 0, 4), (1, 4, 8)]


def test_find_contacts_nan_splits_contact():
    # clean_points fills short gaps first, so a NaN here means a long gap.
    track = [ON_JUG] * 3 + [NAN] + [ON_JUG] * 3
    assert find_contacts(track, [JUG], fps=10) == [(0, 0, 3), (0, 4, 7)]


def test_find_contacts_runs_to_last_frame():
    track = [OFF, OFF, ON_JUG, ON_JUG, ON_JUG]
    assert find_contacts(track, [JUG], fps=10) == [(0, 2, 5)]


def test_limb_contacts_uses_knuckle_midpoint_and_toe():
    points = np.full((3, 33, 2), np.nan)
    # Left pinky and index either side of the jug: only their midpoint is on it.
    points[:, 17] = (0.3, 0.5)
    points[:, 19] = (0.7, 0.5)
    points[:, 32] = ON_CRIMP  # right toe

    contacts = limb_contacts(points, [JUG, CRIMP], fps=10)

    assert contacts == {"left_hand": [(0, 0, 3)], "right_hand": [],
                        "left_foot": [], "right_foot": [(1, 0, 3)]}
