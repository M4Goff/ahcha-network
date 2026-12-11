"""Authenticated, encrypted, persistent TCP peer sessions for AHCHA.

This module is a prototype transport integration. Every connection requires an
out-of-band pinned Ed25519 public key for the remote peer. It never treats a
self-presented key as trusted.
"""
from __future__ import annotations

import json
import socket
import struct
import threading
from typing import Any, Iterable

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from peer_auth import PeerIdentity
from secure_transport import (
    build_transcript,
    derive_secure_channels,
    generate_ephemeral_keypair,
    new_session_nonce,
    sign_transcript,
    verify_transcript,
)

MAX_HANDSHAKE_BYTES = 4096
MAX_PLAINTEXT_BYTES = 1_048_576
_RECORD_OVERHEAD = 8 + 16
_LENGTH = struct.Struct("!I")


def _normalize_pins(public_keys: Iterable[str]) -> frozenset[str]:
    pins = frozenset(public_keys)
    if not pins:
        raise ValueError("trusted peer pin set must not be empty")
    for public_key in pins:
        PeerIdentity(public_key)
    return pins


def _local_public_hex(private_key: Ed25519PrivateKey) -> str:
    return private_key.public_key().public_bytes(
        encoding=serialization.Encoding.Raw,
        format=serialization.PublicFormat.Raw,
    ).hex()


def _read_exact(stream: socket.socket, size: int) -> bytes:
    data = bytearray()
    while len(data) < size:
        part = stream.recv(size - len(data))
        if not part:
            raise ConnectionError("peer closed connection during secure frame")
        data.extend(part)
    return bytes(data)


def _send_frame(stream: socket.socket, body: bytes, limit: int) -> None:
    if not isinstance(body, bytes) or not 1 <= len(body) <= limit:
        raise ValueError("frame is empty or exceeds the configured size limit")
    stream.sendall(_LENGTH.pack(len(body)) + body)


def _receive_frame(stream: socket.socket, limit: int) -> bytes:
    (size,) = _LENGTH.unpack(_read_exact(stream, _LENGTH.size))
    if not 1 <= size <= limit:
        raise ValueError("incoming frame length is invalid or exceeds the limit")
    return _read_exact(stream, size)


def _send_json(stream: socket.socket, value: dict[str, Any]) -> None:
    body = json.dumps(value, sort_keys=True, separators=(",", ":")).encode("ascii")
    _send_frame(stream, body, MAX_HANDSHAKE_BYTES)


def _receive_json(stream: socket.socket) -> dict[str, Any]:
    try:
        value = json.loads(_receive_frame(stream, MAX_HANDSHAKE_BYTES).decode("ascii"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError("secure handshake message is not valid JSON") from exc
    if not isinstance(value, dict):
        raise ValueError("secure handshake message must be an object")
    return value


def _validate_hello(
    value: dict[str, Any], *, network_id: str, genesis_hash: str
) -> PeerIdentity:
    if set(value) != {
        "kind", "network_id", "genesis_hash", "identity",
        "ephemeral", "nonce",
    }:
        raise ValueError("secure hello has unexpected or missing fields")
    if value["kind"] != "ahcha-secure-hello-v1":
        raise ValueError("unsupported secure handshake message")
    if value["network_id"] != network_id:
        raise ValueError("peer belongs to a different network")
    if value["genesis_hash"] != genesis_hash:
        raise ValueError("peer has a different genesis block")
    identity = PeerIdentity(value["identity"])
    for field in ("ephemeral", "nonce"):
        raw = value[field]
        if (not isinstance(raw, str) or len(raw) != 64
                or any(c not in "0123456789abcdef" for c in raw)):
            raise ValueError(f"secure hello {field} must be 32-byte lowercase hex")
    return identity


class SecurePeerConnection:
    """An authenticated ordered TCP session; caller owns and must close it."""

    def __init__(self, stream: socket.socket, channel: Any, remote_identity: PeerIdentity):
        self._stream = stream
        self._channel = channel
        self.remote_identity = remote_identity
        self._closed = False
        self._send_lock = threading.Lock()
        self._receive_lock = threading.Lock()

    def send(self, plaintext: bytes) -> None:
        if self._closed:
            raise ConnectionError("secure peer connection is closed")
        if not isinstance(plaintext, bytes) or len(plaintext) > MAX_PLAINTEXT_BYTES:
            raise ValueError("plaintext must be bytes within the 1 MiB limit")
        with self._send_lock:
            record = self._channel.seal(plaintext)
            _send_frame(self._stream, record, MAX_PLAINTEXT_BYTES + _RECORD_OVERHEAD)

    def receive(self) -> bytes:
        if self._closed:
            raise ConnectionError("secure peer connection is closed")
        with self._receive_lock:
            record = _receive_frame(self._stream, MAX_PLAINTEXT_BYTES + _RECORD_OVERHEAD)
            plaintext = self._channel.open(record)
            if len(plaintext) > MAX_PLAINTEXT_BYTES:
                raise ValueError("decrypted message exceeds the 1 MiB limit")
            return plaintext

    def set_timeout(self, timeout: float) -> None:
        if not isinstance(timeout, (int, float)) or isinstance(timeout, bool) or timeout <= 0:
            raise ValueError("connection timeout must be positive")
        if self._closed:
            raise ConnectionError("secure peer connection is closed")
        self._stream.settimeout(float(timeout))

    def close(self) -> None:
        if not self._closed:
            self._closed = True
            try:
                self._stream.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            self._stream.close()

    def __enter__(self) -> "SecurePeerConnection":
        return self

    def __exit__(self, exc_type: Any, exc: Any, traceback: Any) -> None:
        self.close()


def _handshake(
    stream: socket.socket,
    *,
    network_id: str,
    genesis_hash: str,
    identity_private_key: Ed25519PrivateKey,
    trusted_peer_public_keys: Iterable[str],
    is_initiator: bool,
) -> SecurePeerConnection:
    local_identity = PeerIdentity(_local_public_hex(identity_private_key))
    trusted = _normalize_pins(trusted_peer_public_keys)
    local_ephemeral_private, local_ephemeral = generate_ephemeral_keypair()
    local_nonce = new_session_nonce()
    local_hello = {
        "kind": "ahcha-secure-hello-v1",
        "network_id": network_id,
        "genesis_hash": genesis_hash,
        "identity": local_identity.public_key,
        "ephemeral": local_ephemeral,
        "nonce": local_nonce,
    }

    if is_initiator:
        _send_json(stream, local_hello)
        remote_hello = _receive_json(stream)
    else:
        remote_hello = _receive_json(stream)
        _send_json(stream, local_hello)

    remote_identity = _validate_hello(
        remote_hello, network_id=network_id, genesis_hash=genesis_hash
    )
    if remote_identity.public_key not in trusted:
        raise PermissionError(
            "peer identity is not in the configured trusted public-key pins"
        )

    if is_initiator:
        initiator_identity, responder_identity = local_identity, remote_identity
        initiator_ephemeral, responder_ephemeral = local_ephemeral, remote_hello["ephemeral"]
        initiator_nonce, responder_nonce = local_nonce, remote_hello["nonce"]
    else:
        initiator_identity, responder_identity = remote_identity, local_identity
        initiator_ephemeral, responder_ephemeral = remote_hello["ephemeral"], local_ephemeral
        initiator_nonce, responder_nonce = remote_hello["nonce"], local_nonce

    transcript = build_transcript(
        network_id=network_id,
        genesis_hash=genesis_hash,
        initiator_identity=initiator_identity,
        responder_identity=responder_identity,
        initiator_ephemeral=initiator_ephemeral,
        responder_ephemeral=responder_ephemeral,
        initiator_nonce=initiator_nonce,
        responder_nonce=responder_nonce,
    )
    local_signature = sign_transcript(identity_private_key, transcript)
    if is_initiator:
        _send_json(stream, {"kind": "ahcha-secure-signature-v1", "signature": local_signature})
        remote_signature_message = _receive_json(stream)
    else:
        remote_signature_message = _receive_json(stream)
        _send_json(stream, {"kind": "ahcha-secure-signature-v1", "signature": local_signature})

    if set(remote_signature_message) != {"kind", "signature"} or remote_signature_message["kind"] != "ahcha-secure-signature-v1":
        raise ValueError("invalid secure handshake signature message")
    if not verify_transcript(remote_identity, remote_signature_message["signature"], transcript):
        raise PermissionError("peer failed transcript signature verification")

    channel = derive_secure_channels(
        ephemeral_private=local_ephemeral_private,
        peer_ephemeral_public=remote_hello["ephemeral"],
        transcript=transcript,
        is_initiator=is_initiator,
    )
    return SecurePeerConnection(stream, channel, remote_identity)


def connect_secure_peer(
    host: str,
    port: int,
    *,
    network_id: str,
    genesis_hash: str,
    identity_private_key: Ed25519PrivateKey,
    trusted_peer_public_keys: Iterable[str],
    timeout: float = 5.0,
) -> SecurePeerConnection:
    """Connect and authenticate a pinned remote peer before returning a channel."""
    if not isinstance(timeout, (int, float)) or isinstance(timeout, bool) or timeout <= 0:
        raise ValueError("timeout must be a positive number")
    stream = socket.create_connection((host, port), timeout=float(timeout))
    try:
        stream.settimeout(float(timeout))
        return _handshake(
            stream, network_id=network_id, genesis_hash=genesis_hash,
            identity_private_key=identity_private_key,
            trusted_peer_public_keys=trusted_peer_public_keys,
            is_initiator=True,
        )
    except Exception:
        stream.close()
        raise


class SecurePeerListener:
    """Small listener for sequential authenticated peer sessions."""

    def __init__(
        self,
        *,
        network_id: str,
        genesis_hash: str,
        identity_private_key: Ed25519PrivateKey,
        trusted_peer_public_keys: Iterable[str],
        host: str = "127.0.0.1",
        port: int = 0,
        timeout: float = 5.0,
        backlog: int = 8,
    ) -> None:
        if not isinstance(timeout, (int, float)) or isinstance(timeout, bool) or timeout <= 0:
            raise ValueError("timeout must be a positive number")
        if not isinstance(port, int) or isinstance(port, bool) or not 0 <= port <= 65535:
            raise ValueError("port must be an integer from 0 to 65535")
        if not isinstance(backlog, int) or isinstance(backlog, bool) or not 1 <= backlog <= 128:
            raise ValueError("backlog must be from 1 to 128")
        self.network_id = network_id
        self.genesis_hash = genesis_hash
        self.identity_private_key = identity_private_key
        self.trusted_peer_public_keys = _normalize_pins(trusted_peer_public_keys)
        self.host, self.port = host, port
        self.timeout, self.backlog = float(timeout), backlog
        self._listener: socket.socket | None = None

    def start(self) -> tuple[str, int]:
        if self._listener is not None:
            raise RuntimeError("secure peer listener is already started")
        listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        try:
            listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            listener.bind((self.host, self.port))
            listener.listen(self.backlog)
            listener.settimeout(self.timeout)
        except Exception:
            listener.close()
            raise
        self._listener = listener
        address = listener.getsockname()
        return address[0], address[1]

    def accept(self) -> SecurePeerConnection:
        if self._listener is None:
            raise RuntimeError("secure peer listener has not been started")
        stream, _address = self._listener.accept()
        try:
            stream.settimeout(self.timeout)
            return _handshake(
                stream, network_id=self.network_id, genesis_hash=self.genesis_hash,
                identity_private_key=self.identity_private_key,
                trusted_peer_public_keys=self.trusted_peer_public_keys,
                is_initiator=False,
            )
        except Exception:
            stream.close()
            raise

    def close(self) -> None:
        if self._listener is not None:
            self._listener.close()
            self._listener = None

    def __enter__(self) -> "SecurePeerListener":
        self.start()
        return self

    def __exit__(self, exc_type: Any, exc: Any, traceback: Any) -> None:
        self.close()
