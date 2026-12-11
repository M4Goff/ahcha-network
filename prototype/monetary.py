"""Experimental ALAP amount conversion helpers.

Decimal precision is supplied explicitly by the caller. No ALAP consensus
precision is selected by this module; the final value remains a protocol
decision requiring review.
"""
from __future__ import annotations

from decimal import Decimal, InvalidOperation


def to_atomic_units(amount: str | int | Decimal, decimals: int) -> int:
    """Convert a human-readable amount to integer atomic units exactly."""
    if not isinstance(decimals, int) or isinstance(decimals, bool) or decimals < 0 or decimals > 18:
        raise ValueError("decimals must be an integer from 0 to 18")
    try:
        value = Decimal(str(amount))
    except (InvalidOperation, ValueError) as exc:
        raise ValueError("amount must be a valid decimal number") from exc
    if not value.is_finite() or value <= 0:
        raise ValueError("amount must be finite and positive")
    scaled = value * (10 ** decimals)
    if scaled != scaled.to_integral_value():
        raise ValueError("amount has more fractional digits than allowed")
    return int(scaled)


def from_atomic_units(units: int, decimals: int) -> str:
    """Format integer atomic units without floating-point arithmetic."""
    if not isinstance(decimals, int) or isinstance(decimals, bool) or decimals < 0 or decimals > 18:
        raise ValueError("decimals must be an integer from 0 to 18")
    if not isinstance(units, int) or isinstance(units, bool) or units < 0:
        raise ValueError("units must be a non-negative integer")
    value = Decimal(units).scaleb(-decimals)
    return format(value, "f")
