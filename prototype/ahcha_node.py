"""Educational AHCHA chain prototype. NOT production consensus or a wallet.

SHA-256 and the leading-zero difficulty rule are temporary experiment choices.
They are not protocol commitments and provide no real-world security guarantee.
"""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
import time
from typing import Any

from mining_rewards import MiningRewardSchedule


def canonical_json(value: Any) -> bytes:
    """Stable JSON encoding so every node hashes the same representation."""
    return json.dumps(
        value, sort_keys=True, separators=(",", ":"), ensure_ascii=False
    ).encode("utf-8")


@dataclass(frozen=True)
class Block:
    height: int
    timestamp: int
    previous_hash: str
    data: tuple[dict[str, Any], ...]
    nonce: int
    difficulty: int
    block_hash: str

    def hash_payload(self) -> dict[str, Any]:
        return {
            "height": self.height,
            "timestamp": self.timestamp,
            "previous_hash": self.previous_hash,
            "data": list(self.data),
            "nonce": self.nonce,
            "difficulty": self.difficulty,
        }


def calculate_hash(payload: dict[str, Any]) -> str:
    return hashlib.sha256(canonical_json(payload)).hexdigest()


def meets_difficulty(block_hash: str, difficulty: int) -> bool:
    if not 0 <= difficulty <= 64:
        return False
    return block_hash.startswith("0" * difficulty)


def issuance_amount(data: tuple[dict[str, Any], ...]) -> int:
    """Return legacy generic issuance in atomic units; reject malformed entries."""
    records = [item for item in data if item.get("type") == "issuance"]
    if len(records) > 1:
        raise ValueError("A block may contain at most one issuance record")
    if not records:
        return 0
    amount = records[0].get("amount_units")
    if not isinstance(amount, int) or isinstance(amount, bool) or amount <= 0:
        raise ValueError("issuance amount_units must be a positive integer")
    return amount


def coinbase_amount(data: tuple[dict[str, Any], ...]) -> int:
    """Validate the prototype coinbase record and return its subsidy amount."""
    records = [item for item in data if item.get("type") == "coinbase"]
    if len(records) > 1:
        raise ValueError("A block may contain at most one coinbase record")
    if not records:
        return 0
    record = records[0]
    recipient = record.get("recipient")
    amount = record.get("amount_units")
    if not isinstance(recipient, str) or not recipient.strip():
        raise ValueError("coinbase recipient must be a non-empty string")
    if not isinstance(amount, int) or isinstance(amount, bool) or amount <= 0:
        raise ValueError("coinbase amount_units must be a positive integer")
    return amount


def mine_block(
    *,
    height: int,
    previous_hash: str,
    data: list[dict[str, Any]],
    difficulty: int = 2,
    timestamp: int | None = None,
    start_nonce: int = 0,
) -> Block:
    """Find a nonce for a demo block. Difficulty counts leading hex zeroes."""
    if not 0 <= difficulty <= 6:
        raise ValueError("Prototype difficulty must be between 0 and 6")
    if height < 0:
        raise ValueError("Block height cannot be negative")
    if not previous_hash:
        raise ValueError("Previous hash is required")
    stamp = int(time.time()) if timestamp is None else timestamp
    frozen_data = tuple(data)
    nonce = start_nonce
    while True:
        payload = {
            "height": height,
            "timestamp": stamp,
            "previous_hash": previous_hash,
            "data": list(frozen_data),
            "nonce": nonce,
            "difficulty": difficulty,
        }
        digest = calculate_hash(payload)
        if meets_difficulty(digest, difficulty):
            return Block(
                height, stamp, previous_hash, frozen_data,
                nonce, difficulty, digest
            )
        nonce += 1


class Chain:
    def __init__(
        self,
        difficulty: int = 2,
        max_supply_units: int | None = None,
        reward_schedule: MiningRewardSchedule | None = None,
    ) -> None:
        if not 0 <= difficulty <= 6:
            raise ValueError("Prototype difficulty must be between 0 and 6")
        if max_supply_units is not None and (
            not isinstance(max_supply_units, int)
            or isinstance(max_supply_units, bool)
            or max_supply_units <= 0
        ):
            raise ValueError("max_supply_units must be a positive integer")
        if reward_schedule is not None and not isinstance(
            reward_schedule, MiningRewardSchedule
        ):
            raise ValueError("reward_schedule must be a MiningRewardSchedule")
        if (reward_schedule is not None and max_supply_units is not None
                and reward_schedule.mining_allocation_units > max_supply_units):
            raise ValueError("Mining allocation cannot exceed the overall supply cap")
        self.difficulty = difficulty
        self.max_supply_units = max_supply_units
        self.reward_schedule = reward_schedule
        self.blocks: list[Block] = []
        genesis = mine_block(
            height=0,
            previous_hash="0" * 64,
            data=[{"type": "genesis", "network": "AHCHA-TEST-ONLY"}],
            difficulty=difficulty,
            timestamp=1,
        )
        self.blocks.append(genesis)

    @property
    def tip(self) -> Block:
        return self.blocks[-1]

    def add_demo_block(self, data: list[dict[str, Any]], timestamp: int) -> Block:
        block = mine_block(
            height=len(self.blocks),
            previous_hash=self.tip.block_hash,
            data=data,
            difficulty=self.difficulty,
            timestamp=timestamp,
        )
        self.blocks.append(block)
        if not self.is_valid():
            self.blocks.pop()
            raise ValueError("Block violates chain or issuance rules")
        return block

    def is_valid(self) -> bool:
        if not self.blocks:
            return False
        total_issued = 0
        total_mined = 0
        for index, block in enumerate(self.blocks):
            if block.height != index:
                return False
            if block.difficulty != self.difficulty:
                return False
            if calculate_hash(block.hash_payload()) != block.block_hash:
                return False
            if not meets_difficulty(block.block_hash, block.difficulty):
                return False
            if index == 0:
                if block.previous_hash != "0" * 64:
                    return False
                if any(item.get("type") in ("issuance", "coinbase")
                       for item in block.data):
                    return False
            else:
                previous = self.blocks[index - 1]
                if block.previous_hash != previous.block_hash:
                    return False
                if block.timestamp < previous.timestamp:
                    return False
            try:
                if self.reward_schedule is None:
                    if any(item.get("type") == "coinbase" for item in block.data):
                        return False
                    amount = issuance_amount(block.data)
                else:
                    if any(item.get("type") == "issuance" for item in block.data):
                        return False
                    amount = coinbase_amount(block.data)
                    if amount:
                        allowed = self.reward_schedule.claimable_units(
                            block.height, total_mined
                        )
                        if amount > allowed:
                            return False
                        total_mined += amount
                        if total_mined > self.reward_schedule.mining_allocation_units:
                            return False
            except (AttributeError, TypeError, ValueError):
                return False
            if amount:
                # Issuance is forbidden until this chain has an explicit cap.
                if self.max_supply_units is None:
                    return False
                total_issued += amount
                if total_issued > self.max_supply_units:
                    return False
        return True
