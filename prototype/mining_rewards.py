"""Experimental deterministic block-subsidy schedule for ALAP.

All monetary values are integer atomic units. Decimal precision and the
network's final reward parameters are deliberately supplied by the caller.
This module does not create transactions or validate coinbase outputs.
"""
from __future__ import annotations

from dataclasses import dataclass


def _positive_integer(value: int, name: str) -> None:
    if not isinstance(value, int) or isinstance(value, bool) or value <= 0:
        raise ValueError(f"{name} must be a positive integer")


@dataclass(frozen=True)
class MiningRewardSchedule:
    """A halving schedule bounded by a separate mining-allocation ceiling."""

    initial_subsidy_units: int
    halving_interval: int
    mining_allocation_units: int

    def __post_init__(self) -> None:
        _positive_integer(self.initial_subsidy_units, "initial_subsidy_units")
        _positive_integer(self.halving_interval, "halving_interval")
        _positive_integer(self.mining_allocation_units, "mining_allocation_units")

    def subsidy_for_height(self, height: int) -> int:
        """Maximum scheduled subsidy at a block height; genesis has no reward."""
        if not isinstance(height, int) or isinstance(height, bool) or height < 0:
            raise ValueError("height must be a non-negative integer")
        if height == 0:
            return 0
        era = (height - 1) // self.halving_interval
        return self.initial_subsidy_units >> era

    def claimable_units(self, height: int, already_mined_units: int) -> int:
        """Return the maximum new issuance after applying the mining pool cap."""
        if (not isinstance(already_mined_units, int)
                or isinstance(already_mined_units, bool)
                or already_mined_units < 0):
            raise ValueError("already_mined_units must be a non-negative integer")
        if already_mined_units > self.mining_allocation_units:
            raise ValueError("already_mined_units exceeds the mining allocation")
        remaining = self.mining_allocation_units - already_mined_units
        return min(self.subsidy_for_height(height), remaining)

    @property
    def total_scheduled_units(self) -> int:
        """Total subsidy implied by the halving curve before allocation capping."""
        total = 0
        reward = self.initial_subsidy_units
        while reward:
            total += reward * self.halving_interval
            reward >>= 1
        return total

    @property
    def maximum_mineable_units(self) -> int:
        """Upper bound on mining issuance after applying the allocation ceiling."""
        return min(self.total_scheduled_units, self.mining_allocation_units)
