"""Experimental versioned AHCHA address codec using Bech32m.

The human-readable prefix (HRP) is supplied by the caller and is deliberately
not fixed here. This module is an encoding experiment, not a finalized network
address specification.
"""
from __future__ import annotations

CHARSET = "qpzry9x8gf2tvdw0s3jn54khce6mua7l"
CHARSET_REV = {char: index for index, char in enumerate(CHARSET)}
BECH32M_CONST = 0x2BC830A3
MAX_ADDRESS_LENGTH = 90
ADDRESS_VERSION = 0
PUBLIC_KEY_LENGTH = 32


def _validate_hrp(hrp: str) -> str:
    if not isinstance(hrp, str) or not hrp:
        raise ValueError("hrp must be a non-empty string")
    if any(ord(char) < 33 or ord(char) > 126 for char in hrp):
        raise ValueError("hrp must contain printable ASCII characters only")
    if hrp.lower() != hrp:
        raise ValueError("hrp must be lowercase")
    return hrp


def _polymod(values: list[int]) -> int:
    generators = (0x3B6A57B2, 0x26508E6D, 0x1EA119FA, 0x3D4233DD, 0x2A1462B3)
    checksum = 1
    for value in values:
        top = checksum >> 25
        checksum = ((checksum & 0x1FFFFFF) << 5) ^ value
        for index, generator in enumerate(generators):
            if (top >> index) & 1:
                checksum ^= generator
    return checksum


def _hrp_expand(hrp: str) -> list[int]:
    return ([ord(char) >> 5 for char in hrp]
            + [0]
            + [ord(char) & 31 for char in hrp])


def _create_checksum(hrp: str, data: list[int]) -> list[int]:
    values = _hrp_expand(hrp) + data + [0] * 6
    polymod = _polymod(values) ^ BECH32M_CONST
    return [(polymod >> (5 * (5 - index))) & 31 for index in range(6)]


def _convert_bits(data: bytes | list[int], from_bits: int, to_bits: int,
                  pad: bool) -> list[int]:
    accumulator = 0
    bit_count = 0
    result: list[int] = []
    max_value = (1 << to_bits) - 1
    max_accumulator = (1 << (from_bits + to_bits - 1)) - 1

    for value in data:
        if value < 0 or value >> from_bits:
            raise ValueError("input value exceeds source bit width")
        accumulator = ((accumulator << from_bits) | value) & max_accumulator
        bit_count += from_bits
        while bit_count >= to_bits:
            bit_count -= to_bits
            result.append((accumulator >> bit_count) & max_value)

    if pad:
        if bit_count:
            result.append((accumulator << (to_bits - bit_count)) & max_value)
    elif bit_count >= from_bits or ((accumulator << (to_bits - bit_count)) & max_value):
        raise ValueError("invalid bit conversion padding")
    return result


def encode_address(public_key: bytes, hrp: str,
                   version: int = ADDRESS_VERSION) -> str:
    """Encode a 32-byte Ed25519 public key as a versioned Bech32m address."""
    hrp = _validate_hrp(hrp)
    if not isinstance(public_key, bytes) or len(public_key) != PUBLIC_KEY_LENGTH:
        raise ValueError("public_key must be exactly 32 bytes")
    if not isinstance(version, int) or isinstance(version, bool) or not 0 <= version <= 255:
        raise ValueError("version must be an integer from 0 to 255")

    payload = bytes([version]) + public_key
    data = _convert_bits(payload, 8, 5, True)
    combined = data + _create_checksum(hrp, data)
    address = hrp + "1" + "".join(CHARSET[value] for value in combined)
    if len(address) > MAX_ADDRESS_LENGTH:
        raise ValueError("encoded address exceeds the Bech32 length limit")
    return address


def decode_address(address: str, expected_hrp: str | None = None,
                   supported_versions: tuple[int, ...] = (ADDRESS_VERSION,)) -> tuple[int, bytes]:
    """Decode an address and return (version, 32-byte public key).

    The expected HRP is optional for generic decoding. Wallets and nodes should
    always provide their configured network HRP to prevent cross-network use.
    """
    if not isinstance(address, str) or not address:
        raise ValueError("address must be a non-empty string")
    if len(address) > MAX_ADDRESS_LENGTH:
        raise ValueError("address exceeds the Bech32 length limit")
    if address.lower() != address and address.upper() != address:
        raise ValueError("mixed-case addresses are not permitted")
    normalized = address.lower()
    separator = normalized.rfind("1")
    if separator < 1 or separator + 7 > len(normalized):
        raise ValueError("invalid address separator or missing checksum")

    hrp = normalized[:separator]
    _validate_hrp(hrp)
    if expected_hrp is not None and hrp != _validate_hrp(expected_hrp):
        raise ValueError("address belongs to a different network prefix")

    try:
        data = [CHARSET_REV[char] for char in normalized[separator + 1:]]
    except KeyError as exc:
        raise ValueError("address contains an invalid Bech32 character") from exc

    if _polymod(_hrp_expand(hrp) + data) != BECH32M_CONST:
        raise ValueError("invalid Bech32m checksum")

    payload = bytes(_convert_bits(data[:-6], 5, 8, False))
    if len(payload) != 1 + PUBLIC_KEY_LENGTH:
        raise ValueError("address payload has an invalid length")
    version = payload[0]
    if version not in supported_versions:
        raise ValueError("unsupported address version")
    return version, payload[1:]
