"""Turn a clip's per-frame poses into a handful of coaching numbers."""
import numpy as np

from climbing.metrics import (centre_of_mass, fill_gaps, find_pauses, limb_angles,
                              path_efficiency, smooth, speeds)

# Keep MediaPipe's guesses for hidden points (a foot behind a leg, say). The centre of
# mass needs every point, and dropping the whole frame whenever one is hidden lost
# half of a real climb, which threw path efficiency off badly.
MIN_VISIBILITY = 0.0
PAUSE_SPEED = 0.25    # torso lengths per second; slower than this counts as still
STRAIGHT_ARM = 150    # degrees; an elbow at least this open counts as a straight arm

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
