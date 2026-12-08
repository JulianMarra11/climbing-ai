"""Is the climber's centre of mass over their base of support?

On the ground the base of support is the polygon under your feet. On a wall it's
the shape made by every hold you're touching, but a 2D "is the centre of mass inside
the polygon" test would say yes nearly all the time (hands above, feet below). What
pulls you off the wall is gravity, which acts straight down: if your centre of mass
is to the left or right of every hold you're on, you swing open like a door ("barn
door"). So we check the polygon's horizontal span, the range of x between its
leftmost and rightmost points. Assumes the camera is level (on a tripod).
"""
import math

import numpy as np

from climbing.metrics import centre_of_mass
from climbing.moves import hold_centre


def support_offset(com_x, support_xs):
    """How far com_x is outside the span of support_xs (same units as the inputs).
    0 when inside, negative when left of it, positive when right of it.
    NaN with no support or an unknown centre of mass."""
    if not support_xs or math.isnan(com_x):
        return math.nan
    nearest = min(max(com_x, min(support_xs)), max(support_xs))  # clamp into the span
    return com_x - nearest


def balance_offsets(points, contacts, holds, width, height, climber_height):
    """support_offset for every frame, as a fraction of climber_height (pixels).

    points: (n_frames, 33, 2) landmark fractions. contacts: from limb_contacts.
    Supports are the centres of the holds being touched, which are steadier than
    the limbs' own landmarks. Returns an array of n_frames: NaN where nothing is
    touching a hold, the centre of mass is unknown, or the height is unknown.
    """
    points = np.asarray(points, dtype=float)
    offsets = np.full(len(points), np.nan)
    if not climber_height > 0:  # also catches NaN
        return offsets
    support = [[] for _ in points]  # x of every touched hold, per frame
    for limb_contacts in contacts.values():
        for hold, start, end in limb_contacts:
            x = hold_centre(holds[hold], width, height)[0]
            for frame in range(start, end):
                support[frame].append(x)
    com_x = centre_of_mass(points)[:, 0] * width  # every frame at once
    for frame, supports in enumerate(support):
        offsets[frame] = support_offset(com_x[frame], supports) / climber_height
    return offsets
