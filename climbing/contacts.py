"""Find when each hand and foot is on a labelled hold."""
import numpy as np

# The landmarks that stand for each limb; several numbers mean "their midpoint".
# Hands use the knuckles (midpoint of pinky and index): the wrist sits below the
# hold when gripping. Feet use the toe, because climbers stand on their toes.
LIMBS = {
    "left_hand": (17, 19),
    "right_hand": (18, 20),
    "left_foot": (31,),
    "right_foot": (32,),
}


def in_hold(point, hold):
    """True if point (x, y, in frame fractions) is inside the hold's box, edges included.
    False for a NaN point, since any comparison with NaN is False."""
    x, y = point
    return hold.left <= x <= hold.right and hold.top <= y <= hold.bottom


def hold_at(point, holds):
    """Index of the hold the point is in, or None.
    TODO: when boxes overlap this takes the first; the nearest centre would be better."""
    for index, hold in enumerate(holds):
        if in_hold(point, hold):
            return index
    return None


def find_contacts(track, holds, fps, min_seconds=0.3):
    """Stretches where one limb stays on the same hold for at least min_seconds.

    track is an (n, 2) array of the limb's positions, NaN when unknown. Returns a
    list of (hold_index, start, end), where start and end work like slices: end is
    the first frame after the contact. Shorter visits (a hand swinging past a hold)
    are ignored."""
    min_frames = round(min_seconds * fps)
    contacts = []
    current = start = None
    # The extra NaN point at the end closes a contact that runs to the end of the clip.
    for i, point in enumerate([*track, (np.nan, np.nan)]):
        hold = hold_at(point, holds)
        if hold == current:
            continue
        # Moved off a hold, onto one, or straight onto a different one.
        if current is not None and i - start >= min_frames:
            contacts.append((current, start, i))
        current, start = hold, i
    return contacts


def limb_contacts(points, holds, fps, min_seconds=0.3):
    """find_contacts for every limb in LIMBS.

    points is an (n_frames, 33, 2) array of landmark fractions, ideally from
    clean_points so jitter doesn't make a hand flicker on and off a hold."""
    points = np.asarray(points, dtype=float)
    return {limb: find_contacts(points[:, list(landmarks)].mean(axis=1), holds, fps, min_seconds)
            for limb, landmarks in LIMBS.items()}
