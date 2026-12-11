"""Bounded in-memory transaction pool for the experimental UTXO model.

Transactions are always revalidated against the active chain's replayed UTXO
state. This pool is volatile and is not a durable transaction database.
"""
from __future__ import annotations

from typing import Any
import threading

from ahcha_node import Chain, transaction_from_record


class TransactionPool:
    def __init__(self, chain: Chain, *, max_transactions: int = 5_000) -> None:
        if not isinstance(chain, Chain) or not chain.is_valid():
            raise ValueError("transaction pool requires a valid active chain")
        if chain.reward_schedule is None:
            raise ValueError("transaction relay requires the experimental UTXO reward schedule")
        if not isinstance(max_transactions, int) or isinstance(max_transactions, bool) or max_transactions < 1:
            raise ValueError("max_transactions must be a positive integer")
        self._lock = threading.RLock()
        self.max_transactions = max_transactions
        self._records: dict[str, dict[str, Any]] = {}
        self.reconcile(chain)

    def __len__(self) -> int:
        with self._lock:
            return len(self._records)

    @property
    def txids(self) -> tuple[str, ...]:
        with self._lock:
            return tuple(self._records)

    def _validated_overlay(self, chain: Chain, extra: dict[str, Any] | None = None) -> None:
        if not chain.is_valid():
            raise ValueError("cannot validate transactions against an invalid chain")
        ledger = chain.replay_state()
        records = list(self._records.values())
        if extra is not None:
            records.append(extra)
        for record in records:
            ledger.apply(transaction_from_record(record))

    def add_record(self, chain: Chain, record: dict[str, Any]) -> str:
        with self._lock:
            return self._add_record_unlocked(chain, record)

    def _add_record_unlocked(self, chain: Chain, record: dict[str, Any]) -> str:
        transaction = transaction_from_record(record)
        txid = transaction.txid
        if txid in self._records:
            return "duplicate"
        if len(self._records) >= self.max_transactions:
            raise ValueError("transaction pool is full")
        self._validated_overlay(chain, record)
        self._records[txid] = record
        return "accepted"

    def get_records(self, txids: list[str]) -> list[dict[str, Any]]:
        with self._lock:
            return [self._records[txid] for txid in txids if txid in self._records]

    def select_for_block(self, chain: Chain, limit: int = 1_000) -> list[dict[str, Any]]:
        with self._lock:
            return self._select_for_block_unlocked(chain, limit)

    def _select_for_block_unlocked(self, chain: Chain, limit: int = 1_000) -> list[dict[str, Any]]:
        if not isinstance(limit, int) or isinstance(limit, bool) or not 1 <= limit <= 1_000:
            raise ValueError("block transaction limit must be between 1 and 1000")
        selected = []
        ledger = chain.replay_state()
        for record in self._records.values():
            if len(selected) >= limit:
                break
            try:
                ledger.apply(transaction_from_record(record))
            except ValueError:
                continue
            selected.append(record)
        return selected

    def reconcile(
        self,
        chain: Chain,
        *,
        reintroduced_records: list[dict[str, Any]] | None = None,
    ) -> list[str]:
        with self._lock:
            return self._reconcile_unlocked(chain, reintroduced_records)

    def _reconcile_unlocked(
        self,
        chain: Chain,
        reintroduced_records: list[dict[str, Any]] | None = None,
    ) -> list[str]:
        """Drop confirmed, conflicting, or otherwise invalid pending transactions."""
        if not chain.is_valid():
            raise ValueError("cannot reconcile against an invalid chain")
        confirmed = {
            item["txid"]
            for block in chain.blocks
            for item in block.data
            if item.get("type") == "transaction" and isinstance(item.get("txid"), str)
        }
        ledger = chain.replay_state() if chain.reward_schedule is not None else None
        retained: dict[str, dict[str, Any]] = {}
        removed = []
        candidates = dict(self._records)
        for record in reintroduced_records or []:
            transaction = transaction_from_record(record)
            candidates.setdefault(transaction.txid, record)
        for txid, record in candidates.items():
            if txid in confirmed or ledger is None:
                removed.append(txid)
                continue
            try:
                ledger.apply(transaction_from_record(record))
            except ValueError:
                removed.append(txid)
                continue
            retained[txid] = record
        self._records = retained
        return removed
