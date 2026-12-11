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


def median_time_past(previous_blocks: list[Block] | tuple[Block, ...]) -> int:
    """Median timestamp of up to the 11 immediately preceding blocks."""
    if not previous_blocks:
        raise ValueError("median time past requires at least one previous block")
    timestamps = sorted(block.timestamp for block in previous_blocks[-11:])
    return timestamps[len(timestamps) // 2]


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


def coinbase_amount(data: tuple[dict[str, Any], ...], height: int) -> int:
    """Validate a serialized coinbase output set and return its total amount."""
    records = [item for item in data if item.get("type") == "coinbase"]
    if len(records) > 1:
        raise ValueError("A block may contain at most one coinbase record")
    if not records:
        return 0
    record = records[0]
    if set(record) != {"type", "height", "outputs", "txid"}:
        raise ValueError("coinbase record contains unexpected or missing fields")
    if record.get("height") != height:
        raise ValueError("coinbase height must match its containing block")
    outputs = record.get("outputs")
    if not isinstance(outputs, list) or not outputs:
        raise ValueError("coinbase must contain one or more outputs")
    total = 0
    normalized_outputs = []
    for output in outputs:
        if not isinstance(output, dict) or set(output) != {"owner_public_key", "amount"}:
            raise ValueError("coinbase output must contain exactly owner_public_key and amount")
        public_key = output.get("owner_public_key")
        amount = output.get("amount")
        if (not isinstance(public_key, str) or len(public_key) != 64
                or any(char not in "0123456789abcdef" for char in public_key)):
            raise ValueError("coinbase output owner must be a 32-byte lowercase Ed25519 public key")
        if not isinstance(amount, int) or isinstance(amount, bool) or amount <= 0:
            raise ValueError("coinbase output amount must be a positive integer")
        total += amount
        normalized_outputs.append({"owner_public_key": public_key, "amount": amount})
    payload = {"type": "coinbase", "height": height, "outputs": normalized_outputs}
    expected_txid = hashlib.sha256(canonical_json(payload)).hexdigest()
    if record.get("txid") != expected_txid:
        raise ValueError("coinbase transaction ID does not match its contents")
    return total


def transaction_from_record(record: dict[str, Any]) -> Transaction:
    """Parse and strictly validate a serialized signed transaction record."""
    from transactions import OutPoint, Transaction, TxInput, TxOutput
    if not isinstance(record, dict) or set(record) != {
        "type", "inputs", "outputs", "txid"
    }:
        raise ValueError("transaction record contains unexpected or missing fields")
    if record.get("type") != "transaction":
        raise ValueError("record is not an ordinary transaction")
    raw_inputs = record.get("inputs")
    raw_outputs = record.get("outputs")
    if not isinstance(raw_inputs, list) or not isinstance(raw_outputs, list):
        raise ValueError("transaction inputs and outputs must be lists")
    inputs = []
    for item in raw_inputs:
        if not isinstance(item, dict) or set(item) != {
            "txid", "output_index", "public_key", "signature"
        }:
            raise ValueError("transaction input has unexpected or missing fields")
        output_index = item["output_index"]
        if (not isinstance(output_index, int) or isinstance(output_index, bool)
                or output_index < 0):
            raise ValueError("transaction output_index must be a non-negative integer")
        if not isinstance(item["public_key"], str) or not isinstance(item["signature"], str):
            raise ValueError("transaction input key and signature must be strings")
        inputs.append(TxInput(
            OutPoint(item["txid"], output_index),
            item["public_key"],
            item["signature"],
        ))
    outputs = []
    for item in raw_outputs:
        if not isinstance(item, dict) or set(item) != {"owner_public_key", "amount"}:
            raise ValueError("transaction output has unexpected or missing fields")
        outputs.append(TxOutput(item["owner_public_key"], item["amount"]))
    transaction = Transaction(tuple(inputs), tuple(outputs))
    if record.get("txid") != transaction.txid:
        raise ValueError("transaction ID does not match its contents")
    return transaction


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
    if not isinstance(difficulty, int) or isinstance(difficulty, bool) or not 0 <= difficulty <= 6:
        raise ValueError("Prototype difficulty must be an integer between 0 and 6")
    if not isinstance(height, int) or isinstance(height, bool) or height < 0:
        raise ValueError("Block height must be a non-negative integer")
    if (not isinstance(previous_hash, str) or len(previous_hash) != 64
            or any(char not in "0123456789abcdef" for char in previous_hash)):
        raise ValueError("Previous hash must be a lowercase 32-byte hash")
    stamp = int(time.time()) if timestamp is None else timestamp
    if not isinstance(stamp, int) or isinstance(stamp, bool) or stamp < 0:
        raise ValueError("timestamp must be a non-negative integer")
    if not isinstance(start_nonce, int) or isinstance(start_nonce, bool) or start_nonce < 0:
        raise ValueError("start_nonce must be a non-negative integer")
    if not isinstance(data, list) or any(not isinstance(item, dict) for item in data):
        raise ValueError("block data must be a list of objects")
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
        if not isinstance(difficulty, int) or isinstance(difficulty, bool) or not 0 <= difficulty <= 6:
            raise ValueError("Prototype difficulty must be an integer between 0 and 6")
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

    def add_demo_block(
        self,
        data: list[dict[str, Any]],
        timestamp: int,
        store: "SQLiteBlockStore | None" = None,
    ) -> Block:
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
        if store is not None:
            try:
                store.append_block(block)
            except Exception:
                self.blocks.pop()
                raise
        return block

    def save_to_store(self, store: "SQLiteBlockStore") -> None:
        """Persist this complete chain into an empty SQLite block store."""
        store.initialize(self)

    @classmethod
    def from_store(
        cls,
        store: "SQLiteBlockStore",
        *,
        difficulty: int,
        max_supply_units: int | None = None,
        reward_schedule: MiningRewardSchedule | None = None,
    ) -> "Chain":
        """Reopen a stored chain and fully revalidate it using supplied parameters."""
        chain = cls(
            difficulty=difficulty,
            max_supply_units=max_supply_units,
            reward_schedule=reward_schedule,
        )
        chain.blocks = list(store.load_blocks())
        if not chain.is_valid():
            raise ValueError("stored chain fails full consensus and ledger replay")
        return chain

    def replay_state(self) -> UTXOLedger:
        """Replay all reward-schedule blocks into a fresh UTXO ledger.

        The chain is validated first; state is then rebuilt from genesis.
        This remains an in-memory research prototype, not persistent storage.
        """
        from transactions import CoinbaseTransaction, TxOutput, UTXOLedger

        if self.reward_schedule is None:
            raise ValueError("UTXO replay requires an explicit mining reward schedule")
        if not self.is_valid():
            raise ValueError("Cannot replay an invalid chain")
        ledger = UTXOLedger()
        total_mined = 0
        for block in self.blocks[1:]:
            fees = 0
            coinbase = None
            for item in block.data:
                if item.get("type") == "transaction":
                    if coinbase is not None:
                        raise ValueError("ordinary transactions must precede coinbase")
                    fees += ledger.apply(transaction_from_record(item))
                elif item.get("type") == "coinbase":
                    if coinbase is not None:
                        raise ValueError("block contains multiple coinbase records")
                    coinbase = CoinbaseTransaction(
                        item["height"],
                        tuple(
                            TxOutput(output["owner_public_key"], output["amount"])
                            for output in item["outputs"]
                        ),
                    )
            if coinbase is not None:
                subsidy_limit = self.reward_schedule.claimable_units(
                    block.height, total_mined
                )
                subsidy_created, _fees_claimed = ledger.apply_coinbase(
                    coinbase, subsidy_limit, fees
                )
                total_mined += subsidy_created
        return ledger

    def is_valid(self) -> bool:
        from transactions import CoinbaseTransaction, TxOutput, UTXOLedger

        if not self.blocks:
            return False
        total_issued = 0
        total_mined = 0
        ledger = UTXOLedger()
        seen_txids: set[str] = set()
        for index, block in enumerate(self.blocks):
            for field in ("height", "timestamp", "nonce", "difficulty"):
                value = getattr(block, field)
                if not isinstance(value, int) or isinstance(value, bool) or value < 0:
                    return False
            if block.height != index or block.difficulty != self.difficulty:
                return False
            if calculate_hash(block.hash_payload()) != block.block_hash:
                return False
            if not meets_difficulty(block.block_hash, block.difficulty):
                return False
            if index == 0:
                if block.previous_hash != "0" * 64:
                    return False
                if any(item.get("type") in ("issuance", "coinbase", "transaction")
                       for item in block.data):
                    return False
                continue
            previous = self.blocks[index - 1]
            if block.previous_hash != previous.block_hash:
                return False
            if block.timestamp <= median_time_past(self.blocks[:index]):
                return False
            try:
                if self.reward_schedule is None:
                    if any(item.get("type") in ("coinbase", "transaction") for item in block.data):
                        return False
                    amount = issuance_amount(block.data)
                else:
                    if any(item.get("type") == "issuance" for item in block.data):
                        return False
                    fees = 0
                    coinbase_seen = False
                    coinbase_record = None
                    block_txids = set()
                    for item in block.data:
                        if item.get("type") == "transaction":
                            if coinbase_seen:
                                return False
                            transaction = transaction_from_record(item)
                            if transaction.txid in seen_txids or transaction.txid in block_txids:
                                return False
                            block_txids.add(transaction.txid)
                            fees += ledger.apply(transaction)
                        elif item.get("type") == "coinbase":
                            if coinbase_seen:
                                return False
                            coinbase_seen = True
                            coinbase_record = item
                    amount = coinbase_amount(block.data, block.height)
                    if amount:
                        allowed = self.reward_schedule.claimable_units(
                            block.height, total_mined
                        )
                        if amount > allowed + fees:
                            return False
                        outputs = tuple(
                            TxOutput(output["owner_public_key"], output["amount"])
                            for output in coinbase_record["outputs"]
                        )
                        coinbase = CoinbaseTransaction(block.height, outputs)
                        subsidy_created, _fees_claimed = ledger.apply_coinbase(
                            coinbase, allowed, fees
                        )
                        total_mined += subsidy_created
                        if total_mined > self.reward_schedule.mining_allocation_units:
                            return False
                    seen_txids.update(block_txids)
                if amount:
                    if self.max_supply_units is None:
                        return False
                    total_issued += amount if self.reward_schedule is None else subsidy_created
                    if total_issued > self.max_supply_units:
                        return False
            except (AttributeError, KeyError, TypeError, ValueError):
                return False
        return True
