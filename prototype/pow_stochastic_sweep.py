"""Multi-seed stochastic PoW retarget comparisons (analysis-only).

All candidate windows receive the same seed set and hashrate schedules. The
output is descriptive simulation evidence, not a consensus test vector.
"""
from __future__ import annotations

import math
from typing import Iterable, Mapping, Sequence

from pow_consensus import POW_LIMIT
from pow_simulation import HashrateChange
from pow_stochastic_simulation import simulate_stochastic


def _nearest_rank(values: Sequence[int], percentile: int) -> int:
    if not values or not 1 <= percentile <= 100:
        raise ValueError("invalid percentile input")
    ordered = sorted(values)
    return ordered[math.ceil(percentile * len(ordered) / 100) - 1]


def default_hashrate_scenarios() -> dict[str, tuple[HashrateChange, ...]]:
    """Shared scenarios; change points are block heights, rates are relative."""
    return {
        "steady": (HashrateChange(1, 1),),
        "drop_50_percent": (HashrateChange(1, 1), HashrateChange(201, 1, 2)),
        "increase_2x": (HashrateChange(1, 1), HashrateChange(201, 2)),
        "drop_90_then_recover": (
            HashrateChange(1, 1),
            HashrateChange(201, 1, 10),
            HashrateChange(601, 1),
        ),
    }


def run_seed_sweep(
    *,
    seeds: Iterable[int],
    blocks: int,
    base_target: int,
    windows: Iterable[int] = (10, 20, 40),
    scenarios: Mapping[str, Iterable[HashrateChange]] | None = None,
    target_spacing: int = 60,
) -> dict[str, object]:
    """Run paired simulations and aggregate interval/target distributions.

    Percentiles use the nearest-rank definition. The same seed is deliberately
    reused across windows and scenarios to make comparisons reproducible.
    """
    seed_list = tuple(seeds)
    window_list = tuple(windows)
    scenario_map = scenarios if scenarios is not None else default_hashrate_scenarios()
    if not seed_list or any(not isinstance(s, int) or isinstance(s, bool) for s in seed_list):
        raise ValueError("seeds must be a non-empty sequence of integers")
    if len(set(seed_list)) != len(seed_list):
        raise ValueError("seeds must be unique")
    if not window_list or any(not isinstance(w, int) or isinstance(w, bool) or w < 1
                              for w in window_list):
        raise ValueError("windows must be positive integers")
    if len(set(window_list)) != len(window_list):
        raise ValueError("windows must be unique")
    if not isinstance(blocks, int) or isinstance(blocks, bool) or blocks < 1:
        raise ValueError("blocks must be a positive integer")
    if not isinstance(base_target, int) or isinstance(base_target, bool) or not 1 <= base_target <= POW_LIMIT:
        raise ValueError("base_target is outside the valid PoW range")
    if not isinstance(target_spacing, int) or isinstance(target_spacing, bool) or target_spacing < 1:
        raise ValueError("target_spacing must be a positive integer")
    if not scenario_map:
        raise ValueError("at least one scenario is required")

    results: dict[str, object] = {
        "format": "ahcha-pow-stochastic-sweep-v1",
        "method": "paired-seeds; exponential arrivals; nearest-rank percentiles",
        "seed_count": len(seed_list),
        "seeds": list(seed_list),
        "blocks_per_run": blocks,
        "base_target_hex": f"{base_target:064x}",
        "target_spacing_seconds": target_spacing,
        "windows": {},
    }
    window_results: dict[str, object] = {}
    for window in window_list:
        scenario_results: dict[str, object] = {}
        for scenario_name, schedule in scenario_map.items():
            intervals: list[int] = []
            final_targets: list[int] = []
            run_means: list[float] = []
            for seed in seed_list:
                history = simulate_stochastic(
                    blocks=blocks,
                    base_target=base_target,
                    seed=seed,
                    window=window,
                    hashrate_changes=tuple(schedule),
                    target_spacing=target_spacing,
                )
                run_intervals = [
                    history[i]["timestamp"] - history[i - 1]["timestamp"]
                    for i in range(1, len(history))
                ]
                intervals.extend(run_intervals)
                final_targets.append(history[-1]["target"])
                run_means.append(sum(run_intervals) / len(run_intervals))
            scenario_results[scenario_name] = {
                "runs": len(seed_list),
                "sampled_blocks": len(intervals),
                "mean_of_run_means_seconds": sum(run_means) / len(run_means),
                "pooled_mean_seconds": sum(intervals) / len(intervals),
                "median_interval_seconds": _nearest_rank(intervals, 50),
                "p90_interval_seconds": _nearest_rank(intervals, 90),
                "p99_interval_seconds": _nearest_rank(intervals, 99),
                "maximum_interval_seconds": max(intervals),
                "mean_final_target": sum(final_targets) / len(final_targets),
                "median_final_target": _nearest_rank(final_targets, 50),
                "minimum_final_target": min(final_targets),
                "maximum_final_target": max(final_targets),
            }
        window_results[str(window)] = scenario_results
    results["windows"] = window_results
    return results
