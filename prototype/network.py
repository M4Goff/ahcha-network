"""Bounded, versioned message framing for the AHCHA peer-network prototype.

This module defines a transport-neutral wire envelope. It does not open sockets,
authenticate peers, or establish consensus rules.
"""
from __future__ import annotations

import ipaddress
import json
import re
import struct
from typing import Any

PROTOCOL_VERSION = 1
MAX_MESSAGE_BYTES = 1_048_576
_HEADER = struct.Struct("!I")
_CAPABILITIES = frozenset({"headers", "blocks", "block_relay"})
_MESSAGE_TYPES = frozenset({
    "hello", "get_peers", "peers", "ping", "pong",
    "get_headers", "headers", "get_blocks", "blocks", "new_block", "block_ack",
    "tx_relay", "get_transactions", "transactions", "tx_ack",
})


def _reject_constant(value: str) -> None:
    raise ValueError(f"non-finite JSON number is not allowed: {value}")


def _unique_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate JSON key: {key}")
        result[key] = value
    return result


def _validate_message(message: Any) -> dict[str, Any]:
    if not isinstance(message, dict):
        raise ValueError("peer message must be a JSON object")
    expected = {"protocol_version", "message_type", "request_id", "payload"}
    if set(message) != expected:
        raise ValueError("peer message has unexpected or missing fields")
    version = message["protocol_version"]
    if not isinstance(version, int) or isinstance(version, bool):
        raise ValueError("protocol_version must be an integer")
    if version != PROTOCOL_VERSION:
        raise ValueError("unsupported peer protocol version")
    message_type = message["message_type"]
    if not isinstance(message_type, str) or message_type not in _MESSAGE_TYPES:
        raise ValueError("unsupported peer message type")
    request_id = message["request_id"]
    if (not isinstance(request_id, str) or not request_id
            or len(request_id) > 64 or not request_id.isascii()):
        raise ValueError("request_id must be 1-64 ASCII characters")
    if not all(char.isalnum() or char in "-_" for char in request_id):
        raise ValueError("request_id contains invalid characters")
    if not isinstance(message["payload"], dict):
        raise ValueError("peer message payload must be an object")
    _validate_payload(message_type, message["payload"])
    return message


def make_message(message_type: str, request_id: str, payload: dict[str, Any]) -> dict[str, Any]:
    """Build and validate a protocol envelope."""
    return _validate_message({
        "protocol_version": PROTOCOL_VERSION,
        "message_type": message_type,
        "request_id": request_id,
        "payload": payload,
    })


def encode_message(message: dict[str, Any]) -> bytes:
    """Encode one message as a 4-byte big-endian length plus canonical JSON."""
    from ahcha_node import canonical_json

    validated = _validate_message(message)
    body = canonical_json(validated)
    if not body or len(body) > MAX_MESSAGE_BYTES:
        raise ValueError("peer message exceeds the maximum frame size")
    return _HEADER.pack(len(body)) + body


def decode_body(body: bytes) -> dict[str, Any]:
    """Decode and validate a JSON body without its length prefix."""
    if not isinstance(body, bytes) or not body or len(body) > MAX_MESSAGE_BYTES:
        raise ValueError("invalid peer message body size")
    try:
        decoded = json.loads(
            body.decode("utf-8"),
            object_pairs_hook=_unique_object,
            parse_constant=_reject_constant,
        )
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError("peer message is not valid UTF-8 JSON") from exc
    return _validate_message(decoded)


def _read_exact(stream: Any, size: int) -> bytes:
    chunks = bytearray()
    while len(chunks) < size:
        chunk = stream.recv(size - len(chunks))
        if not chunk:
            raise ConnectionError("peer closed connection during a frame")
        chunks.extend(chunk)
    return bytes(chunks)


def receive_message(stream: Any) -> dict[str, Any]:
    """Read one bounded frame from a socket-like object."""
    header = _read_exact(stream, _HEADER.size)
    (size,) = _HEADER.unpack(header)
    if size == 0 or size > MAX_MESSAGE_BYTES:
        raise ValueError("peer frame length is invalid or exceeds the limit")
    return decode_body(_read_exact(stream, size))


def send_message(stream: Any, message: dict[str, Any]) -> None:
    """Send one complete frame using sendall to avoid partial-write bugs."""
    stream.sendall(encode_message(message))



def make_hello_payload(
    network_id: str,
    genesis_hash: str,
    software_version: str,
    capabilities: list[str] | tuple[str, ...] = ("headers", "blocks"),
) -> dict[str, Any]:
    """Build a bounded handshake payload; network identity is caller-selected."""
    payload = {
        "network_id": network_id,
        "genesis_hash": genesis_hash,
        "software_version": software_version,
        "capabilities": list(capabilities),
    }
    validate_hello_payload(payload)
    return payload


def validate_hello_payload(
    payload: Any,
    *,
    expected_network_id: str | None = None,
    expected_genesis_hash: str | None = None,
) -> dict[str, Any]:
    """Validate peer identity metadata and optionally enforce local chain identity."""
    expected_fields = {
        "network_id", "genesis_hash", "software_version", "capabilities"
    }
    if not isinstance(payload, dict) or set(payload) != expected_fields:
        raise ValueError("hello payload has unexpected or missing fields")

    network_id = payload["network_id"]
    if (not isinstance(network_id, str) or not 1 <= len(network_id) <= 64
            or not network_id.isascii()
            or any(not (char.islower() or char.isdigit() or char == "-")
                   for char in network_id)):
        raise ValueError("network_id must be 1-64 lowercase ASCII letters, digits, or hyphens")

    genesis_hash = payload["genesis_hash"]
    if (not isinstance(genesis_hash, str) or len(genesis_hash) != 64
            or any(char not in "0123456789abcdef" for char in genesis_hash)):
        raise ValueError("genesis_hash must be 64 lowercase hexadecimal characters")

    software_version = payload["software_version"]
    if (not isinstance(software_version, str)
            or not 1 <= len(software_version) <= 32
            or not software_version.isascii()
            or any(ord(char) < 33 or ord(char) > 126 for char in software_version)):
        raise ValueError("software_version must be 1-32 printable ASCII characters")

    capabilities = payload["capabilities"]
    if (not isinstance(capabilities, list) or len(capabilities) > len(_CAPABILITIES)
            or any(not isinstance(item, str) for item in capabilities)
            or len(set(capabilities)) != len(capabilities)
            or any(item not in _CAPABILITIES for item in capabilities)):
        raise ValueError("hello capabilities contain unsupported or duplicate values")

    if expected_network_id is not None and network_id != expected_network_id:
        raise ValueError("peer belongs to a different network")
    if expected_genesis_hash is not None and genesis_hash != expected_genesis_hash:
        raise ValueError("peer has a different genesis block")

    return payload



def _is_hash(value: Any) -> bool:
    return (
        isinstance(value, str)
        and len(value) == 64
        and all(char in "0123456789abcdef" for char in value)
    )


def _validate_endpoint(endpoint: Any) -> None:
    if not isinstance(endpoint, dict) or set(endpoint) != {"host", "port"}:
        raise ValueError("peer endpoint must contain exactly host and port")
    host = endpoint["host"]
    port = endpoint["port"]
    if not isinstance(host, str) or not 1 <= len(host) <= 253 or not host.isascii():
        raise ValueError("peer host must be a non-empty ASCII IP address or DNS name")
    try:
        ipaddress.ip_address(host)
    except ValueError:
        labels = host.rstrip(".").split(".")
        if (not labels or any(
            not label or len(label) > 63
            or re.fullmatch(r"[A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?", label) is None
            for label in labels
        )):
            raise ValueError("peer host is not a valid IP address or DNS name")
    if not isinstance(port, int) or isinstance(port, bool) or not 1 <= port <= 65535:
        raise ValueError("peer port must be an integer from 1 to 65535")


def _validate_block_record(record: Any) -> None:
    fields = {
        "height", "timestamp", "previous_hash", "data",
        "nonce", "difficulty", "block_hash",
    }
    if not isinstance(record, dict) or set(record) != fields:
        raise ValueError("block record has unexpected or missing fields")
    for name in ("height", "timestamp", "nonce", "difficulty"):
        value = record[name]
        if not isinstance(value, int) or isinstance(value, bool) or value < 0:
            raise ValueError("block numeric fields must be non-negative integers")
    if record["difficulty"] > 6:
        raise ValueError("block difficulty exceeds the current prototype limit")
    if not _is_hash(record["previous_hash"]) or not _is_hash(record["block_hash"]):
        raise ValueError("block hashes must be 64 lowercase hexadecimal characters")
    if (not isinstance(record["data"], list)
            or any(not isinstance(item, dict) for item in record["data"])):
        raise ValueError("block data must be a list of objects")


def _validate_transaction_record(record: Any) -> None:
    if not isinstance(record, dict) or set(record) != {
        "type", "inputs", "outputs", "txid"
    }:
        raise ValueError("transaction record has unexpected or missing fields")
    if record["type"] != "transaction" or not _is_hash(record["txid"]):
        raise ValueError("transaction record type or txid is invalid")
    if not isinstance(record["inputs"], list) or not 1 <= len(record["inputs"]) <= 128:
        raise ValueError("transaction must contain 1-128 inputs")
    if not isinstance(record["outputs"], list) or not 1 <= len(record["outputs"]) <= 128:
        raise ValueError("transaction must contain 1-128 outputs")
    for item in record["inputs"]:
        if not isinstance(item, dict) or set(item) != {
            "txid", "output_index", "public_key", "signature"
        }:
            raise ValueError("transaction input has unexpected or missing fields")
        if not _is_hash(item["txid"]):
            raise ValueError("transaction input txid is invalid")
        index = item["output_index"]
        if not isinstance(index, int) or isinstance(index, bool) or index < 0:
            raise ValueError("transaction output index is invalid")
        if not isinstance(item["public_key"], str) or len(item["public_key"]) != 64:
            raise ValueError("transaction input public key is invalid")
        if not isinstance(item["signature"], str) or len(item["signature"]) != 128:
            raise ValueError("transaction input signature is invalid")
        for value in (item["public_key"], item["signature"]):
            if any(char not in "0123456789abcdef" for char in value):
                raise ValueError("transaction input key or signature is not lowercase hex")
    for item in record["outputs"]:
        if not isinstance(item, dict) or set(item) != {"owner_public_key", "amount"}:
            raise ValueError("transaction output has unexpected or missing fields")
        if not isinstance(item["owner_public_key"], str) or len(item["owner_public_key"]) != 64:
            raise ValueError("transaction output public key is invalid")
        if any(char not in "0123456789abcdef" for char in item["owner_public_key"]):
            raise ValueError("transaction output public key is not lowercase hex")
        amount = item["amount"]
        if not isinstance(amount, int) or isinstance(amount, bool) or amount <= 0:
            raise ValueError("transaction output amount must be a positive integer")
    try:
        from transactions import transaction_from_record
        transaction_from_record(record)
    except (ImportError, TypeError, ValueError, KeyError) as exc:
        raise ValueError("transaction record fails structural validation") from exc


def _validate_payload(message_type: str, payload: dict[str, Any]) -> None:
    """Apply strict per-message payload schemas before a message is accepted."""
    if message_type == "hello":
        validate_hello_payload(payload)
        return
    if message_type in ("ping", "pong"):
        if set(payload) != {"nonce"}:
            raise ValueError("ping/pong payload must contain exactly nonce")
        nonce = payload["nonce"]
        if (not isinstance(nonce, str) or not 1 <= len(nonce) <= 64
                or not nonce.isascii()
                or any(not (char.isalnum() or char in "-_") for char in nonce)):
            raise ValueError("ping/pong nonce must be 1-64 ASCII identifier characters")
        return
    if message_type == "get_peers":
        if payload:
            raise ValueError("get_peers payload must be empty")
        return
    if message_type == "peers":
        if set(payload) != {"peers"} or not isinstance(payload["peers"], list):
            raise ValueError("peers payload must contain a peers list")
        if len(payload["peers"]) > 32:
            raise ValueError("peers response exceeds the 32-peer limit")
        for endpoint in payload["peers"]:
            _validate_endpoint(endpoint)
        return
    if message_type == "get_headers":
        if set(payload) != {"locator", "limit"}:
            raise ValueError("get_headers payload has unexpected or missing fields")
        locator = payload["locator"]
        limit = payload["limit"]
        if (not isinstance(locator, list) or not 1 <= len(locator) <= 32
                or any(not _is_hash(item) for item in locator)):
            raise ValueError("header locator must contain 1-32 block hashes")
        if not isinstance(limit, int) or isinstance(limit, bool) or not 1 <= limit <= 200:
            raise ValueError("header limit must be an integer from 1 to 200")
        return
    if message_type == "headers":
        if set(payload) != {"headers"} or not isinstance(payload["headers"], list):
            raise ValueError("headers payload must contain a headers list")
        if len(payload["headers"]) > 200:
            raise ValueError("headers response exceeds the 200-header limit")
        for header in payload["headers"]:
            _validate_block_record(header)
        return
    if message_type == "get_blocks":
        hashes = payload.get("block_hashes")
        if set(payload) != {"block_hashes"} or not isinstance(hashes, list):
            raise ValueError("get_blocks payload must contain block_hashes")
        if not 1 <= len(hashes) <= 16 or any(not _is_hash(item) for item in hashes):
            raise ValueError("block request must contain 1-16 valid hashes")
        return
    if message_type == "blocks":
        blocks = payload.get("blocks")
        if set(payload) != {"blocks"} or not isinstance(blocks, list):
            raise ValueError("blocks payload must contain a blocks list")
        if len(blocks) > 16:
            raise ValueError("blocks response exceeds the 16-block limit")
        for block in blocks:
            _validate_block_record(block)
        return
    if message_type == "new_block":
        if set(payload) != {"block"}:
            raise ValueError("new_block payload must contain exactly one block")
        _validate_block_record(payload["block"])
        return
    if message_type == "tx_relay":
        if set(payload) != {"transaction"}:
            raise ValueError("tx_relay payload must contain exactly one transaction")
        _validate_transaction_record(payload["transaction"])
        return
    if message_type == "get_transactions":
        txids = payload.get("txids")
        if set(payload) != {"txids"} or not isinstance(txids, list):
            raise ValueError("get_transactions payload must contain txids")
        if not 1 <= len(txids) <= 32 or any(not _is_hash(item) for item in txids):
            raise ValueError("transaction request must contain 1-32 valid txids")
        return
    if message_type == "transactions":
        records = payload.get("transactions")
        if set(payload) != {"transactions"} or not isinstance(records, list):
            raise ValueError("transactions payload must contain a transactions list")
        if len(records) > 32:
            raise ValueError("transactions response exceeds the 32-transaction limit")
        for record in records:
            _validate_transaction_record(record)
        return
    if message_type == "tx_ack":
        if set(payload) != {"txid", "status"}:
            raise ValueError("tx_ack payload has unexpected or missing fields")
        if not _is_hash(payload["txid"]):
            raise ValueError("tx_ack txid must be a valid hash")
        if payload["status"] not in ("accepted", "duplicate"):
            raise ValueError("tx_ack status must be accepted or duplicate")
        return
    if message_type == "block_ack":
        if set(payload) != {"block_hash", "status"}:
            raise ValueError("block_ack payload has unexpected or missing fields")
        if not _is_hash(payload["block_hash"]):
            raise ValueError("block_ack block_hash must be a valid hash")
        if payload["status"] not in ("accepted", "duplicate"):
            raise ValueError("block_ack status must be accepted or duplicate")
        return
    raise ValueError("unsupported peer message type")
