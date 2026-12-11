"""Experimental AHCHA transaction model and in-memory UTXO ledger.

This research prototype uses Ed25519 signatures and a UTXO-style accounting
model. It is NOT a finalized ALAP protocol and must not secure real value.
Addresses, fees policy, issuance, persistent storage, and network consensus
remain unspecified.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
import hashlib

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

from ahcha_node import canonical_json


def public_key_hex(private_key: Ed25519PrivateKey) -> str:
    return private_key.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw).hex()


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
    public_key: str = ""
    signature: str = ""


@dataclass(frozen=True)
class TxOutput:
    owner_public_key: str
    amount: int

    def __post_init__(self) -> None:
        if len(self.owner_public_key) != 64 or any(c not in "0123456789abcdef" for c in self.owner_public_key):
            raise ValueError("owner_public_key must be a 32-byte Ed25519 public key in lowercase hex")
        if not isinstance(self.amount, int) or isinstance(self.amount, bool) or self.amount <= 0:
            raise ValueError("amount must be a positive integer number of atomic units")



@dataclass(frozen=True)
class CoinbaseTransaction:
    """Unsigned block-subsidy transaction paying one or more public keys."""
    height: int
    outputs: tuple[TxOutput, ...]

    def __post_init__(self) -> None:
        if not isinstance(self.height, int) or isinstance(self.height, bool) or self.height < 1:
            raise ValueError("coinbase height must be a positive integer")
        if not self.outputs or not all(isinstance(o, TxOutput) for o in self.outputs):
            raise ValueError("coinbase requires one or more TxOutput values")

    def payload(self) -> dict:
        return {
            "type": "coinbase",
            "height": self.height,
            "outputs": [
                {"owner_public_key": o.owner_public_key, "amount": o.amount}
                for o in self.outputs
            ],
        }

    @property
    def txid(self) -> str:
        return hashlib.sha256(canonical_json(self.payload())).hexdigest()

    def to_record(self) -> dict:
        return {**self.payload(), "txid": self.txid}


def _non_negative_integer(value: int, name: str) -> None:
    if not isinstance(value, int) or isinstance(value, bool) or value < 0:
        raise ValueError(f"{name} must be a non-negative integer")


@dataclass(frozen=True)
class Transaction:
    inputs: tuple[TxInput, ...]
    outputs: tuple[TxOutput, ...]

    def __post_init__(self) -> None:
        if not self.inputs or not self.outputs:
            raise ValueError("transaction must have at least one input and one output")
        points = [item.previous_output for item in self.inputs]
        if len(points) != len(set(points)):
            raise ValueError("transaction contains a duplicate input")

    def payload(self) -> dict:
        return {
            "inputs": [{"txid": i.previous_output.txid, "output_index": i.previous_output.output_index}
                       for i in self.inputs],
            "outputs": [{"owner_public_key": o.owner_public_key, "amount": o.amount}
                        for o in self.outputs],
        }

    @property
    def txid(self) -> str:
        return hashlib.sha256(canonical_json(self.payload())).hexdigest()

    def to_record(self) -> dict:
        """Serialize a signed ordinary transaction for inclusion in a block."""
        return {
            "type": "transaction",
            "inputs": [
                {
                    "txid": item.previous_output.txid,
                    "output_index": item.previous_output.output_index,
                    "public_key": item.public_key,
                    "signature": item.signature,
                }
                for item in self.inputs
            ],
            "outputs": [
                {"owner_public_key": item.owner_public_key, "amount": item.amount}
                for item in self.outputs
            ],
            "txid": self.txid,
        }

    def signing_message(self, input_index: int) -> bytes:
        if not 0 <= input_index < len(self.inputs):
            raise IndexError("input index out of range")
        return canonical_json({"transaction": self.payload(), "input_index": input_index})

    def sign_input(self, input_index: int, private_key: Ed25519PrivateKey) -> "Transaction":
        signature = private_key.sign(self.signing_message(input_index)).hex()
        signed_input = replace(self.inputs[input_index],
                               public_key=public_key_hex(private_key), signature=signature)
        updated = list(self.inputs)
        updated[input_index] = signed_input
        return replace(self, inputs=tuple(updated))


class UTXOLedger:
    """In-memory UTXO model with Ed25519 ownership checks; not production-ready."""

    def __init__(self, initial_outputs: dict[OutPoint, TxOutput] | None = None) -> None:
        self.utxos = dict(initial_outputs or {})

    def apply(self, transaction: Transaction) -> int:
        """Verify all input signatures and amounts, then atomically apply."""
        resolved: list[TxOutput] = []
        for index, tx_input in enumerate(transaction.inputs):
            output = self.utxos.get(tx_input.previous_output)
            if output is None:
                raise ValueError("transaction references a missing or spent output")
            if tx_input.public_key != output.owner_public_key:
                raise ValueError("input public key does not own the referenced output")
            try:
                signature = bytes.fromhex(tx_input.signature)
                public_key = Ed25519PublicKey.from_public_bytes(bytes.fromhex(tx_input.public_key))
                public_key.verify(signature, transaction.signing_message(index))
            except (ValueError, InvalidSignature) as exc:
                raise ValueError("invalid transaction signature") from exc
            resolved.append(output)

        input_total = sum(output.amount for output in resolved)
        output_total = sum(output.amount for output in transaction.outputs)
        if output_total > input_total:
            raise ValueError("transaction outputs exceed its inputs")
        fee = input_total - output_total

        for tx_input in transaction.inputs:
            del self.utxos[tx_input.previous_output]
        for index, output in enumerate(transaction.outputs):
            self.utxos[OutPoint(transaction.txid, index)] = output
        return fee

    def apply_coinbase(
        self,
        transaction: CoinbaseTransaction,
        subsidy_limit: int,
        available_fees: int = 0,
    ) -> tuple[int, int]:
        """Add outputs atomically; return (new subsidy, existing fees claimed).

        Ordinary transactions must be applied first. The caller supplies their
        independently validated fee total; fees are transfers of existing value.
        """
        if not isinstance(transaction, CoinbaseTransaction):
            raise ValueError("transaction must be a CoinbaseTransaction")
        _non_negative_integer(subsidy_limit, "subsidy_limit")
        _non_negative_integer(available_fees, "available_fees")
        output_total = sum(output.amount for output in transaction.outputs)
        if output_total > subsidy_limit + available_fees:
            raise ValueError("coinbase outputs exceed subsidy plus validated fees")
        points = [OutPoint(transaction.txid, i) for i in range(len(transaction.outputs))]
        if any(point in self.utxos for point in points):
            raise ValueError("coinbase transaction output already exists")
        fees_claimed = min(output_total, available_fees)
        subsidy_created = output_total - fees_claimed
        for point, output in zip(points, transaction.outputs):
            self.utxos[point] = output
        return subsidy_created, fees_claimed

    def balance(self, owner_public_key: str) -> int:
        return sum(output.amount for output in self.utxos.values()
                   if output.owner_public_key == owner_public_key)
