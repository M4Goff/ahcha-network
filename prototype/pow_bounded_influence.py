"""Bounded-influence retarget estimator candidate.

Analysis-only. It does not validate or reject block timestamps and is not
wired into consensus. It bounds each signed adjacent timestamp difference,
then bounds the total contribution of one retarget window.
"""
from __future__ import annotations

from typing import Sequence


def _validate(intervals: Sequence[int], target_spacing: int) -> list[int]:
    values = list(intervals)
    if not isinstance(target_spacing, int) or isinstance(target_spacing, bool) or target_spacing < 1:
        raise ValueError("target_spacing must be a positive integer")
    if not values:
        raise ValueError("at least one interval is required")
    if any(not isinstance(value, int) or isinstance(value, bool) for value in values):
        raise ValueError("intervals must be integers")
    return values


def estimate_bounded_window_elapsed(
    intervals: Sequence[int],
    *,
    target_spacing: int = 60,
    per_block_min_factor: int = 4,
    per_block_max_factor: int = 4,
    window_min_factor: int = 2,
    window_max_factor: int = 2,
) -> dict[str, int]:
    """Estimate elapsed seconds with two nested influence bounds.

    Each adjacent timestamp difference is clipped to
    [spacing/per_block_min_factor, spacing*per_block_max_factor].
    The sum is then clipped to [timespan/window_min_factor,
    timespan*window_max_factor], where timespan = count*spacing.

    Integer divisions round down. This accepts long-gap blocks at the block
    validation layer; it only limits how much one window's timestamps affect
    difficulty. Excess time is not carried forward. That deliberate loss is
    a tradeoff, not a hidden timestamp rejection.
    """
    values = _validate(intervals, target_spacing)
    factors = (per_block_min_factor, per_block_max_factor,
               window_min_factor, window_max_factor)
    if any(not isinstance(value, int) or isinstance(value, bool) or value < 1
           for value in factors):
        raise ValueError("all influence factors must be positive integers")

    low = max(1, target_spacing // per_block_min_factor)
    high = target_spacing * per_block_max_factor
    clipped = [max(low, min(value, high)) for value in values]
    count = len(values)
    nominal = count * target_spacing
    raw_bounded = sum(clipped)
    window_low = max(1, nominal // window_min_factor)
    window_high = nominal * window_max_factor
    estimated = max(window_low, min(raw_bounded, window_high))
    return {
        "raw_sum": sum(values),
        "per_block_bounded_sum": raw_bounded,
        "window_minimum": window_low,
        "window_maximum": window_high,
        "estimated_elapsed": estimated,
    }
