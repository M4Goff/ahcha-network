# AHCHA security review preparation

**Status:** internal engineering checklist. This document is not an audit, certification, or independent review.

## Scope reviewed in the prototype

- Pinned Ed25519 peer identities and signed handshake transcript.
- Ephemeral X25519 key agreement, HKDF-SHA256, and ChaCha20-Poly1305 records.
- Bounded message framing and strict message schemas.
- Competing-branch validation and provisional fork choice.
- Locator-based synchronization and reorganization handling.
- Bounded UTXO transaction pool and transaction/block gossip.
- Concurrent peer-session limits and idle timeouts.

## Existing defensive controls

- Peers must present a public key configured in the trusted pin set.
- Handshake signatures bind network ID, genesis hash, both identities, ephemeral keys, and nonces.
- Application records are authenticated, ordered, and replay/reordering resistant.
- Handshake and application frames have explicit size limits.
- Block candidates are reconstructed from configured genesis and fully replayed through the current chain validator before being retained.
- Competing-branch storage and automatic reorganization depth are bounded.
- Transactions are validated against replayed UTXO state, including signatures, ownership, spendability, and pending conflicts.
- Peer count, message batch sizes, transaction pool size, and connection idle time are bounded.

## Critical unresolved risks and design gaps

1. **Consensus is not final.** The proof-of-work rule is a leading-hex-zero experiment with fixed difficulty. Current chainwork `16 ** difficulty` is only a provisional comparison under that fixed model. Difficulty adjustment, timestamp constraints, final block validity, and network upgrade rules are unresolved.
2. **No independent cryptographic review.** The transport design and implementation need review by a qualified reviewer familiar with protocol state machines and cryptographic engineering.
3. **No fuzzing campaign.** JSON schemas, block parsing, transaction parsing, handshake parsing, encrypted framing, and reorganization paths need coverage-guided fuzzing.
4. **No independent interoperability test.** Two independent implementations must agree on transcript bytes, canonical encoding, work calculation, transaction IDs, and validation outcomes.
5. **No production DoS controls.** Per-peer CPU quotas, bandwidth quotas, request-rate limits, connection admission, reputation, and robust slow-client defenses are incomplete.
6. **No autonomous discovery or reconnection.** Peer endpoints and trusted pins are configured out of band. There is no reviewed Sybil-resistant admission policy.
7. **No rekey protocol.** Session keys are not rotated during long-lived connections.
8. **Persistence is incomplete.** The branch index and transaction pool are in memory; crash-safe branch recovery and mempool persistence are not implemented.
9. **No production wallet or key custody review.** User private-key storage, recovery, address standards, and signing UX are not finalized.
10. **No public testnet operations plan.** Monitoring, incident response, upgrade coordination, backups, and operator procedures are missing.

## Required independent review

An independent reviewer should receive a pinned commit and reproducible test instructions, then deliver:

- A written threat model and attack-surface inventory.
- A line-by-line review of handshake, transcript construction, key derivation, record protection, and session lifecycle.
- A consensus review covering block validity, chainwork, tie-breaking, timestamps, issuance, and reorganization limits.
- An adversarial review of branch storage, synchronization, mempool reconciliation, and gossip loops.
- Fuzzing results and minimized reproductions for any failures.
- Interoperability results from a separately implemented peer.
- A prioritized findings report with severity, exploitability, and remediation guidance.

## Deployment gate

Do not expose the prototype to the public internet, do not use it to store or transfer real ALAP value, and do not call it production-ready until consensus is finalized, all critical findings are fixed, load and soak testing is complete, and independent reviewers sign off.
