# AHCHA peer protocol — working draft

**Version:** 0.1  
**Status:** transport framing prototype; not a finalized network or consensus specification.

## Scope

The first network milestone defines a bounded message envelope and a small vocabulary for future peer communication. It does not yet implement TCP listeners, peer discovery, peer authentication, block/header synchronization, fork choice, encryption, or denial-of-service protection.

## Wire framing

Each message is transmitted as:

1. A four-byte unsigned big-endian body length.
2. Exactly that many UTF-8 JSON bytes.

The current prototype rejects empty frames and frames larger than 1 MiB before reading the body. JSON objects with duplicate keys, invalid UTF-8, non-finite numeric constants, or malformed envelopes are rejected. The sender uses canonical JSON serialization.

## Envelope

Every message has exactly these fields:

| Field | Type | Rule |
|---|---|---|
| `protocol_version` | integer | Must equal 1 |
| `message_type` | string | Must be in the supported message vocabulary |
| `request_id` | string | 1–64 ASCII letters, digits, underscore, or hyphen |
| `payload` | object | Message-specific JSON object |

The current message vocabulary is `hello`, `get_peers`, `peers`, `ping`, `pong`, `get_headers`, `headers`, `get_blocks`, `blocks`, and `new_block`.

## Initial hello payload

The first handshake payload is an object with exactly four fields:

| Field | Type | Rule |
|---|---|---|
| `network_id` | string | 1–64 lowercase ASCII letters, digits, or hyphens; selected by the network specification |
| `genesis_hash` | string | 64 lowercase hexadecimal characters |
| `software_version` | string | 1–32 printable ASCII characters |
| `capabilities` | array | Unique subset of `headers`, `blocks`, and `block_relay` |

A node must compare the received network identifier and genesis hash with its own configured values before treating a peer as compatible. The code does not choose a mainnet or testnet identifier. These fields identify a claimed network; they do not cryptographically authenticate the remote operator or prevent an active attacker from impersonating a peer.

## Bounded payload schemas implemented in the prototype

The implementation validates payload shapes before encoding or accepting a message:

- `ping` / `pong`: one bounded ASCII nonce.
- `get_peers`: empty object; `peers`: at most 32 host/port endpoints.
- `get_headers`: 1–32 locator hashes and a requested limit from 1 to 200; `headers`: at most 200 structurally valid block records.
- `get_blocks`: 1–16 block hashes; `blocks`: at most 16 structurally valid block records.
- `new_block`: exactly one structurally valid block record.

A structurally valid block record is not necessarily a valid block. Receivers must still recompute its hash, check proof of work, parent linkage, timestamps, transactions, signatures, issuance, and all consensus rules using the chain validator. Payload schemas do not replace consensus validation.

## Intended message roles

- `hello`: exchange protocol/network compatibility metadata.
- `get_peers` / `peers`: request and return candidate peer endpoints.
- `ping` / `pong`: check connection liveness and round-trip timing.
- `get_headers` / `headers`: request and return a bounded sequence of block headers.
- `get_blocks` / `blocks`: request and return bounded block data by known identifiers.
- `new_block`: announce a candidate block; receivers must independently validate it.

Payload schemas beyond the initial hello, maximum batch counts, peer scoring, authentication, and rate limits must be specified before a socket server is exposed to untrusted peers. A received block announcement is never trusted merely because its frame is valid.

## Local TCP transport milestone

`prototype/peer_transport.py` now provides a minimal one-connection-at-a-time TCP hello exchange. The listener binds to `127.0.0.1` by default, accepts one connection per `serve_once()` call, applies a socket timeout, checks the network identifier and genesis hash, replies with its own hello, and closes the connection. The client performs the reciprocal identity check.

This is intended only for local development and controlled experiments. It is unencrypted, has no cryptographic peer authentication, has no persistent session, and does not yet exchange blocks or transactions. Do not bind it to a public interface.

## Security requirements before public networking

- Authenticate the intended network using an explicit network identifier and handshake rules.
- Bound message size, batch count, connection count, idle time, and per-peer request rate.
- Validate every block and transaction locally; never trust peer-supplied balances or chain state.
- Define deterministic chain selection and reorganization limits before synchronizing competing histories.
- Add TLS or an independently reviewed authenticated transport design where appropriate.
- Add adversarial tests for slow peers, malformed payloads, replayed messages, duplicate announcements, and resource exhaustion.

## Implementation status

`prototype/network.py` currently implements envelope validation, canonical length-prefixed encoding, bounded frame reading, socket-like send/receive helpers, strict validation of the initial hello identity fields, and bounded schemas for peer lists, liveness checks, header/block requests, and block announcements. It is deliberately transport-light and is not yet a running peer-to-peer node.
