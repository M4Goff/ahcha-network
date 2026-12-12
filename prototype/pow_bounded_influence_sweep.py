"""Paired stochastic sweep for bounded-influence timestamp retargeting.

Analysis-only. Compares the bounded candidate with four prior estimators under
honest mining, MTP-floor under-reporting, and sequential forward timestamp bias.
The model includes exponential block arrivals and a sustained 50% hash-rate drop.
It is not a consensus implementation or security proof.
"""
from __future__ import annotations

import random
from statistics import median
from typing import Sequence

from pow_bounded_influence import estimate_bounded_window_elapsed
from pow_consensus import POW_LIMIT, validate_target
from pow_robust_time import estimate_elapsed
from pow_trimmed_exponential import estimate_trimmed_exponential_elapsed


ESTIMATORS = (
    "raw_endpoint_sum",
    "median_rate_scaled",
    "trimmed_mean_scaled",
    "mad_winsorized_sum",
    "bounded_influence",
    "trimmed_exponential_30",
)
STRATEGIES = ("mtp_floor", "forward_bias_120", "max_forward_600")


def _median(values: Sequence[int]) -> int:
    ordered = sorted(values)
    middle = len(ordered) // 2
    if len(ordered) % 2:
        return ordered[middle]
    return (ordered[middle - 1] + ordered[middle]) // 2


def _mtp(history: Sequence[dict[str, int | bool]]) -> int:
    return _median([int(row["timestamp"]) for row in history[-11:]])


def _elapsed(intervals: Sequence[int], estimator: str,
             target_spacing: int) -> int:
    if estimator == "bounded_influence":
        return estimate_bounded_window_elapsed(
            intervals, target_spacing=target_spacing
        )["estimated_elapsed"]
    if estimator == "trimmed_exponential_30":
        return max(0, estimate_trimmed_exponential_elapsed(intervals))
    return max(0, estimate_elapsed(intervals)[estimator])


def _next_target(parent_target: int, elapsed: int, window: int,
                 spacing: int, movement_cap_percent: int = 200) -> int:
    timespan = window * spacing
    bounded = max(max(1, timespan // 4), min(elapsed, timespan * 4))
    proposed = parent_target * bounded // timespan
    lower = max(1, parent_target * 100 // movement_cap_percent)
    upper = min(POW_LIMIT, parent_target * movement_cap_percent // 100)
    return max(lower, min(proposed, upper))


def simulate_bounded_sweep_run(
    *,
    blocks: int,
    seed: int,
    attacker_share_percent: int,
    window: int,
    estimator: str,
    strategy: str,
    forward_budget_seconds: int = 600,
    forward_bias_seconds: int = 120,
    target_spacing: int = 60,
    base_target: int = POW_LIMIT // 64,
    drop_height: int = 81,
    recovery_tolerance_percent: int = 20,
    movement_cap_percent: int = 200,
) -> dict[str, int | float | bool]:
    values = (blocks, seed, attacker_share_percent, window,
              forward_budget_seconds, forward_bias_seconds,
              target_spacing, drop_height, recovery_tolerance_percent,
              movement_cap_percent)
    if any(not isinstance(value, int) or isinstance(value, bool)
           for value in values):
        raise ValueError("simulation parameters must be integers")
    if blocks < 1 or window < 1 or target_spacing < 1:
        raise ValueError("blocks, window and spacing must be positive")
    if not 1 <= drop_height <= blocks:
        raise ValueError("drop_height must be within the simulated chain")
    if not 0 <= attacker_share_percent <= 100:
        raise ValueError("attacker share must be from 0 through 100")
    if forward_budget_seconds < 0 or forward_bias_seconds < 0:
        raise ValueError("timestamp bias budgets cannot be negative")
    if not 0 <= recovery_tolerance_percent < 100:
        raise ValueError("invalid recovery tolerance")
    if movement_cap_percent < 100:
        raise ValueError("movement cap must be at least 100 percent")
    if estimator not in ESTIMATORS:
        raise ValueError("unknown estimator")
    if attacker_share_percent == 0:
        if strategy != "honest":
            raise ValueError("zero attacker share requires honest strategy")
    elif strategy not in STRATEGIES:
        raise ValueError("unknown attacker strategy")
    validate_target(base_target)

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
                int(history[index]["timestamp"]) -
                int(history[index - 1]["timestamp"])
                for index in range(anchor_height + 1, height)
            ]
            elapsed = _elapsed(intervals, estimator, target_spacing)
            target = _next_target(
                target, elapsed, window, target_spacing,
                movement_cap_percent=movement_cap_percent,
            )

        # Total network hashrate falls by 50% at drop_height and remains there.
        relative_hashrate = 1.0 if height < drop_height else 0.5
        mean_interval = target_spacing * base_target / (target * relative_hashrate)
        actual_interval = max(
            1, int(arrival_rng.expovariate(1.0 / mean_interval) + 0.5)
        )
        actual_time = int(history[-1]["actual_time"]) + actual_interval
        mtp = _mtp(history)
        attacker = producer_rng.randrange(100) < attacker_share_percent

        if not attacker:
            timestamp = max(actual_time, mtp + 1)
        elif strategy == "mtp_floor":
            timestamp = mtp + 1
        elif strategy == "forward_bias_120":
            timestamp = max(mtp + 1, actual_time + forward_bias_seconds)
        elif strategy == "max_forward_600":
            timestamp = max(mtp + 1, actual_time + forward_budget_seconds)
        else:
            raise ValueError("unknown attacker strategy")

        history.append({
            "height": height, "actual_time": actual_time,
            "timestamp": timestamp, "mtp": mtp,
            "attacker": attacker, "target": target,
        })

    rows = history[1:]
    mtp_valid = all(int(row["timestamp"]) > int(row["mtp"]) for row in rows)
    drop_actual = int(history[drop_height]["actual_time"])
    ideal_target = min(POW_LIMIT, base_target * 2)
    lower_target = ideal_target * (100 - recovery_tolerance_percent) // 100
    upper_target = ideal_target * (100 + recovery_tolerance_percent) // 100

    recovery_blocks = -1
    recovery_seconds = -1
    for index, row in enumerate(rows):
        if int(row["height"]) < drop_height:
            continue
        confirmation = rows[index:index + window]
        if len(confirmation) != window:
            continue
        if all(lower_target <= int(item["target"]) <= upper_target
               for item in confirmation):
            final = confirmation[-1]
            recovery_blocks = int(final["height"]) - drop_height
            recovery_seconds = int(final["actual_time"]) - drop_actual
            break

    # Stronger recovery metric: from the reported block onward, the
    # target must stay inside the tolerance band through the final simulated
    # block. This detects a transient recovery followed by renewed drift.
    sustained_index = -1
    suffix_in_band = True
    for index in range(len(rows) - window, drop_height - 2, -1):
        row_target = int(rows[index]["target"])
        suffix_in_band = suffix_in_band and lower_target <= row_target <= upper_target
        if suffix_in_band:
            sustained_index = index
    sustained_recovery_blocks = -1
    sustained_recovery_seconds = -1
    if sustained_index >= 0:
        sustained_recovery_blocks = int(rows[sustained_index]["height"]) - drop_height
        sustained_recovery_seconds = (
            int(rows[-1]["actual_time"]) -
            int(rows[sustained_index]["actual_time"])
        )

    post_drop = [
        int(row["actual_time"]) -
        int(history[int(row["height"]) - 1]["actual_time"])
        for row in rows if int(row["height"]) >= drop_height
    ]
    ordered = sorted(post_drop)
    p90_index = max(0, (90 * len(ordered) + 99) // 100 - 1)
    final_intervals = post_drop[-20:]
    return {
        "attacker_blocks": sum(bool(row["attacker"]) for row in rows),
        "mtp_valid": mtp_valid,
        "max_timestamp_lead_seconds": max(
            int(row["timestamp"]) - int(row["actual_time"]) for row in rows
        ),
        "final_target_multiplier": int(rows[-1]["target"]) / base_target,
        "recovery_blocks": recovery_blocks,
        "recovery_seconds": recovery_seconds,
        "recovery_confirmed_for_one_window": recovery_blocks >= 0,
        "sustained_recovery_blocks": sustained_recovery_blocks,
        "sustained_recovery_seconds": sustained_recovery_seconds,
        "final_target_in_recovery_band": lower_target <= int(rows[-1]["target"]) <= upper_target,
        "post_drop_mean_interval_seconds": sum(post_drop) / len(post_drop),
        "final_20_block_mean_interval_seconds": sum(final_intervals) / len(final_intervals),
        "post_drop_p90_interval_seconds": ordered[p90_index],
        "blocks": blocks,
        "movement_cap_percent": movement_cap_percent,
    }


def _percentile(values: Sequence[int | float], percentile: int) -> int | float:
    ordered = sorted(values)
    index = max(0, (percentile * len(ordered) + 99) // 100 - 1)
    return ordered[index]



def run_movement_cap_sweep(
    *,
    seeds: Sequence[int] = tuple(range(20261201, 20261451)),
    blocks: int = 160,
    drop_height: int = 81,
) -> dict[str, object]:
    """Compare slower per-retarget target movement caps for bounded influence."""
    if not seeds:
        raise ValueError("at least one seed is required")
    configurations: list[dict[str, object]] = []
    for cap in (125, 150, 200):
        for share in (0, 50):
            for window in (10, 20, 40):
                strategies = ("honest",) if share == 0 else STRATEGIES
                for strategy in strategies:
                    samples = [
                        simulate_bounded_sweep_run(
                            blocks=blocks, seed=seed,
                            attacker_share_percent=share, window=window,
                            estimator="bounded_influence", strategy=strategy,
                            drop_height=drop_height,
                            movement_cap_percent=cap,
                        )
                        for seed in seeds
                    ]
                    sustained = [
                        sample for sample in samples
                        if int(sample["sustained_recovery_blocks"]) >= 0
                    ]
                    configurations.append({
                        "movement_cap_percent": cap,
                        "attacker_share_percent": share,
                        "window_blocks": window,
                        "strategy": strategy,
                        "samples": len(samples),
                        "sustained_recovery_runs": len(sustained),
                        "median_sustained_recovery_blocks": median([
                            int(s["sustained_recovery_blocks"]) for s in sustained
                        ]) if sustained else -1,
                        "median_final_target_multiplier": median([
                            float(s["final_target_multiplier"]) for s in samples
                        ]),
                        "median_final_20_block_interval_seconds": median([
                            float(s["final_20_block_mean_interval_seconds"])
                            for s in samples
                        ]),
                        "final_target_in_band_runs": sum(
                            bool(s["final_target_in_recovery_band"]) for s in samples
                        ),
                    })
    return {
        "format": "ahcha-bounded-influence-movement-cap-sweep-v1",
        "status": "analysis-only parameter sensitivity experiment",
        "seeds": len(seeds),
        "blocks_per_run": blocks,
        "configuration_count": len(configurations),
        "total_runs": len(configurations) * len(seeds),
        "movement_caps_percent": [125, 150, 200],
        "attacker_shares_percent": [0, 50],
        "windows_blocks": [10, 20, 40],
        "configurations": configurations,
    }


def run_bounded_influence_sweep(
    *,
    seeds: Sequence[int] = tuple(range(20261201, 20261451)),
    blocks: int = 160,
    drop_height: int = 81,
) -> dict[str, object]:
    """Run paired seeds over windows, attacker shares, strategies and estimators."""
    if not seeds:
        raise ValueError("at least one seed is required")
    configurations: list[dict[str, object]] = []
    for share in (0, 10, 30, 50):
        for window in (10, 20, 40):
            strategies = ("honest",) if share == 0 else STRATEGIES
            for strategy in strategies:
                for estimator in ESTIMATORS:
                    samples = [
                        simulate_bounded_sweep_run(
                            blocks=blocks, seed=seed,
                            attacker_share_percent=share, window=window,
                            estimator=estimator, strategy=strategy,
                            drop_height=drop_height,
                        )
                        for seed in seeds
                    ]
                    recovered = [
                        sample for sample in samples
                        if int(sample["recovery_blocks"]) >= 0
                    ]
                    sustained = [
                        sample for sample in samples
                        if int(sample["sustained_recovery_blocks"]) >= 0
                    ]
                    configurations.append({
                        "attacker_share_percent": share,
                        "window_blocks": window,
                        "strategy": strategy,
                        "estimator": estimator,
                        "samples": len(samples),
                        "mtp_valid_runs": sum(bool(s["mtp_valid"]) for s in samples),
                        "stable_recovery_runs": len(recovered),
                        "median_recovery_blocks": median([
                            int(s["recovery_blocks"]) for s in recovered
                        ]) if recovered else -1,
                        "p90_recovery_blocks": _percentile([
                            int(s["recovery_blocks"]) for s in recovered
                        ], 90) if recovered else -1,
                        "median_recovery_seconds": median([
                            int(s["recovery_seconds"]) for s in recovered
                        ]) if recovered else -1,
                        "p90_recovery_seconds": _percentile([
                            int(s["recovery_seconds"]) for s in recovered
                        ], 90) if recovered else -1,
                        "sustained_recovery_runs": len(sustained),
                        "median_sustained_recovery_blocks": median([
                            int(s["sustained_recovery_blocks"]) for s in sustained
                        ]) if sustained else -1,
                        "p90_sustained_recovery_blocks": _percentile([
                            int(s["sustained_recovery_blocks"]) for s in sustained
                        ], 90) if sustained else -1,
                        "median_sustained_recovery_seconds": median([
                            int(s["sustained_recovery_seconds"]) for s in sustained
                        ]) if sustained else -1,
                        "final_target_in_band_runs": sum(
                            bool(s["final_target_in_recovery_band"]) for s in samples
                        ),
                        "median_post_drop_interval_seconds": median([
                            float(s["post_drop_mean_interval_seconds"])
                            for s in samples
                        ]),
                        "median_final_20_block_interval_seconds": median([
                            float(s["final_20_block_mean_interval_seconds"])
                            for s in samples
                        ]),
                        "p90_post_drop_interval_seconds": _percentile([
                            int(s["post_drop_p90_interval_seconds"])
                            for s in samples
                        ], 90),
                        "median_final_target_multiplier": median([
                            float(s["final_target_multiplier"])
                            for s in samples
                        ]),
                        "p90_max_timestamp_lead_seconds": _percentile([
                            int(s["max_timestamp_lead_seconds"])
                            for s in samples
                        ], 90),
                    })
    return {
        "format": "ahcha-bounded-influence-sweep-v1",
        "status": "analysis-only; not consensus parameters or a security proof",
        "seeds": len(seeds),
        "blocks_per_run": blocks,
        "drop_height": drop_height,
        "attacker_shares_percent": [0, 10, 30, 50],
        "windows_blocks": [10, 20, 40],
        "strategies": ["honest", *STRATEGIES],
        "estimators": list(ESTIMATORS),
        "configuration_count": len(configurations),
        "total_runs": len(configurations) * len(seeds),
        "hashrate_schedule": [
            {"first_height": 1, "relative_rate": "1/1"},
            {"first_height": drop_height, "relative_rate": "1/2"},
        ],
        "recovery_definition": (
            "Transient: target remains within +/-20% of ideal 2x base target "
            "for one complete retarget window. Sustained: from the reported "
            "recovery block through the final simulated block, every target "
            "remains inside that band."
        ),
        "configurations": configurations,
    }
