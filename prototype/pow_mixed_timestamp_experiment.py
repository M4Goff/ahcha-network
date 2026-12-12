"""Mixed honest/adversarial timestamp and hashrate simulations.

Analysis-only. Producers are sampled by hash share. Honest timestamps use
simulated wall-clock arrival time, constrained by MTP. Adversarial producers
may add a configurable forward bias, but must also satisfy MTP. This is a
simplified block-arrival model, not a network or mining implementation.
"""
from __future__ import annotations

import random
from typing import Sequence

from pow_robust_time import estimate_elapsed
from pow_retarget_experiments import calculate_experimental_target
from pow_consensus import POW_LIMIT, validate_target


ESTIMATORS = (
    "raw_endpoint_sum",
    "median_rate_scaled",
    "trimmed_mean_scaled",
    "mad_winsorized_sum",
)


def _median(values: Sequence[int]) -> int:
    ordered = sorted(values)
    middle = len(ordered) // 2
    if len(ordered) % 2:
        return ordered[middle]
    return (ordered[middle - 1] + ordered[middle]) // 2


def simulate_mixed_producers(
    *,
    blocks: int,
    seed: int,
    attacker_share_percent: int,
    attacker_forward_bias_seconds: int = 300,
    base_target: int = POW_LIMIT // 64,
    window: int = 10,
    target_spacing: int = 60,
    hashrate_changes: Sequence[tuple[int, int, int]] = ((1, 1, 1),),
) -> list[dict[str, int | bool]]:
    """Simulate exponential block arrivals and hash-share sampled producers.

    hashrate_changes entries are (first_height, numerator, denominator) and
    specify total network hash rate relative to its initial value.
    Retarget candidates are heights window+1, 2*window+1, ... . Each estimator
    consumes the signed adjacent timestamp differences over the completed
    window. Target arithmetic uses the same elapsed and per-period caps as the
    earlier experiments. The returned rows include producer and MTP data.
    """
    integer_values = (blocks, seed, attacker_share_percent,
                      attacker_forward_bias_seconds, window, target_spacing)
    if any(not isinstance(v, int) or isinstance(v, bool) for v in integer_values):
        raise ValueError("simulation parameters must be integers")
    if blocks < 1 or window < 1 or target_spacing < 1:
        raise ValueError("blocks, window and spacing must be positive")
    if not 0 <= attacker_share_percent <= 100:
        raise ValueError("attacker share must be from 0 through 100")
    if attacker_forward_bias_seconds < 0:
        raise ValueError("attacker forward bias cannot be negative")
    validate_target(base_target)
    changes = tuple(hashrate_changes)
    if not changes or changes[0][0] != 1:
        raise ValueError("hashrate schedule must start at height 1")
    for height, numerator, denominator in changes:
        if (any(not isinstance(v, int) or isinstance(v, bool)
                for v in (height, numerator, denominator))
                or height < 1 or numerator < 1 or denominator < 1):
            raise ValueError("invalid hashrate schedule")
    arrival_rng = random.Random(seed)
    producer_rng = random.Random(seed ^ 0xA5C31F27)
    history: list[dict[str, int | bool]] = [{
        "height": 0, "actual_time": 0, "timestamp": 0, "mtp": 0,
        "attacker": False, "target": base_target,
    }]
    for height in range(1, blocks + 1):
        rate_num, rate_den = changes[0][1], changes[0][2]
        for start, numerator, denominator in changes:
            if start <= height:
                rate_num, rate_den = numerator, denominator
        mean_interval = target_spacing * rate_den / rate_num
        actual_interval = max(1, int(arrival_rng.expovariate(1.0 / mean_interval) + 0.5))
        parent = history[-1]
        actual_time = int(parent["actual_time"]) + actual_interval
        prior = [int(row["timestamp"]) for row in history[-11:]]
        mtp = _median(prior)
        attacker = producer_rng.randrange(100) < attacker_share_percent
        proposed = actual_time + (attacker_forward_bias_seconds if attacker else 0)
        timestamp = max(proposed, mtp + 1)
        target = int(parent["target"])
        estimates = {name: 0 for name in ESTIMATORS}
        if height > window and (height - 1) % window == 0:
            anchor_height = height - 1 - window
            anchor_timestamp = int(history[anchor_height]["timestamp"])
            window_rows = history[height - window:height]
            timestamps = [int(row["timestamp"]) for row in window_rows]
            intervals = [timestamps[i] - (int(history[height-window+i-1]["timestamp"]))
                         for i in range(window)]
            estimates = estimate_elapsed(intervals)
            target = target
            # Compute a separate candidate target for every estimator below;
            # keep the MAD-winsorized candidate as the row's primary target.
            candidate_targets = {
                name: calculate_experimental_target(
                    parent_target=target,
                    elapsed_seconds=max(0, estimates[name]),
                    window=window,
                    target_spacing=target_spacing,
                    min_elapsed_factor=4,
                    max_elapsed_factor=4,
                    max_target_change_factor=2,
                )
                for name in ESTIMATORS
            }
            target = candidate_targets["mad_winsorized_sum"]
            for name, value in candidate_targets.items():
                estimates[name] = value
        else:
            for name in ESTIMATORS:
                estimates[name] = target
        history.append({
            "height": height, "actual_time": actual_time,
            "timestamp": timestamp, "mtp": mtp, "attacker": attacker,
            "target": target, **{f"target_{name}": value
                                 for name, value in estimates.items()},
        })
    return history


def summarize_mixed_run(history: Sequence[dict[str, int | bool]],
                        base_target: int, target_spacing: int = 60) -> dict[str, int | float]:
    if len(history) < 2:
        raise ValueError("history must contain at least one block")
    rows = history[1:]
    actual_intervals = [
        int(rows[i]["actual_time"]) - int(history[i]["actual_time"])
        for i in range(len(rows))
    ]
    mtp_valid = all(int(row["timestamp"]) > int(row["mtp"]) for row in rows)
    result: dict[str, int | float] = {
        "blocks": len(rows),
        "attacker_blocks": sum(bool(row["attacker"]) for row in rows),
        "actual_mean_interval_seconds": sum(actual_intervals) / len(actual_intervals),
        "actual_p90_interval_seconds": sorted(actual_intervals)[(90 * len(actual_intervals) + 99) // 100 - 1],
        "mtp_valid": int(mtp_valid),
        "final_timestamp_lead_seconds": int(rows[-1]["timestamp"]) - int(rows[-1]["actual_time"]),
        "maximum_timestamp_lead_seconds": max(int(row["timestamp"]) - int(row["actual_time"]) for row in rows),
    }
    for estimator in ESTIMATORS:
        result[f"final_target_multiplier_{estimator}"] = (
            int(rows[-1][f"target_{estimator}"]) / base_target
        )
    return result


def recovery_blocks_after_hashrate_drop(
    history: Sequence[dict[str, int | bool]],
    *,
    base_target: int,
    target_spacing: int,
    drop_height: int,
    estimator: str = "mad_winsorized_sum",
    tolerance_percent: int = 20,
) -> int:
    """Blocks after a drop until target is within tolerance of new ideal target.

    This is a diagnostic target-convergence measure, not a promise about actual
    network latency. A 50% hash-rate drop has ideal target 2x the base target.
    """
    if estimator not in ESTIMATORS:
        raise ValueError("unknown estimator")
    if not 0 <= tolerance_percent < 100:
        raise ValueError("tolerance must be in [0,100)")
    ideal = min(POW_LIMIT, base_target * 2)
    lower = ideal * (100 - tolerance_percent) // 100
    upper = ideal * (100 + tolerance_percent) // 100
    for row in history:
        if int(row["height"]) >= drop_height and lower <= int(row[f"target_{estimator}"]) <= upper:
            return int(row["height"]) - drop_height
    return -1
