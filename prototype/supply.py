"""Experimental issuance-cap accounting helper.

This is an isolated accounting primitive for tests. It is not connected to
block validation, mining rewards, coinbase transactions, or network consensus.
"""
from __future__ import annotations


class SupplyTracker:
    """Track cumulative issuance against an explicitly supplied atomic-unit cap."""

    def __init__(self, max_supply_units: int) -> None:
        if (not isinstance(max_supply_units, int)
                or isinstance(max_supply_units, bool)
                or max_supply_units <= 0):
            raise ValueError("max_supply_units must be a positive integer")
        self.max_supply_units = max_supply_units
        self.total_issued_units = 0

    @property
    def remaining_units(self) -> int:
        return self.max_supply_units - self.total_issued_units

    def issue(self, amount_units: int) -> int:
        """Record issuance if it is positive and does not exceed the cap."""
        if (not isinstance(amount_units, int)
                or isinstance(amount_units, bool)
                or amount_units <= 0):
            raise ValueError("issuance amount must be a positive integer")
        new_total = self.total_issued_units + amount_units
        if new_total > self.max_supply_units:
            raise ValueError("issuance would exceed the maximum supply")
        self.total_issued_units = new_total
        return self.total_issued_units
