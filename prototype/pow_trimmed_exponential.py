"""Symmetric trimmed estimator calibrated for exponential PoW block arrivals.

Analysis-only. Removes the lowest and highest 30% of signed adjacent
timestamp intervals, then applies a deterministic finite-sample correction
for the expected trimmed mean of an exponential distribution. This is a
candidate estimator, not a consensus rule.
"""
from __future__ import annotations

from typing import Sequence


TRIM_PERCENT = 30
SCALE_PPM_BY_WINDOW = {
    10: 1_304_685,
    20: 1_342_271,
    40: 1_363_509,
}
SCALE_DENOMINATOR = 1_000_000


def estimate_trimmed_exponential_elapsed(
    intervals: Sequence[int],
) -> int:
    """Estimate total elapsed seconds for a 10/20/40-interval window.

    The sample is sorted and floor(30% * n) observations are removed from
    each tail. The retained mean is multiplied by n and a fixed-point
    correction factor. The factors are the floor-ppm reciprocal of the
    exact expected central-trimmed order-statistic mean for iid exponential
    intervals with unit mean. Integer arithmetic only; divisions round down.
    """
    values = list(intervals)
    count = len(values)
    if count not in SCALE_PPM_BY_WINDOW:
        raise ValueError("window must contain exactly 10, 20, or 40 intervals")
    if any(not isinstance(value, int) or isinstance(value, bool)
           for value in values):
        raise ValueError("intervals must be integers")

    trim = count * TRIM_PERCENT // 100
    retained = sorted(values)[trim:count - trim]
    scale_ppm = SCALE_PPM_BY_WINDOW[count]
    return (
        sum(retained) * count * scale_ppm
        // (len(retained) * SCALE_DENOMINATOR)
    )
