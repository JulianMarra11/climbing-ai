"""Turn a clip's per-frame poses into a handful of coaching numbers."""
import numpy as np

from climbing.balance import balance_offsets
from climbing.contacts import LIMBS, in_hold, limb_contacts
from climbing.metrics import (centre_of_mass, climber_height, fill_gaps, find_pauses, find_stretches, limb_angles,
                              path_efficiency, path_length, smooth, speeds)
from climbing.moves import hand_route_length, move_sequence

# Keep MediaPipe's guesses for hidden points (a foot behind a leg, say). The centre of
# mass needs every point, and dropping the whole frame whenever one is hidden lost
# half of a real climb, which threw path efficiency off badly.
MIN_VISIBILITY = 0.0
PAUSE_SPEED = 0.25    # torso lengths per second; slower than this counts as still
STRAIGHT_ARM = 150    # degrees; an elbow at least this open counts as a straight arm
OFF_BALANCE = 0.05    # of climber height; centre of mass further than this beside the holds
OFF_BALANCE_S = 0.5   # seconds; shorter is just swinging through a move
GROUND = "ground"     # hold type for a box drawn over the mat
MIN_CLIMB_S = 1.0     # seconds off the ground; shorter is a step or a hop, not climbing

SHOULDERS, HIPS = [11, 12], [23, 24]


def poses_to_points(poses, min_visibility=MIN_VISIBILITY):
    """A (frames, 33, 2) array of landmark (x, y) fractions, NaN where there was
    no climber or MediaPipe wasn't sure about that point."""
    points = np.full((len(poses), 33, 2), np.nan)
    for i, pose in enumerate(poses):
        for j, mark in enumerate(pose["landmarks"] or []):
            if mark["visibility"] >= min_visibility:
                points[i, j] = mark["x"], mark["y"]
    return points


def clean_points(points):
    """fill_gaps then smooth every landmark's x and y track."""
    cleaned = np.empty_like(points)
    for landmark in range(points.shape[1]):
        for axis in range(2):
            cleaned[:, landmark, axis] = smooth(fill_gaps(points[:, landmark, axis]))
    return cleaned


def climb_window(points, holds, fps):
    """The (start, end) frames of the actual climb, or None when no "ground" hold
    was labelled or the climber never left it.

    It starts when the feet first leave the ground and ends at the top-out: the
    last time a hand lets go of a hold, or the last time the feet come back down,
    whichever is first, so dropping or down-climbing off the top doesn't count.
    A frame is off the ground when at least one foot is seen and no seen foot is
    in a ground box. Stretches under MIN_CLIMB_S (a walking stride, a hop) don't count.
    """
    ground = [hold for hold in holds if hold.type == GROUND]
    if not ground:
        return None
    feet = np.stack([points[:, list(LIMBS[foot])].mean(axis=1)
                     for foot in ("left_foot", "right_foot")], axis=1)  # (frames, 2, 2)
    off = []
    for frame_feet in feet:
        seen = [foot for foot in frame_feet if not np.isnan(foot).any()]
        on_ground = any(in_hold(foot, box) for foot in seen for box in ground)
        off.append(bool(seen) and not on_ground)
    stretches = find_stretches(off, fps, MIN_CLIMB_S)
    if not stretches:
        return None
    # First to last, so a foot dab or a tracking gap mid-climb doesn't split it.
    start, end = stretches[0][0], stretches[-1][1]
    wall = [hold for hold in holds if hold.type != GROUND]
    contacts = limb_contacts(points, wall, fps)
    hand_ends = [contact_end for hand in ("left_hand", "right_hand")
                 for _, _, contact_end in contacts[hand]]
    if hand_ends:
        end = min(end, max(hand_ends))
    return start, end


def only_the_climb(clip, holds):
    """(clip, window): a copy of clip with no pose outside climb_window, so walking
    in, standing at the start and getting down don't count. Frames are blanked
    rather than cut, so every time still matches the video. Without a window the
    clip comes back unchanged."""
    points = clean_points(poses_to_points(clip["poses"]))
    window = climb_window(points, holds, clip["fps"])
    if window is None:
        return clip, None
    start, end = window
    poses = [pose if start <= i < end else {**pose, "landmarks": None}
             for i, pose in enumerate(clip["poses"])]
    return {**clip, "poses": poses}, window


def summarize_clip(clip, holds=None):
    """Everything the rules read: {"metrics": ...}, plus "route" when holds (from
    parse_holds) are given. With a "ground" hold, both cover only the climb, and
    route["climb"] says when that was."""
    if holds is None:
        return {"metrics": summarize(clip)}
    clip, window = only_the_climb(clip, holds)
    route = summarize_route(clip, holds)
    fps = clip["fps"]
    route["climb"] = None if window is None else {
        "start_s": _number(window[0] / fps, 2), "end_s": _number(window[1] / fps, 2)}
    return {"metrics": summarize(clip), "route": route}


def summarize(clip):
    """Coaching numbers for a clip from extract_poses. Anything that can't be
    worked out (say, the climber was never found) is None."""
    fps, width, height = clip["fps"], clip["width"], clip["height"]
    points = clean_points(poses_to_points(clip["poses"]))
    pixels = points * [width, height]

    # Measure distances in torso lengths, so they mean the same thing whether the
    # climber fills the frame or is tiny at the top of the wall.
    torsos = np.linalg.norm(pixels[:, SHOULDERS].mean(axis=1) - pixels[:, HIPS].mean(axis=1), axis=1)
    if np.isnan(torsos).all():
        torso = np.nan
        com = np.full((len(points), 2), np.nan)
    else:
        torso = np.nanmedian(torsos)
        com = np.array([centre_of_mass(frame) for frame in pixels])
    speed = speeds(com, fps) / torso
    pauses = find_pauses(speed, fps, PAUSE_SPEED)

    elbows = {side: np.array([limb_angles(frame, width, height)[f"{side}_elbow"] for frame in points])
              for side in ("left", "right")}

    return {
        "duration_s": _number(len(points) / fps, 2),
        "torso_length_px": _number(torso, 1),
        "average_speed": _number(_nanmean(speed), 3),
        "path_efficiency": _number(path_efficiency(com), 3),
        "pauses": [{"start_s": _number(start / fps, 2), "end_s": _number(end / fps, 2)}
                   for start, end in pauses],
        "time_paused_s": _number(sum(end - start for start, end in pauses) / fps, 2),
        "straight_arm_share": {side: _number(_share(angles >= STRAIGHT_ARM, angles), 3)
                               for side, angles in elbows.items()},
    }


def summarize_route(clip, holds):
    """Moves and balance for a clip from extract_poses on a wall labelled with holds
    (from parse_holds). Holds are referred to by their index in that list."""
    fps, width, height = clip["fps"], clip["width"], clip["height"]
    points = clean_points(poses_to_points(clip["poses"]))
    body_height = climber_height(points, width, height)
    contacts = limb_contacts(points, holds, fps)
    moves = move_sequence(contacts, holds, width, height, body_height)
    offsets = balance_offsets(points, contacts, holds, width, height, body_height)
    # Hips path compared with the hold-to-hold path rather than a straight line,
    # which no zigzag route could match. Can be above 1: hips travel less than hands.
    pixels = points * [width, height]
    hips_path = path_length([centre_of_mass(frame) for frame in pixels])
    route_path = hand_route_length(moves, holds, width, height)
    route_efficiency = route_path / hips_path if route_path > 0 and hips_path > 0 else np.nan
    return {
        "climber_height_px": _number(body_height, 1),
        "path_efficiency": _number(route_efficiency, 3),
        "moves": [{"limb": move["limb"],
                   "hold": move["hold"],
                   "hold_type": holds[move["hold"]].type,
                   "from_hold": move["from_hold"],
                   "start_s": _number(move["start"] / fps, 2),
                   "end_s": _number(move["end"] / fps, 2),
                   "reach": None if move["reach"] is None else _number(move["reach"], 3)}
                  for move in moves],
        # Share of the frames with a known offset where the climber was off balance.
        "off_balance_share": _number(_share(np.abs(offsets) > OFF_BALANCE, offsets), 3),
        "off_balance": [_off_balance_stretch(offsets, start, end, fps)
                        for start, end in find_stretches(np.abs(offsets) > OFF_BALANCE,
                                                         fps, OFF_BALANCE_S)],
    }


def _off_balance_stretch(offsets, start, end, fps):
    """One off-balance stretch for JSON: when, which side of the holds the centre
    of mass was on, and how far at its worst (a fraction of climber height)."""
    stretch = offsets[start:end]
    worst = stretch[np.argmax(np.abs(stretch))]  # no NaN inside: NaN is never off balance
    return {"start_s": _number(start / fps, 2), "end_s": _number(end / fps, 2),
            "side": "left" if worst < 0 else "right", "max_offset": _number(abs(worst), 3)}


def _share(condition, values):
    """Fraction of the known (non-NaN) values where condition holds."""
    known = ~np.isnan(values)
    return condition[known].mean() if known.any() else np.nan


def _nanmean(values):
    return np.nanmean(values) if (~np.isnan(values)).any() else np.nan


def _number(value, digits):
    """Round for JSON. NaN becomes None, because JSON has no NaN."""
    value = float(value)
    return None if np.isnan(value) else round(value, digits)
