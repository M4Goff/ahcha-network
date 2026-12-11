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
    def __init__(self, difficulty: int = 2) -> None:
        if not 0 <= difficulty <= 6:
            raise ValueError("Prototype difficulty must be between 0 and 6")
        self.difficulty = difficulty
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
        return block

    def is_valid(self) -> bool:
        if not self.blocks:
            return False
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
            else:
                previous = self.blocks[index - 1]
                if block.previous_hash != previous.block_hash:
                    return False
                if block.timestamp < previous.timestamp:
                    return False
        return True
