# AHCHA peer protocol — working draft

**Version:** 0.1  
**Status:** evolving prototype specification; not a finalized network or consensus specification.

## Scope

The prototype now includes bounded message framing, pinned authenticated encrypted TCP sessions, competing-branch storage, provisional fork choice, locator-based chain synchronization, bounded transaction-pool relay, and a concurrent inbound peer-session manager. These are research components, not a finalized consensus/network specification or a production P2P stack.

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

The current message vocabulary is `hello`, `get_peers`, `peers`, `ping`, `pong`, `get_headers`, `headers`, `get_blocks`, `blocks`, `new_block`, `block_ack`, `tx_relay`, `get_transactions`, `transactions`, and `tx_ack`.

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
- `new_block`: exactly one structurally valid block record; `block_ack`: one valid block hash and an `accepted` or `duplicate` status.\n- `tx_relay`: one structurally valid signed transaction record; `get_transactions`: 1–32 transaction IDs; `transactions`: at most 32 transaction records; `tx_ack`: one transaction ID and an `accepted` or `duplicate` status. Full signature, UTXO, and conflict validation remains local to the receiving node.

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

## Cryptographic peer identity milestone (primitives; now used by secure TCP sessions)

The prototype now includes `prototype/peer_auth.py`, using the established Ed25519 implementation from the existing `cryptography` dependency:

- Each node can generate a 32-byte Ed25519 private key and a 32-byte public identity. The private key is not included in the public identity object or any wire payload.
- A peer fingerprint is SHA-256 over the raw public key and is suitable as a compact display/pinning identifier; it is not a certificate or proof of real-world operator identity.
- A verifier creates a fresh 256-bit random challenge. The prover signs a domain-separated transcript that binds the challenge to the network ID, genesis hash, prover public key, and verifier public key.
- The verifier checks the Ed25519 signature against the expected peer public key. Both directions must perform independent challenge-response exchanges to establish mutual authentication.
- A bounded in-memory `ReplayGuard` rejects reuse of recent challenges. Session code must consume each challenge exactly once and define safe persistence/eviction behavior across reconnects.

These are cryptographic primitives and unit tests, not yet an authenticated TCP handshake. The current `peer_transport.py` still performs only the unauthenticated hello exchange. Do not expose it to untrusted networks or treat a self-presented public key as a trusted peer: a deployment needs an out-of-band trust/pinning or reviewed peer-admission policy, integration of both challenge directions into the live session, strict handshake timeouts, and independent security review. Authentication does not encrypt traffic; authenticated encryption and session-key establishment remain a separate next milestone.


## Secure-channel primitives milestone (integrated into the separate secure TCP transport)

Added `prototype/secure_transport.py` and `prototype/test_secure_transport.py`:

- Fresh per-connection X25519 ephemeral key pairs.
- Canonical handshake transcript binding network ID, genesis hash, both pinned Ed25519 identities, both ephemeral public keys, and independent random nonces.
- Both peers must sign and verify that exact transcript with their Ed25519 identity keys before accepting the session.
- HKDF-SHA256 derives independent directional keys from the X25519 shared secret and transcript hash.
- ChaCha20-Poly1305 protects records with transcript- and direction-bound associated data and strict ordered sequence numbers; replay, reordering, and tampering are rejected.

This is a set of cryptographic building blocks, not yet a live TCP secure handshake. The application must verify both signatures against identities obtained from a trusted pinning/admission mechanism before calling `derive_secure_channels`. Ephemeral keys must never be reused. The channel currently requires ordered delivery and has no key-update/rekey protocol. Do not expose the existing plaintext TCP transport to untrusted networks. Production use requires a complete handshake state machine, protocol framing integration, limits/timeouts, key storage policy, interoperability tests, fuzzing, and independent cryptographic review.

## Authenticated encrypted TCP sessions (prototype integration)

`prototype/secure_peer_transport.py` adds a separate TCP session API:

- `SecurePeerListener` accepts a connection and `connect_secure_peer` initiates one.
- Both endpoints are configured with the remote Ed25519 public key out of band. A presented key not present in that pin set is rejected. A fingerprint is useful for display, but the trust decision is the exact configured public key.
- The peers exchange bounded hello frames containing the network ID, genesis hash, Ed25519 identity, fresh X25519 ephemeral public key, and fresh random nonce.
- Both endpoints sign the same canonical transcript and verify the remote signature against the pinned identity before deriving session keys.
- X25519, HKDF-SHA256, and directional ChaCha20-Poly1305 keys protect persistent ordered records. Each record is sequence checked; replay, reordering, and modification are rejected.
- Handshake frames are capped at 4 KiB; plaintext application messages are capped at 1 MiB; socket operations use a configurable timeout. The listener has a bounded accept backlog. `prototype/peer_session_manager.py` accepts authenticated sessions and runs a bounded number of per-peer request-serving workers concurrently.

The authenticated encrypted TCP transport is wired to the application dispatcher and concurrent inbound peer-session manager. There is still no key-update/rekey protocol, autonomous peer discovery, automatic reconnection, outbound request multiplexing, peer scoring, comprehensive rate limiting, or production-grade denial-of-service defense. The existing `prototype/peer_transport.py` remains a separate plaintext hello-only local experiment and must not be exposed to untrusted networks. The secure transport is still a research prototype and requires fuzzing, interoperability testing, operational key storage design, and independent security review before any public deployment.

## Fork choice and automatic chain synchronization (provisional prototype)

`prototype/chain_manager.py` stores validated competing branches and selects the active branch deterministically. Each candidate path is reconstructed to the configured genesis and replayed through the full current `Chain.is_valid()` validator before it is retained. Storage and reorganization depth are bounded. The manager rejects unknown parents, malformed block fields, wrong heights, invalid consensus data, and candidates beyond local safety limits.

**Provisional work rule:** the current chain prototype uses one fixed leading-hex-zero difficulty for every block. The manager therefore assigns each non-genesis block `16 ** difficulty` work units and compares cumulative work. Equal-work branches use the lexicographically larger tip hash as a deterministic tie-break. This rule is only internally consistent with the current fixed-difficulty experiment. It is not a final AHCHA consensus commitment and must be replaced or formally reviewed before a public testnet. A dynamic difficulty algorithm cannot be introduced without defining its exact target/work calculation and retarget rules.

`synchronize_from_peer()` requests bounded locator-based batches, downloads the peer's active branch, validates every block through `ChainManager`, and switches only when the candidate ranks higher under the provisional rule. The current `headers` payload still carries complete block records rather than compact headers.

## Transaction relay prototype

`prototype/transaction_pool.py` maintains a bounded in-memory UTXO transaction pool. Incoming records are parsed, transaction IDs checked, and signatures, ownership, spendability, output totals, and pending conflicts validated by replaying the active chain state plus pending transactions. The pool supports bounded retrieval, block-template selection, and reconciliation after a chain change, including re-queuing still-valid transactions from blocks detached by a reorganization. The encrypted protocol supports `tx_relay`, `get_transactions`, `transactions`, and `tx_ack`.

The pool is not persistent and does not define a fee market, transaction replacement policy, or privacy-preserving relay. The peer manager now rebroadcasts newly accepted transactions and blocks to connected peers while excluding the source peer; duplicate detection stops simple relay loops. This is a basic gossip prototype, not a production propagation protocol. The UTXO transaction and Ed25519 signing model remain experimental.

## Concurrent peer session management

`prototype/peer_session_manager.py` accepts multiple pinned authenticated peers and assigns each session a bounded worker thread. It enforces a configurable maximum peer count, rejects duplicate peer identities, applies an idle timeout, and closes sessions during shutdown. Outbound authenticated connections can be registered through the same manager.

The manager serves inbound requests concurrently and rebroadcasts newly accepted blocks and transactions to other connected peers. Its outbound `connect_peer()` path can synchronize the active chain by locator before registering the session. It does not yet implement autonomous discovery, reconnect/backoff, a full-duplex request multiplexer, periodic heartbeat scheduling, peer reputation, or comprehensive per-peer bandwidth and CPU quotas. These gaps remain before production use.

## Security and verification status

The new fork-choice, synchronization, transaction-pool, transaction-relay, and concurrent-session tests are part of the repository test suite. A recent CI run exposed one test import error in the transaction-pool reconciliation test; that import has been corrected. The corrected revision's CI result must be checked before describing the suite as passing. No independent security audit, external interoperability review, fuzzing campaign, or production load test has yet been completed.

The old plaintext `prototype/peer_transport.py` remains loopback-only. No prototype transport or consensus component is approved for public-network deployment or real-value use.

## Local load-test harness

`prototype/load_test.py` runs a repeatable loopback benchmark over authenticated encrypted TCP sessions. It accepts configurable peer and ping counts and reports completed/failed messages, throughput, mean latency, and p50/p95 latency. Example:

```bash
python prototype/load_test.py --peers 8 --messages 250
```

The CI suite includes a small two-peer encrypted concurrency smoke test. This is not a full network capacity test: it does not model internet latency, packet loss, adversarial peers, large-scale block propagation, sustained transaction gossip, CPU/memory ceilings, or multi-hour soak behavior. Those tests still need a controlled multi-machine testnet and an independent test plan.
