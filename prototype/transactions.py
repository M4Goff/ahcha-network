"""Experimental AHCHA transaction model and in-memory UTXO ledger.

This is a research prototype, NOT a finalized ALAP protocol. It uses a
UTXO-style model to explore deterministic transaction structure and
accounting. It deliberately does not authenticate ownership: signatures,
addresses, coinbase issuance, fees policy, and decimal denomination remain
unimplemented and must be specified before this can secure value.
"""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
from typing import Iterable

from ahcha_node import canonical_json


@dataclass(frozen=True, order=True)
class OutPoint:
    txid: str
    output_index: int

    def __post_init__(self) -> None:
        if len(self.txid) != 64 or any(c not in "0123456789abcdef" for c in self.txid):
            raise ValueError("txid must be a 64-character lowercase hex hash")
        if self.output_index < 0:
            raise ValueError("output_index cannot be negative")


@dataclass(frozen=True)
class TxInput:
    previous_output: OutPoint


@dataclass(frozen=True)
class TxOutput:
    recipient: str
    amount: int

    def __post_init__(self) -> None:
        if not self.recipient or len(self.recipient) > 128:
            raise ValueError("recipient must contain 1..128 characters")
        if not isinstance(self.amount, int) or isinstance(self.amount, bool) or self.amount <= 0:
            raise ValueError("amount must be a positive integer number of atomic units")


@dataclass(frozen=True)
class Transaction:
    inputs: tuple[TxInput, ...]
    outputs: tuple[TxOutput, ...]

    def __post_init__(self) -> None:
        if not self.inputs:
            raise ValueError("transaction must have at least one input")
        if not self.outputs:
            raise ValueError("transaction must have at least one output")
        points = [item.previous_output for item in self.inputs]
        if len(points) != len(set(points)):
            raise ValueError("transaction contains a duplicate input")

    def payload(self) -> dict:
        return {
            "inputs": [
                {"txid": item.previous_output.txid,
                 "output_index": item.previous_output.output_index}
                for item in self.inputs
            ],
            "outputs": [
                {"recipient": item.recipient, "amount": item.amount}
                for item in self.outputs
            ],
        }

    @property
    def txid(self) -> str:
        return hashlib.sha256(canonical_json(self.payload())).hexdigest()


class UTXOLedger:
    """In-memory accounting model; it does not verify digital signatures."""

    def __init__(self, initial_outputs: dict[OutPoint, TxOutput] | None = None) -> None:
        self.utxos = dict(initial_outputs or {})

    def apply(self, transaction: Transaction) -> int:
        """Apply a transaction atomically and return its fee in atomic units."""
        resolved: list[TxOutput] = []
        for tx_input in transaction.inputs:
            output = self.utxos.get(tx_input.previous_output)
            if output is None:
                raise ValueError("transaction references a missing or spent output")
            resolved.append(output)

        input_total = sum(output.amount for output in resolved)
        output_total = sum(output.amount for output in transaction.outputs)
        if output_total > input_total:
            raise ValueError("transaction outputs exceed its inputs")
        fee = input_total - output_total

        # Mutate only after every validation above has succeeded.
        for tx_input in transaction.inputs:
            del self.utxos[tx_input.previous_output]
        for index, output in enumerate(transaction.outputs):
            self.utxos[OutPoint(transaction.txid, index)] = output
        return fee

    def balance(self, recipient: str) -> int:
        return sum(output.amount for output in self.utxos.values()
                   if output.recipient == recipient)
