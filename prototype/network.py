"""Bounded, versioned message framing for the AHCHA peer-network prototype.

This module defines a transport-neutral wire envelope. It does not open sockets,
authenticate peers, or establish consensus rules.
"""
from __future__ import annotations

import json
import struct
from typing import Any

PROTOCOL_VERSION = 1
MAX_MESSAGE_BYTES = 1_048_576
_HEADER = struct.Struct("!I")
_CAPABILITIES = frozenset({"headers", "blocks", "block_relay"})
_MESSAGE_TYPES = frozenset({
    "hello", "get_peers", "peers", "ping", "pong",
    "get_headers", "headers", "get_blocks", "blocks", "new_block",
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
