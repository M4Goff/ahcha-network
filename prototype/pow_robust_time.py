"""Robust elapsed-time estimator comparisons (analysis-only, not consensus-active).

Input values are signed timestamp differences between adjacent blocks. A timestamp
change at one interior height changes two adjacent differences in opposite
directions; endpoint elapsed time telescopes and is unaffected by interior edits.
"""
from __future__ import annotations

from typing import Sequence


def _validate_intervals(intervals: Sequence[int]) -> list[int]:
    values = list(intervals)
    if not values:
        raise ValueError("at least one interval is required")
    if any(not isinstance(value, int) or isinstance(value, bool) for value in values):
        raise ValueError("intervals must be integers")
    return values


def _median(values: Sequence[int]) -> int:
    ordered = sorted(values)
    middle = len(ordered) // 2
    if len(ordered) % 2:
        return ordered[middle]
    return (ordered[middle - 1] + ordered[middle]) // 2


def estimate_elapsed(intervals: Sequence[int]) -> dict[str, int]:
    """Return raw, median-rate, trimmed-mean and MAD-winsorized estimates.

    All estimates are integer seconds over the full observation window.
    Median-rate scales the median adjacent difference by the sample count.
    Trimmed-mean removes one low and one high observation when n >= 5, then
    scales the retained mean back to n observations.
    MAD-winsorized clips to median +/- 3*MAD; if MAD is zero, all observations
    are replaced by the median. Every division rounds down.
    """
    values = _validate_intervals(intervals)
    count = len(values)
    raw = sum(values)
    median = _median(values)
    median_rate = median * count

    if count >= 5:
        ordered = sorted(values)
        retained = ordered[1:-1]
    else:
        retained = values
    trimmed_mean = (sum(retained) * count) // len(retained)

    deviations = [abs(value - median) for value in values]
    mad = _median(deviations)
    radius = 3 * mad
    if radius == 0:
        winsorized = [median] * count
    else:
        winsorized = [max(median - radius, min(value, median + radius))
                      for value in values]
    winsorized_mean = (sum(winsorized) * count) // count

    return {
        "raw_endpoint_sum": raw,
        "median_rate_scaled": median_rate,
        "trimmed_mean_scaled": trimmed_mean,
        "mad_winsorized_sum": winsorized_mean,
    }


def compare_schedules(schedules: dict[str, Sequence[int]]) -> dict[str, dict[str, int]]:
    """Evaluate named signed-interval schedules deterministically."""
    if not isinstance(schedules, dict) or not schedules:
        raise ValueError("schedules must be a non-empty mapping")
    return {name: estimate_elapsed(values) for name, values in schedules.items()}
