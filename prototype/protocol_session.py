"""Application protocol over authenticated encrypted AHCHA peer sessions.

This layer carries bounded JSON messages over authenticated encrypted records.
Fork choice is provided by ChainManager; transaction relay uses a separately
configured bounded TransactionPool. Network-wide discovery and orchestration
remain separate prototype components.
"""
from __future__ import annotations

import secrets
import struct
from typing import Any

from network import (
    MAX_MESSAGE_BYTES,
    decode_body,
    encode_message,
    make_message,
)

_LENGTH = struct.Struct("!I")


def _decode_wire_frame(frame: bytes) -> dict[str, Any]:
    if not isinstance(frame, bytes) or len(frame) < _LENGTH.size:
        raise ValueError("encrypted application frame is truncated")
    (size,) = _LENGTH.unpack(frame[:_LENGTH.size])
    if size == 0 or size > MAX_MESSAGE_BYTES or len(frame) != _LENGTH.size + size:
        raise ValueError("encrypted application frame length is invalid")
    return decode_body(frame[_LENGTH.size:])


def block_to_record(block: Any) -> dict[str, Any]:
    """Serialize a prototype Block using the strict peer-protocol record shape."""
    return {
        "height": block.height,
        "timestamp": block.timestamp,
        "previous_hash": block.previous_hash,
        "data": list(block.data),
        "nonce": block.nonce,
        "difficulty": block.difficulty,
        "block_hash": block.block_hash,
    }


def block_from_record(record: dict[str, Any]) -> Any:
    """Parse a structurally valid block record into the prototype Block type."""
    from ahcha_node import Block
    required = {
        "height", "timestamp", "previous_hash", "data",
        "nonce", "difficulty", "block_hash",
    }
    if not isinstance(record, dict) or set(record) != required:
        raise ValueError("block record has unexpected or missing fields")
    return Block(
        height=record["height"],
        timestamp=record["timestamp"],
        previous_hash=record["previous_hash"],
        data=tuple(record["data"]),
        nonce=record["nonce"],
        difficulty=record["difficulty"],
        block_hash=record["block_hash"],
    )


def append_validated_block(chain: Any, record: dict[str, Any]) -> Any:
    """Append only a direct extension that passes the full current chain validator."""
    block = block_from_record(record)
    if block.block_hash in {item.block_hash for item in chain.blocks}:
        return False
    if block.height != len(chain.blocks) or block.previous_hash != chain.tip.block_hash:
        raise ValueError("received block does not directly extend the local chain")
    candidate = type(chain)(
        difficulty=chain.difficulty,
        max_supply_units=chain.max_supply_units,
        reward_schedule=chain.reward_schedule,
    )
    candidate.blocks = list(chain.blocks) + [block]
    if not candidate.is_valid():
        raise ValueError("received block fails full local consensus validation")
    chain.blocks.append(block)
    return True



def synchronize_from_peer(
    session: "SecureProtocolSession",
    manager: Any,
    *,
    batch_size: int = 200,
    max_batches: int = 100,
    transaction_pool: Any = None,
) -> int:
    """Download and fully validate the peer's active branch using block locators.

    The peer response currently carries full block records in the headers field.
    Every received block is independently checked by ChainManager before storage.
    """
    from chain_manager import ChainManager
    if not isinstance(manager, ChainManager):
        raise ValueError("synchronization requires a ChainManager")
    if not isinstance(batch_size, int) or isinstance(batch_size, bool) or not 1 <= batch_size <= 200:
        raise ValueError("batch_size must be between 1 and 200")
    if not isinstance(max_batches, int) or isinstance(max_batches, bool) or not 1 <= max_batches <= 100:
        raise ValueError("max_batches must be between 1 and 100")

    old_tip = manager.active_chain.tip.block_hash
    reintroduced_transactions = []
    accepted = 0
    for _ in range(max_batches):
        request_id = session.request_id()
        session.send(
            "get_headers", request_id,
            {"locator": manager.locator(), "limit": batch_size},
        )
        response = session.receive()
        if response["request_id"] != request_id or response["message_type"] != "headers":
            raise ValueError("peer returned an unexpected synchronization response")
        records = response["payload"]["headers"]
        if not records:
            if transaction_pool is not None and manager.active_chain.tip.block_hash != old_tip:
                transaction_pool.reconcile(
                    manager.active_chain,
                    reintroduced_records=reintroduced_transactions,
                )
            return accepted
        for record in records:
            update = manager.add_block(block_from_record(record))
            if update.accepted:
                accepted += 1
            for detached in update.disconnected_blocks:
                reintroduced_transactions.extend(
                    item for item in detached.data
                    if item.get("type") == "transaction"
                )
        if len(records) < batch_size:
            if transaction_pool is not None and manager.active_chain.tip.block_hash != old_tip:
                transaction_pool.reconcile(
                    manager.active_chain,
                    reintroduced_records=reintroduced_transactions,
                )
            return accepted
    raise ValueError("synchronization exceeded the configured batch limit")


class SecureProtocolSession:
    """Message protocol adapter over SecurePeerConnection."""

    def __init__(self, secure_connection: Any) -> None:
        self.connection = secure_connection

    def send(self, message_type: str, request_id: str, payload: dict[str, Any]) -> None:
        message = make_message(message_type, request_id, payload)
        self.connection.send(encode_message(message))

    def receive(self) -> dict[str, Any]:
        return _decode_wire_frame(self.connection.receive())

    def request_id(self) -> str:
        return secrets.token_hex(16)

    def handle_once(
        self,
        chain: Any,
        transaction_pool: Any = None,
        *,
        on_block: Any = None,
        on_transaction: Any = None,
    ) -> dict[str, Any]:
        """Handle one supported request and return the response envelope."""
        request = self.receive()
        kind = request["message_type"]
        from chain_manager import ChainManager
        manager = chain if isinstance(chain, ChainManager) else None
        active_chain = manager.active_chain if manager is not None else chain
        request_id = request["request_id"]
        payload = request["payload"]

        if kind == "ping":
            response = make_message("pong", request_id, {"nonce": payload["nonce"]})
        elif kind == "get_headers":
            locator = payload["locator"]
            indexes = {block.block_hash: index for index, block in enumerate(active_chain.blocks)}
            common_index = next(
                (indexes[item] for item in locator if item in indexes),
                None,
            )
            if common_index is None:
                headers = []
            else:
                headers = [
                    block_to_record(block)
                    for block in active_chain.blocks[common_index + 1:
                                              common_index + 1 + payload["limit"]]
                ]
            response = make_message("headers", request_id, {"headers": headers})
        elif kind == "get_blocks":
            requested = set(payload["block_hashes"])
            blocks = [
                block_to_record(block) for block in active_chain.blocks
                if block.block_hash in requested
            ]
            response = make_message("blocks", request_id, {"blocks": blocks})
        elif kind == "new_block":
            if manager is not None:
                update = manager.add_block(block_from_record(payload["block"]))
                status = "accepted" if update.accepted else "duplicate"
                if update.active_chain_changed and transaction_pool is not None:
                    detached_transactions = [
                        item for block in update.disconnected_blocks
                        for item in block.data if item.get("type") == "transaction"
                    ]
                    transaction_pool.reconcile(
                        manager.active_chain,
                        reintroduced_records=detached_transactions,
                    )
                if update.accepted and on_block is not None:
                    on_block(payload["block"])
            else:
                appended = append_validated_block(chain, payload["block"])
                status = "accepted" if appended else "duplicate"
                if appended and on_block is not None:
                    on_block(payload["block"])
            response = make_message(
                "block_ack", request_id,
                {"block_hash": payload["block"]["block_hash"], "status": status},
            )
        elif kind == "tx_relay":
            if transaction_pool is None:
                raise ValueError("transaction relay requires a configured transaction pool")
            status = transaction_pool.add_record(active_chain, payload["transaction"])
            if status == "accepted" and on_transaction is not None:
                on_transaction(payload["transaction"])
            response = make_message(
                "tx_ack", request_id,
                {"txid": payload["transaction"]["txid"], "status": status},
            )
        elif kind == "get_transactions":
            if transaction_pool is None:
                raise ValueError("transaction retrieval requires a configured transaction pool")
            records = transaction_pool.get_records(payload["txids"])
            response = make_message(
                "transactions", request_id, {"transactions": records}
            )
        elif kind in {
            "pong", "headers", "blocks", "peers", "block_ack",
            "transactions", "tx_ack",
        }:
            # Responses are consumed by the connection owner; they do not receive replies.
            return request
        else:
            raise ValueError(f"message type is not a supported request: {kind}")

        self.connection.send(encode_message(response))
        return response

    def close(self) -> None:
        self.connection.close()
