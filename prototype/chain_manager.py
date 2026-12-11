"""Bounded competing-branch storage and deterministic fork choice.

This is an explicitly provisional rule for the current fixed-difficulty prototype:
each non-genesis block contributes 16 ** difficulty work units. Equal-work
branches are ordered by lexicographically larger tip hash. This is NOT a
finalizable AHCHA consensus rule: the current PoW and difficulty model are
experimental and must be replaced/reviewed before a public network.
"""
from __future__ import annotations

from dataclasses import dataclass
import threading
from typing import Any

from ahcha_node import Block, Chain


@dataclass(frozen=True)
class ChainUpdate:
    accepted: bool
    active_chain_changed: bool
    old_tip: str
    new_tip: str
    reorg_depth: int
    disconnected_blocks: tuple[Block, ...] = ()
    connected_blocks: tuple[Block, ...] = ()


class ChainManager:
    """Keep validated side branches and select the best known branch.

    All candidate paths are replayed from the configured genesis through the
    existing full Chain validator. Storage and path lengths are bounded.
    """

    def __init__(
        self,
        chain: Chain,
        *,
        max_retained_blocks: int = 10_000,
        max_reorg_depth: int = 256,
    ) -> None:
        if not isinstance(chain, Chain) or not chain.is_valid():
            raise ValueError("ChainManager requires a fully valid initial chain")
        for value, name in (
            (max_retained_blocks, "max_retained_blocks"),
            (max_reorg_depth, "max_reorg_depth"),
        ):
            if not isinstance(value, int) or isinstance(value, bool) or value < 1:
                raise ValueError(f"{name} must be a positive integer")
        if max_retained_blocks < len(chain.blocks):
            raise ValueError("retained-block limit is smaller than the active chain")
        self._lock = threading.RLock()
        self.chain = Chain(
            difficulty=chain.difficulty,
            max_supply_units=chain.max_supply_units,
            reward_schedule=chain.reward_schedule,
        )
        self.chain.blocks = list(chain.blocks)
        self.max_retained_blocks = max_retained_blocks
        self.max_reorg_depth = max_reorg_depth
        self._blocks: dict[str, Block] = {
            block.block_hash: block for block in chain.blocks
        }
        self._genesis_hash = chain.blocks[0].block_hash

    @property
    def retained_block_count(self) -> int:
        with self._lock:
            return len(self._blocks)

    @property
    def active_chain(self) -> Chain:
        with self._lock:
            return self.chain

    def _path_to_genesis(self, tip: Block) -> list[Block]:
        reverse_path = [tip]
        current = tip
        while current.block_hash != self._genesis_hash:
            parent = self._blocks.get(current.previous_hash)
            if parent is None or parent.height + 1 != current.height:
                raise ValueError("candidate branch does not connect to configured genesis")
            reverse_path.append(parent)
            if len(reverse_path) > self.max_retained_blocks:
                raise ValueError("candidate branch exceeds retained-chain limit")
            current = parent
        return list(reversed(reverse_path))

    def _validated_candidate(self, block: Block) -> Chain:
        if not isinstance(block, Block):
            raise ValueError("candidate must be a Block")
        for field in ("height", "timestamp", "nonce", "difficulty"):
            value = getattr(block, field)
            if not isinstance(value, int) or isinstance(value, bool) or value < 0:
                raise ValueError(f"candidate {field} must be a non-negative integer")
        for field in ("previous_hash", "block_hash"):
            value = getattr(block, field)
            if (not isinstance(value, str) or len(value) != 64
                    or any(char not in "0123456789abcdef" for char in value)):
                raise ValueError(f"candidate {field} must be a lowercase 32-byte hash")
        if not isinstance(block.data, tuple) or any(not isinstance(item, dict) for item in block.data):
            raise ValueError("candidate data must be a tuple of objects")
        if block.difficulty != self.chain.difficulty:
            raise ValueError("candidate difficulty differs from the configured network")
        if block.block_hash in self._blocks:
            raise ValueError("duplicate block")
        parent = self._blocks.get(block.previous_hash)
        if parent is None:
            raise ValueError("unknown parent; synchronize its ancestors first")
        if block.height != parent.height + 1:
            raise ValueError("candidate height does not follow its parent")
        if len(self._blocks) >= self.max_retained_blocks:
            raise ValueError("retained branch storage limit reached")
        path = self._path_to_genesis(parent) + [block]
        candidate = Chain(
            difficulty=self.chain.difficulty,
            max_supply_units=self.chain.max_supply_units,
            reward_schedule=self.chain.reward_schedule,
        )
        candidate.blocks = path
        if not candidate.is_valid():
            raise ValueError("candidate branch fails full consensus validation")
        return candidate

    @staticmethod
    def chainwork(chain: Chain) -> int:
        """Provisional cumulative work for constant leading-zero difficulty."""
        return sum(16 ** block.difficulty for block in chain.blocks[1:])

    @classmethod
    def _rank(cls, chain: Chain) -> tuple[int, str]:
        return cls.chainwork(chain), chain.tip.block_hash

    def add_block(self, block: Block) -> ChainUpdate:
        with self._lock:
            return self._add_block_unlocked(block)

    def _add_block_unlocked(self, block: Block) -> ChainUpdate:
        old_tip = self.chain.tip.block_hash
        old_chain = self.chain
        if isinstance(block, Block) and block.block_hash in self._blocks:
            return ChainUpdate(
                accepted=False,
                active_chain_changed=False,
                old_tip=old_tip,
                new_tip=old_tip,
                reorg_depth=0,
            )
        candidate = self._validated_candidate(block)
        self._blocks[block.block_hash] = block

        current_rank = self._rank(old_chain)
        candidate_rank = self._rank(candidate)
        if candidate_rank <= current_rank:
            return ChainUpdate(
                accepted=True,
                active_chain_changed=False,
                old_tip=old_tip,
                new_tip=old_tip,
                reorg_depth=0,
            )

        common = {item.block_hash: item.height for item in old_chain.blocks}
        fork_height = max(
            (common[item.block_hash] for item in candidate.blocks
             if item.block_hash in common),
            default=-1,
        )
        reorg_depth = old_chain.tip.height - fork_height
        disconnected = tuple(old_chain.blocks[fork_height + 1:])
        connected = tuple(candidate.blocks[fork_height + 1:])
        if reorg_depth > self.max_reorg_depth:
            del self._blocks[block.block_hash]
            raise ValueError("candidate requires a reorganization beyond local safety limit")

        self.chain = candidate
        return ChainUpdate(
            accepted=True,
            active_chain_changed=True,
            old_tip=old_tip,
            new_tip=candidate.tip.block_hash,
            reorg_depth=reorg_depth,
            disconnected_blocks=disconnected,
            connected_blocks=connected,
        )

    def get_block(self, block_hash: str) -> Block | None:
        with self._lock:
            return self._blocks.get(block_hash)

    def locator(self, limit: int = 32) -> list[str]:
        with self._lock:
            return self._locator_unlocked(limit)

    def _locator_unlocked(self, limit: int = 32) -> list[str]:
        if not isinstance(limit, int) or isinstance(limit, bool) or not 1 <= limit <= 32:
            raise ValueError("locator limit must be between 1 and 32")
        blocks = self.chain.blocks
        indexes = []
        index = len(blocks) - 1
        step = 1
        while index > 0 and len(indexes) < limit - 1:
            indexes.append(index)
            index -= step
            if len(indexes) >= 10:
                step *= 2
        indexes.append(0)
        return [blocks[i].block_hash for i in indexes]

    def blocks_after(self, locator: list[str], limit: int = 200) -> list[Block]:
        with self._lock:
            return self._blocks_after_unlocked(locator, limit)

    def _blocks_after_unlocked(self, locator: list[str], limit: int = 200) -> list[Block]:
        if not isinstance(locator, list) or not 1 <= len(locator) <= 32:
            raise ValueError("locator must contain 1-32 hashes")
        if not isinstance(limit, int) or isinstance(limit, bool) or not 1 <= limit <= 200:
            raise ValueError("limit must be between 1 and 200")
        active_indexes = {
            block.block_hash: index for index, block in enumerate(self.chain.blocks)
        }
        common = next((active_indexes[h] for h in locator if h in active_indexes), None)
        if common is None:
            return []
        return self.chain.blocks[common + 1:common + 1 + limit]
