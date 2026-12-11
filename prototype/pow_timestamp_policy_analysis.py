"""Exploratory timestamp-policy comparisons; none of these policies is consensus-active."""
from __future__ import annotations

from typing import Sequence

from pow_consensus import (
    POW_LIMIT, TARGET_SPACING, RETARGET_INTERVAL, TARGET_TIMESPAN,
    MIN_TIMESPAN, MAX_TIMESPAN, validate_target,
)


def median_timestamp_at(history: Sequence[dict[str, int]], height: int) -> int:
    """Median of up to 11 timestamps ending at the requested height."""
    if not isinstance(height, int) or isinstance(height, bool) or height < 0 or height >= len(history):
        raise ValueError("height is outside supplied history")
    window = history[max(0, height - 10):height + 1]
    if not window or window[-1]["height"] != height:
        raise ValueError("history must contain the requested height")
    values = sorted(item["timestamp"] for item in window)
    return values[len(values) // 2]


def simulate_mtp_endpoint_retarget(*, blocks: int, base_target: int,
                                   timestamp_advance_per_block: int) -> list[dict[str, int]]:
    """Compare MTP-window endpoints while retaining raw timestamps for first retarget.

    This is deliberately a diagnostic variant. The first retarget uses the
    existing raw genesis-to-parent interval because a full prior MTP window
    does not exist at genesis. Later retargets use the difference between
    MTP(parent) and MTP(anchor).
    """
    _validate_simulation_inputs(blocks, base_target, timestamp_advance_per_block)
    history = [{"height": 0, "timestamp": 0, "target": base_target}]
    for height in range(1, blocks + 1):
        parent = history[-1]
        target = parent["target"]
        if (height - 1) % RETARGET_INTERVAL == 0 and height - 1 >= RETARGET_INTERVAL:
            anchor_height = parent["height"] - RETARGET_INTERVAL
            anchor = history[anchor_height]
            if parent["height"] == RETARGET_INTERVAL:
                elapsed = parent["timestamp"] - anchor["timestamp"]
            else:
                elapsed = (median_timestamp_at(history, parent["height"])
                           - median_timestamp_at(history, anchor_height))
            elapsed = max(MIN_TIMESPAN, min(elapsed, MAX_TIMESPAN))
            target = max(1, min((target * elapsed) // TARGET_TIMESPAN, POW_LIMIT))
        history.append({
            "height": height,
            "timestamp": parent["timestamp"] + timestamp_advance_per_block,
            "target": target,
        })
    return history


def validate_mtp_relative_timestamp_cap(candidate_timestamp: int, previous_timestamps: Sequence[int],
                                        max_forward_from_mtp: int) -> None:
    """Reject timestamps outside (MTP, MTP + cap]; useful only for policy analysis."""
    if (not isinstance(candidate_timestamp, int) or isinstance(candidate_timestamp, bool)
            or candidate_timestamp < 0):
        raise ValueError("candidate_timestamp must be a non-negative integer")
    if (not previous_timestamps or any(not isinstance(value, int) or isinstance(value, bool)
                                       or value < 0 for value in previous_timestamps)):
        raise ValueError("previous_timestamps must contain non-negative integers")
    if (not isinstance(max_forward_from_mtp, int) or isinstance(max_forward_from_mtp, bool)
            or max_forward_from_mtp < 1):
        raise ValueError("max_forward_from_mtp must be a positive integer")
    ordered = sorted(previous_timestamps[-11:])
    mtp = ordered[len(ordered) // 2]
    if not mtp < candidate_timestamp <= mtp + max_forward_from_mtp:
        raise ValueError("candidate timestamp is outside the MTP-relative forward bound")


def simulate_mtp_relative_timestamp_cap(*, blocks: int, base_target: int,
                                        proposed_advance_per_block: int,
                                        max_forward_from_mtp: int) -> list[dict[str, int]]:
    """Apply a diagnostic upper bound relative to prior MTP, then raw retargeting.

    The cap is a candidate historical-consensus constraint, not a recommended
    rule. It intentionally exposes the trade-off: honest long gaps can fail it.
    """
    _validate_simulation_inputs(blocks, base_target, proposed_advance_per_block)
    if (not isinstance(max_forward_from_mtp, int)
            or isinstance(max_forward_from_mtp, bool) or max_forward_from_mtp < 1):
        raise ValueError("max_forward_from_mtp must be a positive integer")

    history = [{"height": 0, "timestamp": 0, "target": base_target}]
    for height in range(1, blocks + 1):
        parent = history[-1]
        prior = sorted(item["timestamp"] for item in history[-11:])
        mtp = prior[len(prior) // 2]
        proposed = parent["timestamp"] + proposed_advance_per_block
        timestamp = min(proposed, mtp + max_forward_from_mtp)
        if timestamp <= mtp:
            raise ValueError("timestamp cap leaves no valid timestamp above MTP")
        target = parent["target"]
        if (height - 1) % RETARGET_INTERVAL == 0 and height - 1 >= RETARGET_INTERVAL:
            elapsed = parent["timestamp"] - history[parent["height"] - RETARGET_INTERVAL]["timestamp"]
            elapsed = max(MIN_TIMESPAN, min(elapsed, MAX_TIMESPAN))
            target = max(1, min((target * elapsed) // TARGET_TIMESPAN, POW_LIMIT))
        history.append({"height": height, "timestamp": timestamp, "target": target})
    return history


def _validate_simulation_inputs(blocks: int, base_target: int,
                                timestamp_advance_per_block: int) -> None:
    if not isinstance(blocks, int) or isinstance(blocks, bool) or blocks < 1:
        raise ValueError("blocks must be a positive integer")
    validate_target(base_target)
    if (not isinstance(timestamp_advance_per_block, int)
            or isinstance(timestamp_advance_per_block, bool)
            or timestamp_advance_per_block < 1):
        raise ValueError("timestamp_advance_per_block must be a positive integer")
