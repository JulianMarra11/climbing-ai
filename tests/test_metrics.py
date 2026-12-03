import numpy as np

from climbing.metrics import fill_gaps, smooth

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


def test_smooth_does_not_modify_its_input():
    original = np.array([0.0, 0.0, 3.0, 0.0, 0.0])

    smooth(original, window=3)

    np.testing.assert_allclose(original, [0, 0, 3, 0, 0])
