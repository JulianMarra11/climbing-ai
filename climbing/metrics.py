"""Clean up and measure a climber's movement over time."""
import numpy as np


def fill_gaps(values, max_gap=5):
    """Fill runs of NaN that are at most max_gap long, with a straight line
    between the good values either side. Leave longer gaps, and gaps at
    the start or end, as NaN. Returns a new array."""
    values = np.array(values, dtype=float)  # a copy, so the caller's data is untouched
    i = 0
    while i < len(values):
        if not np.isnan(values[i]):
            i += 1
            continue
        # values[i] starts a gap: walk to its end. The gap is values[start:i].
        start = i
        while i < len(values) and np.isnan(values[i]):
            i += 1
        has_before = start > 0
        has_after = i < len(values)
        if i - start <= max_gap and has_before and has_after:
            # Draw a line from the last good value (at start - 1) to the next one (at i).
            values[start:i] = np.interp(range(start, i), [start - 1, i],
                                        [values[start - 1], values[i]])
    return values


def smooth(values, window=5):
    """Centred moving average. Each output is the mean of the non-NaN values
    in the window around it; NaN stays NaN."""
    values = np.array(values, dtype=float)
    result = np.full(len(values), np.nan)
    if len(values) == 0:
        return result  # no frames: nothing to make windows from
    half = window // 2
    # Pad both ends with NaN, which nanmean ignores, so the windows at the
    # edges just average fewer values. Then look at every window at once: a
    # (frames, window) view of the same memory, with no copying and no Python
    # loop over frames, which made this the slowest step of the whole summary.
    padded = np.pad(values, half, constant_values=np.nan)
    windows = np.lib.stride_tricks.sliding_window_view(padded, 2 * half + 1)
    known = ~np.isnan(values)
    # Only windows around a known value: they always hold at least that value,
    # so nanmean never averages nothing.
    result[known] = np.nanmean(windows[known], axis=1)
    return result


# Body segments from de Leva (1996), as
# (start_landmarks, end_landmarks, mass_fraction, com_fraction).
# start/end are tuples of MediaPipe landmark numbers; two numbers mean "their midpoint".
# Male values; female ones differ by under a percentage point.
SEGMENTS = [
    ((7, 8), (7, 8), 0.0694, 0.0),           # head: centred between the ears
    ((11, 12), (23, 24), 0.4346, 0.4486),    # trunk: mid-shoulder -> mid-hip
]
for _shoulder, _elbow, _wrist, _pinky, _index, _hip, _knee, _ankle, _heel, _toe in [
    (11, 13, 15, 17, 19, 23, 25, 27, 29, 31),  # left side (odd numbers)
    (12, 14, 16, 18, 20, 24, 26, 28, 30, 32),  # right side (even numbers)
]:
    SEGMENTS += [
        ((_shoulder,), (_elbow,), 0.0271, 0.5772),      # upper arm
        ((_elbow,), (_wrist,), 0.0162, 0.4574),         # forearm
        ((_wrist,), (_pinky, _index), 0.0061, 0.7900),  # hand: wrist -> mid-knuckle
        ((_hip,), (_knee,), 0.1416, 0.4095),            # thigh
        ((_knee,), (_ankle,), 0.0433, 0.4459),          # shank
        ((_heel,), (_toe,), 0.0137, 0.4415),            # foot
    ]


def segment_point(start, end, fraction):
    """The point `fraction` of the way from start to end (0 = start, 1 = end)."""
    return start + fraction * (end - start)


def centre_of_mass(points):
    """points: array of shape (33, 2), one (x, y) per landmark, NaN if missing.
    Returns the body's centre of mass as an array [x, y].

    Also takes a whole clip, shape (frames, 33, 2), and returns (frames, 2):
    one centre of mass per frame, worked out for all frames at once, which is
    much faster than calling this once per frame from Python."""
    points = np.asarray(points, dtype=float)
    # "..." stands for any leading dimensions: none for one frame, (frames,) for a clip.
    weighted_sum = np.zeros(points.shape[:-2] + (2,))
    total_mass = 0.0
    for start, end, mass, fraction in SEGMENTS:
        # A tuple of landmarks means their midpoint; a single landmark is just itself.
        start_point = points[..., list(start), :].mean(axis=-2)
        end_point = points[..., list(end), :].mean(axis=-2)
        weighted_sum += mass * segment_point(start_point, end_point, fraction)
        total_mass += mass
    # Dividing by the total (1.0 up to rounding) keeps the result exact regardless.
    # Any NaN landmark makes weighted_sum NaN, so a missing body part gives NaN, not a wrong answer.
    return weighted_sum / total_mass


# (shoulder, elbow, wrist) and (hip, knee, ankle), by MediaPipe landmark number.
JOINTS = {
    "left_elbow": (11, 13, 15),
    "right_elbow": (12, 14, 16),
    "left_knee": (23, 25, 27),
    "right_knee": (24, 26, 28),
}


def joint_angle(a, b, c):
    """Angle at b, in degrees, between the limbs b->a and b->c.
    180 is straight, 90 is a right angle, 0 is fully folded. NaN if unknown."""
    a, b, c = (np.asarray(p, dtype=float) for p in (a, b, c))
    upper, lower = a - b, c - b
    lengths = np.linalg.norm(upper) * np.linalg.norm(lower)
    if lengths == 0:
        return np.nan  # a limb with no length has no direction
    cos_angle = np.dot(upper, lower) / lengths
    # Rounding can push cos a hair past 1 (e.g. 1.0000000002), and arccos(1.0000000002) is NaN.
    return float(np.degrees(np.arccos(np.clip(cos_angle, -1, 1))))


def limb_angles(points, width, height):
    """Elbow and knee angles for one frame. points: (33, 2) array of landmark fractions.

    width and height are the frame size in pixels: angles have to be measured
    in pixels, because a fraction of the width and of the height aren't the same length."""
    pixels = np.asarray(points, dtype=float) * [width, height]
    return {name: joint_angle(*pixels[list(joint)]) for name, joint in JOINTS.items()}


def speeds(track, fps):
    """Speed at each frame of an (n, 2) track of positions, in position units per second.

    Frame i's speed is the distance from frame i - 1, times fps. Frame 0, and any
    frame next to a missing (NaN) position, is NaN."""
    track = np.asarray(track, dtype=float)
    result = np.full(len(track), np.nan)
    steps = np.linalg.norm(np.diff(track, axis=0), axis=1)  # distance moved between frames
    result[1:] = steps * fps
    return result


def find_stretches(condition, fps, min_seconds):
    """Find stretches of frames where condition (a list of True/False, one per frame)
    stays True for at least min_seconds.

    Returns a list of (start, end) frame ranges that work like slices: end is
    the first frame after the stretch."""
    min_frames = round(min_seconds * fps)
    stretches = []
    start = None
    # The extra False at the end closes a stretch that runs to the end of the clip.
    for i, true in enumerate([*condition, False]):
        if true and start is None:
            start = i
        elif not true and start is not None:
            if i - start >= min_frames:
                stretches.append((start, i))
            start = None
    return stretches


def find_pauses(speeds, fps, threshold, min_seconds=0.5):
    """Find stretches where speed stays below threshold for at least min_seconds,
    as (start, end) slices. NaN speeds end a pause."""
    # NaN < threshold is False, so unknown speed is never "still".
    return find_stretches(np.asarray(speeds, dtype=float) < threshold, fps, min_seconds)


def path_length(track):
    """Total distance travelled along an (n, 2) track. Missing (NaN) points are
    skipped, so a gap counts as a straight jump between the points either side."""
    track = np.asarray(track, dtype=float)
    known = track[~np.isnan(track).any(axis=1)]
    return float(np.linalg.norm(np.diff(known, axis=0), axis=1).sum())


def path_efficiency(track):
    """Straight-line distance from the first to the last known point, divided by
    the distance actually travelled. 1 is perfectly direct; lower means wasted
    movement. NaN if the track never moves."""
    track = np.asarray(track, dtype=float)
    known = track[~np.isnan(track).any(axis=1)]
    travelled = path_length(known)
    if travelled == 0:
        return np.nan
    return float(np.linalg.norm(known[-1] - known[0]) / travelled)


# Drillis & Contini (1966): the ankle is at 0.039 and the shoulder at 0.818 of
# standing height, so ankle -> knee -> hip -> shoulder covers 0.779 of it.
ANKLE_TO_SHOULDER = 0.779
# A limb pointing at the camera looks shorter, never longer, so the typical (median)
# length underestimates it. On a real climb the 75th percentile matched the climber
# standing straight at the wall within 1%; the 90th overshot by 10% (and by 45% when
# walking up close to the camera was included).
HEIGHT_PERCENTILE = 75


def climber_height(points, width, height):
    """Estimate the climber's standing height in pixels from an (n_frames, 33, 2)
    array of landmark fractions. NaN if the legs or trunk are never seen.

    Climbers are rarely standing straight, so instead of measuring top to bottom
    this adds up the shin, thigh and trunk lengths, which stay the same however
    the body bends. Each is the HEIGHT_PERCENTILE over the whole clip (both sides
    pooled): high enough to skip frames where the limb is foreshortened, low
    enough that a few bad frames don't matter."""
    pixels = np.asarray(points, dtype=float) * [width, height]

    def lengths(start, end):
        return np.linalg.norm(pixels[:, end] - pixels[:, start], axis=1)

    mid_hip = pixels[:, [23, 24]].mean(axis=1)
    mid_shoulder = pixels[:, [11, 12]].mean(axis=1)
    parts = [
        np.concatenate([lengths(27, 25), lengths(28, 26)]),  # shins: ankle -> knee
        np.concatenate([lengths(25, 23), lengths(26, 24)]),  # thighs: knee -> hip
        np.linalg.norm(mid_shoulder - mid_hip, axis=1),      # trunk
    ]
    total = 0.0
    for values in parts:
        if np.isnan(values).all():
            return np.nan  # np.nanpercentile would warn and give NaN anyway
        total += np.nanpercentile(values, HEIGHT_PERCENTILE)
    return float(total / ANKLE_TO_SHOULDER)
