"""Adversarial timestamp strategy sweep with hash-rate feedback.

Analysis-only model. It is not a consensus implementation or security proof.
Each configuration uses paired deterministic random streams. Actual block
arrival is exponential with mean proportional to base_target/current_target
and inversely proportional to total hash rate.
"""
from __future__ import annotations

import random
from statistics import median
from typing import Sequence

from pow_robust_time import estimate_elapsed
from pow_consensus import POW_LIMIT, validate_target


ESTIMATORS = (
    "raw_endpoint_sum",
    "median_rate_scaled",
    "trimmed_mean_scaled",
    "mad_winsorized_sum",
)
STRATEGIES = ("mtp_floor", "max_forward", "greedy_estimator")


def _median(values: Sequence[int]) -> int:
    ordered = sorted(values)
    middle = len(ordered) // 2
    if len(ordered) % 2:
        return ordered[middle]
    return (ordered[middle - 1] + ordered[middle]) // 2


def _mtp(history: Sequence[dict[str, int | bool]]) -> int:
    return _median([int(row["timestamp"]) for row in history[-11:]])


def _next_target(parent_target: int, elapsed: int, window: int,
                 spacing: int) -> int:
    timespan = window * spacing
    bounded = max(max(1, timespan // 4), min(elapsed, timespan * 4))
    proposed = parent_target * bounded // timespan
    return max(1, min(POW_LIMIT, parent_target // 2 if proposed < parent_target // 2
                      else min(proposed, parent_target * 2)))


def _partial_intervals(history: Sequence[dict[str, int | bool]],
                       anchor_height: int, candidate_timestamp: int) -> list[int]:
    prior = [int(row["timestamp"]) for row in history[anchor_height:]]
    timestamps = prior + [candidate_timestamp]
    return [timestamps[i] - timestamps[i - 1] for i in range(1, len(timestamps))]


def _choose_attacker_timestamp(
    *,
    strategy: str,
    estimator: str,
    history: Sequence[dict[str, int | bool]],
    actual_time: int,
    mtp: int,
    height: int,
    window: int,
    forward_budget_seconds: int,
) -> int:
    lower = mtp + 1
    upper = max(lower, actual_time + forward_budget_seconds)
    if strategy == "mtp_floor":
        return lower
    if strategy == "max_forward":
        return upper
    if strategy != "greedy_estimator":
        raise ValueError("unknown timestamp strategy")

    anchor_height = ((height - 1) // window) * window
    candidates = {lower, max(lower, min(actual_time, upper)), upper}
    step = 60
    first = ((lower + step - 1) // step) * step
    candidates.update(range(first, upper + 1, step))
    best_timestamp = lower
    best_score: int | None = None
    for candidate in candidates:
        intervals = _partial_intervals(history, anchor_height, candidate)
        if not intervals:
            score = 0
        else:
            score = estimate_elapsed(intervals)[estimator]
        if best_score is None or score > best_score or (
            score == best_score and candidate > best_timestamp
        ):
            best_score = score
            best_timestamp = candidate
    return best_timestamp


def simulate_adversarial_run(
    *,
    blocks: int,
    seed: int,
    attacker_share_percent: int,
    window: int,
    estimator: str,
    strategy: str,
    forward_budget_seconds: int = 600,
    target_spacing: int = 60,
    base_target: int = POW_LIMIT // 64,
    hashrate_changes: Sequence[tuple[int, int, int]] = ((1, 1, 1), (201, 1, 2)),
    drop_height: int = 201,
    recovery_tolerance_percent: int = 20,
) -> dict[str, int | float | bool]:
    """Run one chain with hash-rate feedback and one selected retarget estimator.

    Hash-rate schedule entries are (first height, numerator, denominator).
    A 50% drop is represented by (height, 1, 2). Adversary timestamp choices
    are bounded to [MTP+1, actual arrival + forward_budget_seconds].
    The greedy strategy searches that integer range on a 60-second grid plus
    its exact lower, actual-time and upper endpoints, maximizing the selected
    estimator over the partial current retarget window.
    """
    ints = (blocks, seed, attacker_share_percent, window, forward_budget_seconds,
            target_spacing, drop_height, recovery_tolerance_percent)
    if any(not isinstance(v, int) or isinstance(v, bool) for v in ints):
        raise ValueError("simulation parameters must be integers")
    if blocks < 1 or window < 1 or target_spacing < 1 or drop_height > blocks:
        raise ValueError("blocks, window and spacing must be positive; drop height must be within the run")
    if not 0 <= attacker_share_percent <= 100:
        raise ValueError("attacker share must be from 0 through 100")
    if forward_budget_seconds < 0 or not 0 <= recovery_tolerance_percent < 100:
        raise ValueError("invalid budget or recovery tolerance")
    if estimator not in ESTIMATORS or strategy not in STRATEGIES:
        raise ValueError("unknown estimator or strategy")
    validate_target(base_target)
    schedule = tuple(hashrate_changes)
    if not schedule or schedule[0][0] != 1:
        raise ValueError("hash-rate schedule must start at height 1")
    for start, numerator, denominator in schedule:
        if (any(not isinstance(v, int) or isinstance(v, bool)
                for v in (start, numerator, denominator))
                or start < 1 or numerator < 1 or denominator < 1):
            raise ValueError("invalid hash-rate schedule")

    arrival_rng = random.Random(seed)
    producer_rng = random.Random(seed ^ 0xA5C31F27)
    history: list[dict[str, int | bool]] = [{
        "height": 0, "actual_time": 0, "timestamp": 0,
        "mtp": 0, "attacker": False, "target": base_target,
    }]
    target = base_target
    for height in range(1, blocks + 1):
        if height > window and (height - 1) % window == 0:
            anchor_height = height - 1 - window
            intervals = [
                int(history[i]["timestamp"]) - int(history[i - 1]["timestamp"])
                for i in range(anchor_height + 1, height)
            ]
            elapsed = max(0, estimate_elapsed(intervals)[estimator])
            target = _next_target(target, elapsed, window, target_spacing)

        rate_num, rate_den = schedule[0][1], schedule[0][2]
        for start, numerator, denominator in schedule:
            if start <= height:
                rate_num, rate_den = numerator, denominator
        mean_interval = target_spacing * base_target * rate_den / (target * rate_num)
        actual_interval = max(1, int(arrival_rng.expovariate(1.0 / mean_interval) + 0.5))
        actual_time = int(history[-1]["actual_time"]) + actual_interval
        mtp = _mtp(history)
        attacker = producer_rng.randrange(100) < attacker_share_percent
        if attacker:
            timestamp = _choose_attacker_timestamp(
                strategy=strategy, estimator=estimator, history=history,
                actual_time=actual_time, mtp=mtp, height=height, window=window,
                forward_budget_seconds=forward_budget_seconds,
            )
        else:
            timestamp = max(actual_time, mtp + 1)
        history.append({
            "height": height, "actual_time": actual_time, "timestamp": timestamp,
            "mtp": mtp, "attacker": attacker, "target": target,
        })

    rows = history[1:]
    mtp_valid = all(int(row["timestamp"]) > int(row["mtp"]) for row in rows)
    drop_row = history[min(drop_height, blocks)]
    drop_actual = int(drop_row["actual_time"])
    ideal_target = min(POW_LIMIT, base_target * 2)
    lower_target = ideal_target * (100 - recovery_tolerance_percent) // 100
    upper_target = ideal_target * (100 + recovery_tolerance_percent) // 100
    recovery_blocks = -1
    recovery_seconds = -1
    recovery_confirmed = False
    for index, row in enumerate(rows):
        if int(row["height"]) < drop_height:
            continue
        confirmation = rows[index:index + window]
        if len(confirmation) != window:
            continue
        if all(lower_target <= int(item["target"]) <= upper_target for item in confirmation):
            confirmed_row = confirmation[-1]
            recovery_blocks = int(confirmed_row["height"]) - drop_height
            recovery_seconds = int(confirmed_row["actual_time"]) - drop_actual
            recovery_confirmed = True
            break
    post_drop = [row for row in rows if int(row["height"]) >= drop_height]
    intervals_after_drop = [
        int(post_drop[i]["actual_time"]) - int(history[int(post_drop[i]["height"]) - 1]["actual_time"])
        for i in range(len(post_drop))
    ]
    sorted_intervals = sorted(intervals_after_drop)
    p90_index = max(0, (90 * len(sorted_intervals) + 99) // 100 - 1)
    return {
        "attacker_blocks": sum(bool(row["attacker"]) for row in rows),
        "mtp_valid": mtp_valid,
        "max_timestamp_lead_seconds": max(
            int(row["timestamp"]) - int(row["actual_time"]) for row in rows
        ),
        "final_target_multiplier": int(rows[-1]["target"]) / base_target,
        "recovery_blocks": recovery_blocks,
        "recovery_seconds": recovery_seconds,
        "recovery_confirmed_for_one_window": recovery_confirmed,
        "post_drop_mean_interval_seconds": sum(intervals_after_drop) / len(intervals_after_drop),
        "final_20_block_mean_interval_seconds": sum(intervals_after_drop[-20:]) / len(intervals_after_drop[-20:]),
        "post_drop_p90_interval_seconds": sorted_intervals[p90_index],
        "blocks": blocks,
    }


def _percentile(values: Sequence[int], percentile: int) -> int:
    ordered = sorted(values)
    index = max(0, (percentile * len(ordered) + 99) // 100 - 1)
    return ordered[index]


def run_reference_sweep(
    *,
    seeds: Sequence[int] = tuple(range(20261201, 20261451)),
    blocks: int = 160,
    forward_budget_seconds: int = 600,
    drop_height: int = 81,
) -> dict[str, object]:
    """Run 250 paired seeds per configuration and return compact aggregate rows."""
    if not seeds:
        raise ValueError("at least one seed is required")
    configurations: list[dict[str, object]] = []
    for share in (0, 10, 30, 50):
        for window in (10, 20, 40):
            strategies = ("mtp_floor",) if share == 0 else STRATEGIES
            for strategy in strategies:
                for estimator in ESTIMATORS:
                    samples = [
                        simulate_adversarial_run(
                            blocks=blocks, seed=seed, attacker_share_percent=share,
                            window=window, estimator=estimator, strategy=strategy,
                            forward_budget_seconds=forward_budget_seconds,
                            drop_height=drop_height,
                            hashrate_changes=((1, 1, 1), (drop_height, 1, 2)),
                        )
                        for seed in seeds
                    ]
                    recovery = [int(s["recovery_blocks"]) for s in samples if int(s["recovery_blocks"]) >= 0]
                    recovery_seconds = [int(s["recovery_seconds"]) for s in samples if int(s["recovery_seconds"]) >= 0]
                    configurations.append({
                        "attacker_share_percent": share,
                        "window_blocks": window,
                        "strategy": strategy,
                        "estimator": estimator,
                        "samples": len(samples),
                        "mtp_valid_runs": sum(bool(s["mtp_valid"]) for s in samples),
                        "stable_recovery_runs": sum(bool(s["recovery_confirmed_for_one_window"]) for s in samples),
                        "median_recovery_blocks": median(recovery) if recovery else -1,
                        "p90_recovery_blocks": _percentile(recovery, 90) if recovery else -1,
                        "median_recovery_seconds": median(recovery_seconds) if recovery_seconds else -1,
                        "p90_recovery_seconds": _percentile(recovery_seconds, 90) if recovery_seconds else -1,
                        "median_post_drop_interval_seconds": median([
                            float(s["post_drop_mean_interval_seconds"]) for s in samples
                        ]),
                        "median_final_20_block_interval_seconds": median([
                            float(s["final_20_block_mean_interval_seconds"]) for s in samples
                        ]),
                        "p90_post_drop_interval_seconds": _percentile([
                            int(s["post_drop_p90_interval_seconds"]) for s in samples
                        ], 90),
                        "median_final_target_multiplier": median([
                            float(s["final_target_multiplier"]) for s in samples
                        ]),
                        "p90_max_timestamp_lead_seconds": _percentile([
                            int(s["max_timestamp_lead_seconds"]) for s in samples
                        ], 90),
                    })
    return {
        "format": "ahcha-adversarial-timestamp-sweep-v1",
        "status": "analysis-only; not consensus parameters or a security proof",
        "seeds": len(seeds),
        "blocks_per_run": blocks,
        "forward_budget_seconds": forward_budget_seconds,
        "drop_height": drop_height,
        "hashrate_schedule": [{"first_height": 1, "relative_rate": "1/1"},
                              {"first_height": drop_height, "relative_rate": "1/2"}],
        "configuration_count": len(configurations),
        "total_runs": len(configurations) * len(seeds),
        "configurations": configurations,
    }
