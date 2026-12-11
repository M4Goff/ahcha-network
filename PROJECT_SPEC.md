# AHCHA-NETWORK — Project Specification

**Version:** 0.1 (working draft)  
**Status:** Pre-development specification  
**Ecosystem:** AHCHA  
**Currency:** ALAP  
**Currency symbol:** Ⱥ

## 1. Project purpose

AHCHA-NETWORK is an independent, peer-to-peer digital currency network. ALAP (Ⱥ) is the native currency of the network. The project is intended to be open source and independently verifiable: network participants validate transactions and blocks according to public protocol rules rather than relying on a central issuer.

This document is a working specification, not a claim that a functioning blockchain or secure monetary system already exists.

## 2. Core principles

- Independent protocol and codebase; not a Bitcoin-based token or a token issued on another blockchain.
- Peer-to-peer operation with no single server required for consensus.
- Publicly documented rules and open-source implementation.
- Independent validation of transactions and the blockchain history by full nodes.
- Security and correctness take priority over launching quickly.
- Testnet and security testing must precede any mainnet launch.

## 3. Currency parameters

| Parameter | Initial decision |
|---|---|
| Ecosystem name | AHCHA |
| Network / repository | AHCHA-NETWORK |
| Currency name | ALAP |
| Currency symbol | Ⱥ |
| Maximum supply | 100,000,000 Ⱥ |
| Preliminary mining allocation | 80,000,000 Ⱥ |
| Preliminary distribution allocation | 20,000,000 Ⱥ |
| Target block interval | 60 seconds |

The 80,000,000 / 20,000,000 split is preliminary. The distribution allocation, vesting, treasury rules (if any), and exact issuance schedule have not yet been defined. No allocation should be treated as spendable or issued until the protocol rules are specified and implemented.

## 4. Consensus and block production

Proof of Work (PoW) is the preliminary consensus direction, not a finalized choice. The intended design should allow independent participants to contribute mining work and should adjust mining difficulty to keep block production near the target interval of 60 seconds.

The following decisions remain open and must be resolved before implementation is considered production-ready:

- Proof-of-Work hash algorithm and its security rationale.
- Initial block reward and reward schedule.
- Whether and how transaction fees are used.
- Difficulty adjustment algorithm and adjustment limits.
- Block size / weight limits and transaction selection rules.
- Handling of chain reorganizations and competing blocks.
- Exact rules for the 100,000,000 Ⱥ supply cap and final issuance.

No specific mining algorithm, reward amount, or difficulty formula is assumed by this draft.

## 5. Network and node roles

The planned network is peer-to-peer. Full nodes should independently verify blocks, transactions, and consensus rules. The network must not depend on a single operator to approve ordinary transactions.

Protocol work still required:

- Peer discovery and connection management.
- Message format and protocol versioning.
- Transaction relay and validation.
- Block relay and validation.
- Persistent blockchain storage and recovery.
- Protection against spam, denial of service, and malformed messages.

## 6. Wallet direction

An Android wallet is a planned user-facing component. Wallet development should follow the definition and testing of transaction formats, address encoding, key management, and node interfaces.

The wallet must protect private keys and clearly distinguish confirmed, pending, and failed transactions. The final custody model and recovery approach remain to be specified.

## 7. Development phases

1. **Specification:** finalize monetary rules, consensus, transaction format, address format, and network protocol.
2. **Prototype:** implement core data structures, cryptographic primitives, transaction validation, and block validation.
3. **Local test network:** run multiple nodes and test block production, propagation, and synchronization.
4. **Public testnet:** test mining, transactions, difficulty adjustment, node reliability, and attack resistance.
5. **Security review:** independent review, testing, and correction of vulnerabilities.
6. **Mainnet decision:** launch only after protocol rules are stable, tested, documented, and independently reviewed.
7. **Android wallet:** build and release against a stable, documented network interface.

## 8. Security requirements

- Use established, reviewed cryptographic libraries rather than inventing cryptographic primitives.
- Validate all network input as untrusted.
- Enforce consensus rules identically across nodes.
- Protect private keys; never transmit or commit secret keys.
- Add automated tests for transaction validation, block validation, supply limits, and consensus edge cases.
- Do not describe the network as secure, decentralized, or production-ready until those properties have been tested.

## 9. Open decisions

The following are intentionally unresolved:

- Final consensus mechanism and PoW algorithm.
- Block reward, issuance curve, and fee policy.
- Exact treatment of the preliminary 20,000,000 Ⱥ distribution allocation.
- Difficulty adjustment formula.
- Address format and transaction serialization.
- Node software language and supported platforms.
- Governance and protocol upgrade process.
- Legal, operational, and launch arrangements.

These decisions must be documented before they are encoded into consensus-critical software.

## 10. Current repository status

At the time this draft is added, the repository contains a short README. This file records the current project direction and unresolved decisions. It does not yet contain a working node, miner, wallet, or deployed network.
