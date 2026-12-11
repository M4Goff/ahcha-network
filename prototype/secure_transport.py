"""Authenticated ephemeral key agreement and AEAD channel primitives.

This module is deliberately transport-agnostic. Callers must exchange and
verify both identity signatures over the exact same transcript, pin the remote
Ed25519 identity through a trusted admission mechanism, then derive a channel.
It does not itself implement a socket handshake or peer trust policy.
"""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import os
import struct

from cryptography.exceptions import InvalidSignature, InvalidTag
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey
from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey, X25519PublicKey
from cryptography.hazmat.primitives.ciphers.aead import ChaCha20Poly1305
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from peer_auth import PeerIdentity, _context_bytes, _hex_bytes

_DOMAIN = b"AHCHA authenticated key agreement v1\x00"
_NONCE_BYTES = 32
_MAX_SEQUENCE = (1 << 64) - 1


def _raw_public(key) -> bytes:
    return key.public_bytes(
        encoding=serialization.Encoding.Raw,
        format=serialization.PublicFormat.Raw,
    )


def generate_ephemeral_keypair() -> tuple[X25519PrivateKey, str]:
    """Create a fresh X25519 key pair for one connection only."""
    private = X25519PrivateKey.generate()
    return private, _raw_public(private.public_key()).hex()


def new_session_nonce() -> str:
    """Return a fresh 256-bit random handshake nonce."""
    return os.urandom(_NONCE_BYTES).hex()


def build_transcript(
    *,
    network_id: str,
    genesis_hash: str,
    initiator_identity: PeerIdentity,
    responder_identity: PeerIdentity,
    initiator_ephemeral: str,
    responder_ephemeral: str,
    initiator_nonce: str,
    responder_nonce: str,
) -> bytes:
    """Canonical transcript. Initiator/responder ordering is never inferred."""
    if not isinstance(initiator_identity, PeerIdentity) or not isinstance(responder_identity, PeerIdentity):
        raise TypeError("both peer identities must be PeerIdentity values")
    context = _context_bytes(network_id, genesis_hash)
    init_eph = _hex_bytes(initiator_ephemeral, expected_bytes=32, field="initiator_ephemeral")
    resp_eph = _hex_bytes(responder_ephemeral, expected_bytes=32, field="responder_ephemeral")
    init_nonce = _hex_bytes(initiator_nonce, expected_bytes=32, field="initiator_nonce")
    resp_nonce = _hex_bytes(responder_nonce, expected_bytes=32, field="responder_nonce")
    init_id = bytes.fromhex(initiator_identity.public_key)
    resp_id = bytes.fromhex(responder_identity.public_key)
    return (_DOMAIN + struct.pack("!H", len(context)) + context + init_id + resp_id
            + init_eph + resp_eph + init_nonce + resp_nonce)


def sign_transcript(private_key: Ed25519PrivateKey, transcript: bytes) -> str:
    """Sign the complete handshake transcript with the node identity key."""
    if not isinstance(private_key, Ed25519PrivateKey):
        raise TypeError("private_key must be an Ed25519PrivateKey")
    if not isinstance(transcript, bytes) or not transcript.startswith(_DOMAIN):
        raise ValueError("invalid AHCHA handshake transcript")
    return private_key.sign(transcript).hex()


def verify_transcript(identity: PeerIdentity, signature: str, transcript: bytes) -> bool:
    """Verify a peer's transcript signature against its pinned public identity."""
    try:
        if not isinstance(identity, PeerIdentity) or not isinstance(transcript, bytes) or not transcript.startswith(_DOMAIN):
            return False
        sig = _hex_bytes(signature, expected_bytes=64, field="signature")
        Ed25519PublicKey.from_public_bytes(bytes.fromhex(identity.public_key)).verify(sig, transcript)
        return True
    except (ValueError, TypeError, InvalidSignature):
        return False


@dataclass
class SecureChannel:
    """Ordered, directional ChaCha20-Poly1305 channel with strict sequence checks."""

    _send_key: bytes
    _receive_key: bytes
    _transcript_hash: bytes
    _send_label: bytes
    _receive_label: bytes
    _send_sequence: int = 0
    _receive_sequence: int = 0

    def __post_init__(self) -> None:
        if any(len(value) != 32 for value in (self._send_key, self._receive_key)):
            raise ValueError("channel keys must be 32 bytes")
        if len(self._transcript_hash) != 32:
            raise ValueError("transcript hash must be 32 bytes")
        if self._send_label == self._receive_label:
            raise ValueError("send and receive directions must be distinct")

    @staticmethod
    def _nonce(sequence: int) -> bytes:
        return b"\x00\x00\x00\x00" + sequence.to_bytes(8, "big")

    def seal(self, plaintext: bytes) -> bytes:
        """Encrypt one ordered record; output is sequence(8) || AEAD ciphertext."""
        if not isinstance(plaintext, bytes):
            raise TypeError("plaintext must be bytes")
        if self._send_sequence > _MAX_SEQUENCE:
            raise OverflowError("secure channel send sequence exhausted")
        sequence = self._send_sequence
        aad = self._transcript_hash + self._send_label + sequence.to_bytes(8, "big")
        ciphertext = ChaCha20Poly1305(self._send_key).encrypt(
            self._nonce(sequence), plaintext, aad
        )
        self._send_sequence += 1
        return sequence.to_bytes(8, "big") + ciphertext

    def open(self, record: bytes) -> bytes:
        """Decrypt only the exact next record; reject replay, reordering and tampering."""
        if not isinstance(record, bytes) or len(record) < 8 + 16:
            raise ValueError("encrypted record is truncated")
        sequence = int.from_bytes(record[:8], "big")
        if sequence != self._receive_sequence:
            raise ValueError("encrypted record sequence is unexpected or replayed")
        aad = self._transcript_hash + self._receive_label + record[:8]
        try:
            plaintext = ChaCha20Poly1305(self._receive_key).decrypt(
                self._nonce(sequence), record[8:], aad
            )
        except InvalidTag as exc:
            raise ValueError("encrypted record authentication failed") from exc
        self._receive_sequence += 1
        return plaintext


def derive_secure_channels(
    *,
    ephemeral_private: X25519PrivateKey,
    peer_ephemeral_public: str,
    transcript: bytes,
    is_initiator: bool,
) -> SecureChannel:
    """Derive independent initiator->responder and responder->initiator keys."""
    if not isinstance(ephemeral_private, X25519PrivateKey):
        raise TypeError("ephemeral_private must be an X25519PrivateKey")
    if not isinstance(transcript, bytes) or not transcript.startswith(_DOMAIN):
        raise ValueError("invalid AHCHA handshake transcript")
    peer_public = X25519PublicKey.from_public_bytes(
        _hex_bytes(peer_ephemeral_public, expected_bytes=32, field="peer_ephemeral_public")
    )
    shared_secret = ephemeral_private.exchange(peer_public)
    transcript_hash = hashlib.sha256(transcript).digest()
    material = HKDF(
        algorithm=hashes.SHA256(),
        length=64,
        salt=transcript_hash,
        info=b"AHCHA channel keys v1",
    ).derive(shared_secret)
    initiator_to_responder, responder_to_initiator = material[:32], material[32:]
    if is_initiator:
        send_key, receive_key = initiator_to_responder, responder_to_initiator
        send_label, receive_label = b"I->R", b"R->I"
    else:
        send_key, receive_key = responder_to_initiator, initiator_to_responder
        send_label, receive_label = b"R->I", b"I->R"
    return SecureChannel(
        send_key, receive_key, transcript_hash, send_label, receive_label
    )
