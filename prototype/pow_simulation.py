"""Deterministic scenario model for the draft AHCHA PoW retarget rule.

This is an analytical timing model, not a miner, benchmark, or consensus rule.
It assumes expected block intervals and deliberately does not model hash
variance, network propagation, timestamp games under MTP, or adversarial miners.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable

from pow_consensus import POW_LIMIT, TARGET_SPACING, calculate_next_target, target_to_hex


@dataclass(frozen=True)
class HashrateChange:
    start_height: int
    numerator: int
    denominator: int = 1


def simulate(*, blocks: int, base_target: int,
             hashrate_changes: Iterable[HashrateChange] = (HashrateChange(1, 1),),
             timestamp_bias_per_block: int = 0) -> list[dict[str, int]]:
    """Return deterministic expected-time blocks for a specified hash-rate path.

    Hash-rate ratios are exact positive fractions. A positive timestamp bias
    models timestamps consistently running ahead of expected elapsed time;
    a negative bias models timestamps lagging. MTP validation is intentionally
    not simulated here, so biased scenarios are diagnostic only.
    """
    if not isinstance(blocks, int) or isinstance(blocks, bool) or blocks < 1:
        raise ValueError("blocks must be a positive integer")
    if not isinstance(timestamp_bias_per_block, int) or isinstance(timestamp_bias_per_block, bool):
        raise ValueError("timestamp_bias_per_block must be an integer")
    if not isinstance(base_target, int) or isinstance(base_target, bool) or not 1 <= base_target <= POW_LIMIT:
        raise ValueError("base_target must be a valid 256-bit target")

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

    history = [{"height": 0, "timestamp": 0, "target": base_target}]
    change_index = 0
    for height in range(1, blocks + 1):
        while (change_index + 1 < len(changes)
               and changes[change_index + 1].start_height <= height):
            change_index += 1
        rate = changes[change_index]
        target = calculate_next_target(height, history)
        numerator = TARGET_SPACING * base_target * rate.denominator
        denominator = target * rate.numerator
        expected_seconds = max(1, (numerator + denominator - 1) // denominator)
        elapsed = max(1, expected_seconds + timestamp_bias_per_block)
        history.append({"height": height,
                        "timestamp": history[-1]["timestamp"] + elapsed,
                        "target": target})
    return history


def summarize(history: list[dict[str, int]]) -> dict[str, int | str]:
    if len(history) < 2:
        raise ValueError("at least one mined block is required")
    elapsed = history[-1]["timestamp"] - history[0]["timestamp"]
    intervals = len(history) - 1
    return {"blocks": intervals, "elapsed_seconds": elapsed,
            "average_seconds_per_block": elapsed // intervals,
            "final_target_hex": target_to_hex(history[-1]["target"])}
