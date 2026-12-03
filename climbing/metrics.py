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
    half = window // 2
    for i in range(len(values)):
        if np.isnan(values[i]):
            continue
        # max(0, ...) because a negative start would wrap around to the end of the array.
        nearby = values[max(0, i - half): i + half + 1]
        result[i] = np.nanmean(nearby)
    return result
