"""Seeded stochastic PoW timing experiments (analysis-only, never consensus).

Uses an exponential block-arrival model and Python's seeded PRNG to explore
variance around expected block times. Outputs are reproducible for the same
Python runtime and seed, but floating-point sampling is deliberately excluded
from consensus and cross-language validation.
"""
from __future__ import annotations

import math
import random
from typing import Iterable

from pow_consensus import POW_LIMIT
from pow_retarget_experiments import calculate_experimental_target
from pow_simulation import HashrateChange


def simulate_stochastic(*, blocks: int, base_target: int, seed: int,
                        window: int,
                        hashrate_changes: Iterable[HashrateChange] = (HashrateChange(1, 1),),
                        target_spacing: int = 60,
                        min_elapsed_factor: int = 4,
                        max_elapsed_factor: int = 4,
                        max_target_change_factor: int = 2) -> list[dict[str, int]]:
    """Simulate exponential block arrivals under a piecewise-constant hash rate.

    Hash-rate ratios are relative to the initial rate. The target is updated
    at candidate heights window+1, 2*window+1, ... from the parent and its
    ancestor window intervals earlier. Integer timestamps use ceil(seconds).
    """
    integer_values = (blocks, base_target, seed, window, target_spacing,
                      min_elapsed_factor, max_elapsed_factor,
                      max_target_change_factor)
    if any(not isinstance(v, int) or isinstance(v, bool) for v in integer_values):
        raise ValueError("simulation parameters must be integers")
    if blocks < 1 or not 1 <= base_target <= POW_LIMIT or window < 1 or target_spacing < 1:
        raise ValueError("invalid blocks, target, window, or target spacing")
    if min_elapsed_factor < 1 or max_elapsed_factor < 1 or max_target_change_factor < 1:
        raise ValueError("retarget factors must be positive")

    changes = sorted(tuple(hashrate_changes), key=lambda item: item.start_height)
    if not changes or changes[0].start_height != 1:
        raise ValueError("hashrate schedule must begin at height 1")
    for item in changes:
        if (not isinstance(item.start_height, int) or isinstance(item.start_height, bool)
                or item.start_height < 1 or not isinstance(item.numerator, int)
                or isinstance(item.numerator, bool) or item.numerator <= 0
                or not isinstance(item.denominator, int) or isinstance(item.denominator, bool)
                or item.denominator <= 0):
            raise ValueError("invalid hashrate schedule entry")

    rng = random.Random(seed)
    history = [{"height": 0, "timestamp": 0, "target": base_target}]
    change_index = 0
    for height in range(1, blocks + 1):
        while (change_index + 1 < len(changes)
               and changes[change_index + 1].start_height <= height):
            change_index += 1
        rate = changes[change_index]
        parent = history[-1]
        target = parent["target"]
        if height > window and (height - 1) % window == 0:
            anchor = history[height - 1 - window]
            elapsed_window = parent["timestamp"] - anchor["timestamp"]
            target = calculate_experimental_target(
                parent_target=target,
                elapsed_seconds=elapsed_window,
                window=window,
                target_spacing=target_spacing,
                min_elapsed_factor=min_elapsed_factor,
                max_elapsed_factor=max_elapsed_factor,
                max_target_change_factor=max_target_change_factor,
            )

        mean_seconds = (target_spacing * base_target * rate.denominator) / (target * rate.numerator)
        interval = max(1, math.ceil(rng.expovariate(1.0 / mean_seconds)))
        history.append({"height": height,
                        "timestamp": parent["timestamp"] + interval,
                        "target": target})
    return history


def summarize_stochastic(history: list[dict[str, int]]) -> dict[str, int | float]:
    if len(history) < 2:
        raise ValueError("at least one block is required")
    intervals = [history[i]["timestamp"] - history[i - 1]["timestamp"]
                 for i in range(1, len(history))]
    ordered = sorted(intervals)
    count = len(ordered)
    return {
        "blocks": count,
        "total_seconds": sum(ordered),
        "mean_seconds": sum(ordered) / count,
        "median_seconds": float(ordered[count // 2]),
        "p90_seconds": float(ordered[min(count - 1, math.ceil(count * 0.9) - 1)]),
        "max_interval_seconds": ordered[-1],
        "final_target": history[-1]["target"],
    }
