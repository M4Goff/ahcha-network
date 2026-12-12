"""Adversarial timestamp-manipulation experiments (analysis-only).

Models timestamp choices separately from actual elapsed wall-clock intervals.
The historical MTP check is enforced, while retargeting uses raw endpoint
timestamps as in the current experimental candidate. This isolates how
timestamp bias can distort the target and the expected work rate of honest
miners. It is not a mined-chain/network attack simulation.
"""
from __future__ import annotations

from typing import Sequence

from pow_consensus import POW_LIMIT, validate_target
from pow_retarget_experiments import calculate_experimental_target


def _median(values: Sequence[int]) -> int:
    ordered = sorted(values)
    return ordered[len(ordered) // 2]


def simulate_timestamp_attack(
    *,
    blocks: int,
    base_target: int,
    window: int,
    actual_intervals: Sequence[int],
    timestamp_offsets: Sequence[int],
    target_spacing: int = 60,
    honest_hashrate_share_numerator: int = 7,
    honest_hashrate_share_denominator: int = 10,
    max_target_change_factor: int = 2,
) -> list[dict[str, int]]:
    """Build a chain with attacker-chosen timestamp offsets and honest arrivals.

    timestamp_offsets are additive seconds per candidate block, applied to
    parent_timestamp + actual_interval. Values may be negative; timestamps are
    raised to MTP+1 when needed, preserving the existing strict MTP condition.
    The target retarget uses parent-minus-anchor raw timestamps, bounded by the
    same elapsed and per-period movement caps used in experiments.
    """
    if not isinstance(blocks, int) or isinstance(blocks, bool) or blocks < 1:
        raise ValueError("blocks must be a positive integer")
    validate_target(base_target)
    if not isinstance(window, int) or isinstance(window, bool) or window < 1:
        raise ValueError("window must be a positive integer")
    if len(actual_intervals) != blocks or len(timestamp_offsets) != blocks:
        raise ValueError("interval and offset schedules must match block count")
    if (not isinstance(honest_hashrate_share_numerator, int)
            or isinstance(honest_hashrate_share_numerator, bool)
            or not isinstance(honest_hashrate_share_denominator, int)
            or isinstance(honest_hashrate_share_denominator, bool)
            or honest_hashrate_share_numerator <= 0
            or honest_hashrate_share_denominator <= 0
            or honest_hashrate_share_numerator > honest_hashrate_share_denominator):
        raise ValueError("honest hashrate share must be in (0, 1]")
    history = [{
        "height": 0, "timestamp": 0, "actual_time": 0,
        "target": base_target, "mtp": 0, "retarget_elapsed": 0,
    }]
    for height, (actual_interval, offset) in enumerate(
        zip(actual_intervals, timestamp_offsets), start=1
    ):
        if (not isinstance(actual_interval, int) or isinstance(actual_interval, bool)
                or actual_interval < 1 or not isinstance(offset, int)
                or isinstance(offset, bool)):
            raise ValueError("actual intervals must be positive integers and offsets integers")
        parent = history[-1]
        actual_time = parent["actual_time"] + actual_interval
        prior_timestamps = [item["timestamp"] for item in history[-11:]]
        mtp = _median(prior_timestamps)
        proposed_timestamp = parent["timestamp"] + actual_interval + offset
        timestamp = max(proposed_timestamp, mtp + 1)
        target = parent["target"]
        elapsed_window = 0
        if height > window and (height - 1) % window == 0:
            anchor = history[height - 1 - window]
            elapsed_window = parent["timestamp"] - anchor["timestamp"]
            target = calculate_experimental_target(
                parent_target=target,
                elapsed_seconds=elapsed_window,
                window=window,
                target_spacing=target_spacing,
                min_elapsed_factor=4,
                max_elapsed_factor=4,
                max_target_change_factor=max_target_change_factor,
            )
        expected_honest_interval = (
            target_spacing * base_target * honest_hashrate_share_denominator
            // (target * honest_hashrate_share_numerator)
        )
        history.append({
            "height": height,
            "timestamp": timestamp,
            "actual_time": actual_time,
            "target": target,
            "mtp": mtp,
            "retarget_elapsed": elapsed_window,
            "expected_honest_interval": max(1, expected_honest_interval),
        })
    return history


def timestamp_attack_scenarios(blocks: int, window: int) -> dict[str, list[int]]:
    """Return deterministic offset schedules for four attack patterns."""
    if not isinstance(blocks, int) or isinstance(blocks, bool) or blocks < 1:
        raise ValueError("blocks must be positive")
    if not isinstance(window, int) or isinstance(window, bool) or window < 1:
        raise ValueError("window must be positive")
    gradual = [30] * blocks
    jump = [0] * blocks
    if blocks >= 2:
        jump[window if window < blocks else 0] = window * 60
    alternating = [120 if i % 2 == 0 else -120 for i in range(blocks)]
    ease_attempt = [120] * blocks
    return {
        "gradual_forward_drift": gradual,
        "single_forward_jump": jump,
        "alternating_fast_slow": alternating,
        "difficulty_easing_attempt": ease_attempt,
    }


def summarize_honest_miner_impact(
    baseline: Sequence[dict[str, int]],
    attacked: Sequence[dict[str, int]],
) -> dict[str, int | float]:
    """Compare target and expected honest-miner interval after attack."""
    if len(baseline) != len(attacked) or len(baseline) < 2:
        raise ValueError("histories must have equal length and include blocks")
    target_ratios = []
    interval_ratios = []
    for normal, hostile in zip(baseline[1:], attacked[1:]):
        target_ratios.append(hostile["target"] / normal["target"])
        interval_ratios.append(
            hostile["expected_honest_interval"] / normal["expected_honest_interval"]
        )
    return {
        "maximum_target_multiplier": max(target_ratios),
        "minimum_target_multiplier": min(target_ratios),
        "maximum_honest_interval_multiplier": max(interval_ratios),
        "minimum_honest_interval_multiplier": min(interval_ratios),
        "final_target_multiplier": attacked[-1]["target"] / baseline[-1]["target"],
        "final_honest_interval_seconds": attacked[-1]["expected_honest_interval"],
        "baseline_final_honest_interval_seconds": baseline[-1]["expected_honest_interval"],
    }
