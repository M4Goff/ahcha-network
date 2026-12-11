"""Ed25519 peer identity and challenge-response primitives for AHCHA.

This module provides authenticated identity proofs, not encrypted transport.
Run a fresh challenge in each direction for mutual authentication. The caller
must bind the challenge to the active connection and enforce one-time use.
"""
from __future__ import annotations

from collections import deque
from dataclasses import dataclass
import hashlib
import os
from typing import Iterable

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import (
    Ed25519PrivateKey,
    Ed25519PublicKey,
)

_DOMAIN = b"AHCHA peer-authentication v1\x00"
_CHALLENGE_BYTES = 32
_PUBLIC_KEY_BYTES = 32
_SIGNATURE_BYTES = 64


def _hex_bytes(value: str, *, expected_bytes: int, field: str) -> bytes:
    if not isinstance(value, str) or len(value) != expected_bytes * 2:
        raise ValueError(f"{field} must be {expected_bytes} bytes encoded as lowercase hex")
    if any(char not in "0123456789abcdef" for char in value):
        raise ValueError(f"{field} must be {expected_bytes} bytes encoded as lowercase hex")
    return bytes.fromhex(value)


def _context_bytes(network_id: str, genesis_hash: str) -> bytes:
    if (not isinstance(network_id, str) or not 1 <= len(network_id) <= 64
            or not network_id.isascii()
            or any(not (c.islower() or c.isdigit() or c == "-") for c in network_id)):
        raise ValueError("network_id must be 1-64 lowercase ASCII letters, digits, or hyphens")
    genesis = _hex_bytes(genesis_hash, expected_bytes=32, field="genesis_hash")
    network = network_id.encode("ascii")
    return (len(network).to_bytes(2, "big") + network + genesis)


@dataclass(frozen=True)
class PeerIdentity:
    """An Ed25519 public identity; private key material is never serialized."""

    public_key: str

    def __post_init__(self) -> None:
        _hex_bytes(self.public_key, expected_bytes=_PUBLIC_KEY_BYTES, field="public_key")

    @property
    def fingerprint(self) -> str:
        return hashlib.sha256(bytes.fromhex(self.public_key)).hexdigest()


def generate_identity() -> tuple[Ed25519PrivateKey, PeerIdentity]:
    """Generate a new Ed25519 identity. Persist the private key securely locally."""
    private_key = Ed25519PrivateKey.generate()
    raw_public = private_key.public_key().public_bytes(
        encoding=serialization.Encoding.Raw,
        format=serialization.PublicFormat.Raw,
    )
    return private_key, PeerIdentity(raw_public.hex())


def identity_from_private_bytes(raw: bytes) -> tuple[Ed25519PrivateKey, PeerIdentity]:
    """Restore an Ed25519 identity from exactly 32 locally-held private bytes."""
    if not isinstance(raw, bytes) or len(raw) != 32:
        raise ValueError("Ed25519 private key must be exactly 32 raw bytes")
    private_key = Ed25519PrivateKey.from_private_bytes(raw)
    public = private_key.public_key().public_bytes(
        encoding=serialization.Encoding.Raw,
        format=serialization.PublicFormat.Raw,
    )
    return private_key, PeerIdentity(public.hex())


def new_challenge() -> str:
    """Return a cryptographically random, one-use 256-bit challenge."""
    return os.urandom(_CHALLENGE_BYTES).hex()


def _proof_message(
    *, network_id: str, genesis_hash: str, challenge: str,
    prover_public_key: str, verifier_public_key: str,
) -> bytes:
    context = _context_bytes(network_id, genesis_hash)
    nonce = _hex_bytes(challenge, expected_bytes=_CHALLENGE_BYTES, field="challenge")
    prover = _hex_bytes(prover_public_key, expected_bytes=32, field="prover_public_key")
    verifier = _hex_bytes(verifier_public_key, expected_bytes=32, field="verifier_public_key")
    return _DOMAIN + context + nonce + prover + verifier


def sign_challenge(
    private_key: Ed25519PrivateKey,
    *,
    network_id: str,
    genesis_hash: str,
    challenge: str,
    verifier_public_key: str,
) -> str:
    """Sign a verifier's fresh challenge, binding proof to network and both keys."""
    if not isinstance(private_key, Ed25519PrivateKey):
        raise TypeError("private_key must be an Ed25519PrivateKey")
    prover_public_key = private_key.public_key().public_bytes(
        encoding=serialization.Encoding.Raw,
        format=serialization.PublicFormat.Raw,
    ).hex()
    message = _proof_message(
        network_id=network_id,
        genesis_hash=genesis_hash,
        challenge=challenge,
        prover_public_key=prover_public_key,
        verifier_public_key=verifier_public_key,
    )
    return private_key.sign(message).hex()


def verify_challenge(
    identity: PeerIdentity,
    signature: str,
    *,
    network_id: str,
    genesis_hash: str,
    challenge: str,
    verifier_public_key: str,
) -> bool:
    """Verify a challenge proof; malformed data and invalid signatures return False."""
    try:
        if not isinstance(identity, PeerIdentity):
            return False
        sig = _hex_bytes(signature, expected_bytes=_SIGNATURE_BYTES, field="signature")
        message = _proof_message(
            network_id=network_id,
            genesis_hash=genesis_hash,
            challenge=challenge,
            prover_public_key=identity.public_key,
            verifier_public_key=verifier_public_key,
        )
        Ed25519PublicKey.from_public_bytes(bytes.fromhex(identity.public_key)).verify(
            sig, message
        )
        return True
    except (ValueError, TypeError, InvalidSignature):
        return False


class ReplayGuard:
    """Bounded in-memory one-time challenge tracker; persist/reconcile at session layer."""

    def __init__(self, max_entries: int = 10000) -> None:
        if (not isinstance(max_entries, int) or isinstance(max_entries, bool)
                or not 1 <= max_entries <= 1_000_000):
            raise ValueError("max_entries must be an integer from 1 to 1000000")
        self.max_entries = max_entries
        self._seen: set[str] = set()
        self._order: deque[str] = deque()

    def consume(self, challenge: str) -> bool:
        """Return False for a replay; retain only the most recent bounded set."""
        try:
            _hex_bytes(challenge, expected_bytes=_CHALLENGE_BYTES, field="challenge")
        except ValueError:
            return False
        if challenge in self._seen:
            return False
        self._seen.add(challenge)
        self._order.append(challenge)
        if len(self._order) > self.max_entries:
            expired = self._order.popleft()
            self._seen.remove(expired)
        return True
