"""Deterministic numeric-target PoW and difficulty-retarget draft.

This module is an isolated consensus-design milestone. It is NOT yet wired into
Block/Chain; activation requires a versioned header migration and review.
All consensus arithmetic is integer-only.
"""
from __future__ import annotations

from typing import Any, Sequence

POW_BITS = 256
POW_LIMIT = (1 << POW_BITS) - 1
TARGET_SPACING = 60
RETARGET_INTERVAL = 10
TARGET_TIMESPAN = TARGET_SPACING * RETARGET_INTERVAL
MIN_TIMESPAN = TARGET_TIMESPAN // 4
MAX_TIMESPAN = TARGET_TIMESPAN * 4


def validate_target(target: int) -> None:
    if not isinstance(target, int) or isinstance(target, bool):
        raise ValueError("target must be an integer")
    if not 1 <= target <= POW_LIMIT:
        raise ValueError("target must be in the unsigned 256-bit range [1, 2^256-1]")


def target_to_hex(target: int) -> str:
    validate_target(target)
    return f"{target:064x}"


def target_from_hex(value: str) -> int:
    if (not isinstance(value, str) or len(value) != 64
            or any(ch not in "0123456789abcdef" for ch in value)):
        raise ValueError("target must be exactly 64 lowercase hexadecimal characters")
    target = int(value, 16)
    validate_target(target)
    return target


def hash_meets_target(block_hash: str, target: int) -> bool:
    validate_target(target)
    if (not isinstance(block_hash, str) or len(block_hash) != 64
            or any(ch not in "0123456789abcdef" for ch in block_hash)):
        return False
    return int(block_hash, 16) <= target


def block_work(target: int) -> int:
    """Return exact expected work: floor(2^256 / (target + 1))."""
    validate_target(target)
    return (1 << POW_BITS) // (target + 1)


def calculate_next_target(
    candidate_height: int,
    previous_blocks: Sequence[Any],
    *,
    pow_limit: int = POW_LIMIT,
) -> int:
    """Calculate target for candidate block using its parent branch history.

    Retargets at candidate heights 11, 21, 31, ... . At each boundary,
    elapsed time is measured across exactly 10 timestamp intervals: parent
    height H-1 minus ancestor height H-11. Elapsed time is clamped to
    [150, 2400] seconds. Integer division rounds the new target downward.
    """
    if (not isinstance(candidate_height, int) or isinstance(candidate_height, bool)
            or candidate_height < 1):
        raise ValueError("candidate_height must be a positive integer")
    validate_target(pow_limit)
    if not previous_blocks:
        raise ValueError("previous_blocks must include the parent block")

    # Validate a contiguous branch-local history window. A consensus function
    # must not silently accept reordered, duplicated, or skipped heights.
    previous_heights = []
    for block in previous_blocks:
        height = _field(block, "height")
        timestamp = _field(block, "timestamp")
        target = _field(block, "target")
        if height < 0:
            raise ValueError("block height must be non-negative")
        _validate_timestamp(timestamp)
        validate_target(target)
        if target > pow_limit:
            raise ValueError("history target exceeds the configured proof-of-work limit")
        if previous_heights and height != previous_heights[-1] + 1:
            raise ValueError("previous_blocks must be in strictly contiguous height order")
        previous_heights.append(height)

    parent = previous_blocks[-1]
    parent_height = _field(parent, "height")
    parent_timestamp = _field(parent, "timestamp")
    parent_target = _field(parent, "target")
    if parent_height != candidate_height - 1:
        raise ValueError("parent height does not match candidate height")
    validate_target(parent_target)
    if parent_target > pow_limit:
        raise ValueError("parent target exceeds the configured proof-of-work limit")
    _validate_timestamp(parent_timestamp)

    if (candidate_height - 1) % RETARGET_INTERVAL != 0:
        return min(parent_target, pow_limit)

    anchor_height = parent_height - RETARGET_INTERVAL
    if anchor_height < 0:
        return min(parent_target, pow_limit)
    anchor = None
    for block in previous_blocks:
        if _field(block, "height") == anchor_height:
            anchor = block
            break
    if anchor is None:
        raise ValueError("retarget history is missing its anchor block")
    anchor_timestamp = _field(anchor, "timestamp")
    _validate_timestamp(anchor_timestamp)

    elapsed = parent_timestamp - anchor_timestamp
    elapsed = max(MIN_TIMESPAN, min(elapsed, MAX_TIMESPAN))
    next_target = (parent_target * elapsed) // TARGET_TIMESPAN
    return max(1, min(next_target, pow_limit))


def _field(block: Any, name: str) -> int:
    try:
        value = block[name] if isinstance(block, dict) else getattr(block, name)
    except (KeyError, AttributeError, TypeError):
        raise ValueError(f"block history entry is missing {name}") from None
    if not isinstance(value, int) or isinstance(value, bool):
        raise ValueError(f"block {name} must be an integer")
    return value


def _validate_timestamp(timestamp: int) -> None:
    if timestamp < 0:
        raise ValueError("block timestamp must be non-negative")
