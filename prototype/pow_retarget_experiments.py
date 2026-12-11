"""Deterministic analysis of PoW retarget windows, clamps and long gaps.

Analysis-only: this module does not define or activate AHCHA consensus.
All arithmetic is integer-only; scenarios use explicit per-block elapsed seconds.
"""
from __future__ import annotations

from typing import Sequence

from pow_consensus import POW_LIMIT, validate_target


def calculate_experimental_target(*, parent_target: int, elapsed_seconds: int,
                                  window: int, target_spacing: int = 60,
                                  min_elapsed_factor: int = 1,
                                  max_elapsed_factor: int = 4,
                                  max_target_change_factor: int = 2) -> int:
    """Calculate one bounded retarget using an explicit elapsed-time window.

    elapsed clamp is [target_timespan/min_factor_denominator,
    target_timespan*max_elapsed_factor]. The per-period target movement is
    separately limited to [parent/max_change, parent*max_change].
    """
    validate_target(parent_target)
    values = (elapsed_seconds, window, target_spacing, min_elapsed_factor,
              max_elapsed_factor, max_target_change_factor)
    if any(not isinstance(v, int) or isinstance(v, bool) for v in values):
        raise ValueError("retarget parameters must be integers")
    if elapsed_seconds < 0 or window < 1 or target_spacing < 1:
        raise ValueError("elapsed must be non-negative; window and spacing positive")
    if min_elapsed_factor < 1 or max_elapsed_factor < 1 or max_target_change_factor < 1:
        raise ValueError("retarget factors must be positive integers")

    target_timespan = window * target_spacing
    min_elapsed = max(1, target_timespan // min_elapsed_factor)
    max_elapsed = target_timespan * max_elapsed_factor
    bounded_elapsed = max(min_elapsed, min(elapsed_seconds, max_elapsed))
    proposed = (parent_target * bounded_elapsed) // target_timespan

    lower = max(1, parent_target // max_target_change_factor)
    upper = min(POW_LIMIT, parent_target * max_target_change_factor)
    return max(lower, min(proposed, upper))


def simulate_explicit_intervals(*, base_target: int, intervals: Sequence[int],
                                window: int, target_spacing: int = 60,
                                min_elapsed_factor: int = 1,
                                max_elapsed_factor: int = 4,
                                max_target_change_factor: int = 2) -> list[dict[str, int]]:
    """Build a timestamp history from explicit intervals and calculate targets.

    Retargets for candidate heights window+1, 2*window+1, ... using the
    parent and its ancestor exactly window intervals earlier.
    """
    validate_target(base_target)
    if not isinstance(window, int) or isinstance(window, bool) or window < 1:
        raise ValueError("window must be a positive integer")
    history = [{"height": 0, "timestamp": 0, "target": base_target}]
    for height, elapsed in enumerate(intervals, start=1):
        if not isinstance(elapsed, int) or isinstance(elapsed, bool) or elapsed < 1:
            raise ValueError("each block interval must be a positive integer")
        parent = history[-1]
        target = parent["target"]
        if height > window and (height - 1) % window == 0:
            anchor = history[height - 1 - window]
            elapsed_window = parent["timestamp"] - anchor["timestamp"]
            target = calculate_experimental_target(
                parent_target=target, elapsed_seconds=elapsed_window,
                window=window, target_spacing=target_spacing,
                min_elapsed_factor=min_elapsed_factor,
                max_elapsed_factor=max_elapsed_factor,
                max_target_change_factor=max_target_change_factor,
            )
        history.append({"height": height,
                        "timestamp": parent["timestamp"] + elapsed,
                        "target": target})
    return history
