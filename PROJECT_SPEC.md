# AHCHA-NETWORK — Project Specification

**Version:** 0.5 (working draft)  
**Status:** Prototype stage  
**Ecosystem:** AHCHA  
**Currency:** ALAP  
**Currency symbol:** Ⱥ

## 1. Purpose

AHCHA-NETWORK is an independent peer-to-peer digital currency network. ALAP (Ⱥ) is intended to be its native currency. It is not a token deployed on Bitcoin, Ethereum, or another existing blockchain.

This is an evolving project. A prototype is not a secure network, and no mainnet or usable currency is claimed to exist.

## 2. Initial parameters

| Parameter | Working value |
|---|---:|
| Maximum intended supply | 100,000,000 Ⱥ |
| Preliminary mining allocation | 80,000,000 Ⱥ |
| Preliminary distribution allocation | 20,000,000 Ⱥ |
| Target block interval | 60 seconds |

The allocation split is provisional. Issuance, reward schedule, vesting, treasury policy, and final supply enforcement remain undecided.

## 3. Consensus direction

Proof of Work (PoW) is the current direction for research, not a finalized consensus specification. The target block interval is 60 seconds.

The prototype currently uses SHA-256 and a leading-zero hexadecimal target solely to test block construction and chain validation. These are experimental scaffolding, not approved production consensus rules.

Current executable prototype rules:
- Every block uses the chain's configured fixed hexadecimal leading-zero difficulty (currently limited to 0–6 for the mining helper).
- Under this fixed target model, each non-genesis block contributes provisional work of `16 ** difficulty`; the chain manager selects the branch with greatest cumulative work and uses the lexicographically larger tip hash as a deterministic equal-work tie-break.
- A block timestamp must be a non-negative integer and strictly greater than the median timestamp of up to the 11 immediately preceding blocks (median-time-past). This is deterministic during historical replay and does not require local wall-clock agreement. Mining inputs also reject boolean/non-integer heights, difficulties, timestamps, and nonces, plus malformed previous hashes and block-data containers.
- The current rule does not yet reject timestamps too far in the future at network admission. That is a separate contextual policy still to be specified.
- Reward schedule and supply caps are configurable prototype parameters, not final ALAP monetary policy.

### Numeric-target PoW and difficulty-adjustment draft (not activated)

A separate deterministic design module has been added in `prototype/pow_consensus.py`, with shared JSON vectors in `consensus/pow_retarget_vectors.json` and tests in `prototype/test_pow_consensus.py`. This is a candidate design only. The existing `Block`, `Chain`, mining helper, and fork-choice code still use the legacy fixed leading-zero difficulty and have not been migrated.

Draft parameters and arithmetic:
- Interpret each SHA-256 block hash as an unsigned 256-bit big-endian integer. A proof is valid when `hash_integer <= target`; equality is valid.
- Encode target canonically as exactly 64 lowercase hexadecimal characters. The permitted numeric range is 1 through `2^256 - 1`.
- The configured network PoW limit is the maximum permitted target. A parent target above that limit is invalid.
- Target block spacing: 60 seconds. Retarget interval: 10 timestamp intervals, or 600 seconds.
- The first retarget applies to candidate height 11, using the timestamp difference between parent height 10 and ancestor height 0. Subsequent retargets apply at heights 21, 31, and so on. Other candidate heights inherit the parent's target unchanged.
- Actual elapsed time is clamped to 150 through 2,400 seconds (one quarter to four times the target timespan).
- At a retarget, compute `new_target = floor(parent_target * clamped_elapsed / 600)`, then clamp to the inclusive range [1, network_pow_limit]. All arithmetic is integer-only; division rounds down.
- Per-block work is `floor(2^256 / (target + 1))`. Chain selection must sum this work over non-genesis blocks, rather than using `16 ** difficulty`.
- Retarget calculation is based only on the candidate branch's validated parent history, never on local wall-clock time or another branch's timestamps.

The 10-block interval and 4x/¼x clamps are proposed engineering parameters, not user-approved permanent network constants. They need simulation against expected hashrate changes, timestamp manipulation, short-chain behavior, and multi-implementation test vectors. The shared vectors currently cover unchanged target, exact timespan, minimum clamp, and maximum clamp.

The new module is deliberately isolated. It is not yet connected to block serialization, block hashing, mining, chain validation, cumulative-work fork choice, persistence, or peer synchronization. Activating it requires a versioned block-header/consensus migration, a fixed genesis/network PoW limit, validation of every historical target transition, and a coordinated protocol activation rule. Legacy and numeric-target blocks must never be silently accepted as interchangeable.

A deterministic scenario model has been added in `prototype/pow_simulation.py` with tests in `prototype/test_pow_simulation.py`. It models expected block intervals under constant and changing hash rate, plus a simple uniform timestamp-bias diagnostic. It is not a mining benchmark or an attack simulation: it omits Poisson block-time variance, network propagation, miner strategy, and the interaction of manipulated timestamps with median-time-past. Results must not be treated as proof that the retarget rule is manipulation-resistant. The retarget helper also rejects history windows with duplicate, skipped, or out-of-order heights and rejects historical targets above the configured PoW limit. An additional deterministic stress model demonstrates that timestamps can remain strictly above the current median-time-past while advancing far into the future; with no upper-time constraint, the draft retarget can then ease the target by its maximum 4x at each retarget boundary. This is a demonstrated design weakness, not merely a theoretical concern. The current 10-interval / 4x-clamp draft must not be activated until a deterministic timestamp-manipulation mitigation is designed and tested. A local-clock future-time admission check alone is not a deterministic historical-consensus rule and must be specified separately from branch validation.

These rules are a research baseline only. They do not constitute finalized AHCHA consensus.

Before a public test network can be considered meaningful, the project must specify and review:
- PoW algorithm and security rationale.
- Deterministic difficulty adjustment, retarget interval, clamps, and integer arithmetic.
- Genesis parameters and network identity.
- Final block reward, issuance schedule, and the intended 80,000,000 Ⱥ mining allocation.
- Transaction fees and miner reward accounting.
- Block weight/size, future-time admission policy, and reorganization rules.
- Exact enforcement of the 100,000,000 Ⱥ cap.

## 4. Node architecture

The intended full node will independently validate transactions and blocks. Planned modules:

1. **Consensus:** block format, proof verification, chain selection, issuance rules.
2. **Ledger:** transaction format, signatures, inputs/outputs or account model, balances and supply accounting.
3. **Networking:** initial bounded message framing and envelope validation are implemented as a prototype; next review the draft payload schemas, then add cryptographically authenticated and encrypted connections, bounded persistent sessions, peer discovery, relay, synchronization, and connection-level rate limits.
4. **Storage:** durable block and state database, crash recovery, migrations.
5. **Wallet interface:** key generation, address encoding, signing, backup and recovery.

The prototype experiments with deterministic block hashing and chain-link validation. In legacy mode, its chain validator replays explicit generic issuance records and enforces a configured overall cap. In reward-schedule mode, generic issuance records are forbidden and blocks may contain at most one coinbase record. Each coinbase record contains the block height, a deterministic transaction ID, and one or more outputs to 32-byte Ed25519 public keys. During full chain replay, the validator checks the output total against the scheduled subsidy for that height, the remaining mining-allocation ceiling, and the overall supply cap. A block may omit its coinbase record and forfeit that height's subsidy. The cap is expressed in atomic units because ALAP decimal precision remains undecided. The experimental UTXO ledger has a separate coinbase transaction type that creates spendable outputs and rejects duplicate application. In reward-schedule mode, blocks can also carry serialized ordinary transactions. During full chain validation, the prototype parses each transaction, verifies Ed25519 ownership signatures, rejects missing or already-spent inputs and duplicate transaction IDs, applies transactions in block order, and derives fees from input totals minus output totals. Ordinary transactions must precede the block's single optional coinbase record. The coinbase may claim no more than that height's remaining scheduled subsidy plus fees derived from validated transactions. Fee value is accounted separately from newly issued subsidy, so fees do not increase the supply total or mining-allocation counter. `Chain.replay_state()` rebuilds the in-memory UTXO set by replaying the validated chain from genesis. Invalid block additions are rejected without remaining in the chain. The prototype now includes an append-only SQLite block store using WAL journaling and FULL synchronous mode, explicit schema version tracking with a narrow compatibility migration, atomic append transactions, stored block/link verification, SQLite integrity checks, and online database backups. Reopening reloads the chain and revalidates it; UTXO state is reconstructed from block history. These mechanisms improve the research prototype's durability but are not a complete production crash-recovery, backup-retention, migration, or operational strategy. Peer networking and final issuance parameters remain unimplemented. A separate experimental ledger uses a UTXO-style transaction structure, integer atomic-unit amounts, deterministic transaction IDs, and in-memory double-spend prevention. It verifies input ownership with Ed25519 signatures using the Python `cryptography` library. A separate experimental `SupplyTracker` helper remains a standalone accounting primitive. An experimental `MiningRewardSchedule` now models a parameterized integer block-subsidy curve: the subsidy is constant within each halving era, is reduced by integer right-shift arithmetic, and eventually reaches zero. A separate mining-allocation ceiling limits total subsidy claims. All parameters are supplied in atomic units; no initial reward, halving interval, decimal precision, or final 80,000,000 Ⱥ mining allocation has been hardcoded. The schedule helper is connected to the prototype block validator, which replays ordinary transactions, derives fees, validates coinbase claims, and reconstructs UTXO state as one deterministic in-memory state transition.

An experimental address codec encodes 32-byte Ed25519 public keys with a one-byte address version and a Bech32m checksum. The human-readable prefix (HRP) must be supplied by the caller; no mainnet or testnet prefix has been selected. Decoding can enforce an expected HRP and supported versions. This codec is not yet integrated into transaction serialization, node validation, or a wallet, and is not a finalized address standard.

An experimental monetary conversion module now converts human-readable decimal amounts to integer atomic units and back using Python `Decimal`, avoiding binary floating-point arithmetic. Decimal precision is an explicit parameter, not a hardcoded network constant. An eight-decimal example is included only as a demonstration; ALAP's final decimal places remain undecided and are not a consensus rule. The module rejects excess fractional precision, non-finite or non-positive input amounts, invalid precision, and invalid atomic-unit values.

The prototype now includes an initial peer-message framing module: a four-byte length prefix, bounded UTF-8 JSON body, strict versioned envelope, duplicate-key rejection, and socket-like send/receive helpers. The supported message vocabulary anticipates handshake, peer exchange, liveness checks, header/block requests, and block announcements. Initial hello payload validation now checks a caller-configured network identifier, genesis hash, software version, and supported capabilities. Per-message schemas also bound peer lists, ping/pong nonces, header locators, block requests, and block announcements. These checks validate message shape only; every block still requires full local consensus validation. This is compatibility checking, not cryptographic peer authentication. A minimal one-connection-at-a-time TCP hello transport now exists for local experiments. Its listener binds to loopback by default and checks the configured network identifier and genesis hash. It is unencrypted, has no cryptographic peer authentication or persistent session, and must not be exposed to public networks. Production peer discovery, authenticated transport, synchronization, and fork-choice logic remain unimplemented. The wire format is a working draft documented in NETWORK_PROTOCOL.md, not a finalized protocol. The prototype still does not define ALAP decimal places or provide a production crash-recovery and database migration framework. SQLite block storage, online backup, integrity checks, and ordinary transaction/fee/coinbase replay remain experimental and are not a finalized protocol. The UTXO choice, signature integration, address format, and amount scale remain research models, not finalized protocol decisions.

## 5. Wallet and identity direction (product-level, non-consensus)

The current product direction for an AHCHA-compatible wallet is:

- Product/ecosystem name: AHCHA; currency: ALAP (Ⱥ).
- Prefer integration with an established third-party wallet before committing to a separate AHCHA mobile application.
- Self-custody is required: private keys remain under the user's control and are never uploaded to an AHCHA server.
- The preferred user-facing login experience is phone number plus password, with device biometrics for convenient local unlocking. This is an application-account layer, not a blockchain authentication rule; a phone number or password must never authorize spending by itself.
- A human-readable username is the preferred payment identifier. It must resolve to a cryptographic destination address; it is not itself a private key or a replacement for an on-chain address.
- Recovery phrase length is user-selectable: 12 or 24 words, using a reviewed standard and secure local key derivation rather than a custom scheme.
- These are product requirements only. They do not define consensus, transaction encoding, address encoding, username registration, or a recovery protocol.

Wallet integration must wait until the node API, transaction format, address scheme, key derivation, and signing requirements are stable. If no suitable existing wallet can support the final protocol and key model, a dedicated AHCHA wallet may be considered later.

## 6. Security principles

- Use established cryptographic libraries; do not invent cryptographic primitives.
- Treat all peer and user input as untrusted.
- Keep private keys out of node logs, source control, and network messages.
- Require reproducible tests and independent review before any value-bearing deployment.
- Never describe the prototype as secure, decentralized, or production-ready.

## 7. Development roadmap

1. **Specification:** settle transaction model, addresses, monetary issuance, consensus, and network protocol.
2. **Core prototype:** block hashing, validation, deterministic serialization, and automated tests.
3. **Ledger prototype:** compare UTXO and account-based models; define addresses and decimal units; review key derivation and signature encoding; validate configured network addresses, continue fault-injection and crash-recovery testing, formalize database migrations and backup-retention policy, specify the peer handshake and payload schemas, and expand adversarial end-to-end ledger/reward/supply-cap tests.
4. **Local multi-node testnet:** implement authenticated peer communication, propagation, synchronization, and fork handling after the message payload schemas and chain-selection rules are reviewed.
5. **Public testnet:** adversarial testing, monitoring, and independent security review.
6. **Mainnet decision:** only after stable rules, audits, and operational readiness.
7. **Wallet integration:** first evaluate integration with established wallets after the node API, address format, and key-management design are stable; build a dedicated AHCHA wallet only if integration is impractical.

## 8. Explicitly unresolved decisions

- Final PoW algorithm and consensus parameters.
- Final initial subsidy, halving interval, full coinbase transaction format, reward eligibility rules, and mining allocation mechanics.
- Atomic-unit scale (decimal places) for ALAP; conversion helpers currently take precision as a parameter and do not select a protocol value.
- Distribution of the preliminary 20,000,000 Ⱥ allocation.
- Final transaction model and signature scheme (the current UTXO/Ed25519 implementation remains experimental).
- Final on-chain address standard and network HRP/prefix; the current Bech32m codec is experimental.
- Username-to-address resolution and registration rules.
- Final decision on the proposed 10-interval retarget window and ¼x–4x clamps after stochastic simulation, timestamp-manipulation analysis, and independent review.
- Node implementation language and supported platforms.
- Governance, upgrades, and launch procedures.

No unresolved choice should silently become a consensus rule merely because it appears in prototype code. Current transaction, ledger, issuance, address, and monetary code is experimental, uses in-memory state where applicable, and must not be used to store or transfer real value.


### Peer identity implementation note (working prototype)

The repository now contains Ed25519 peer identity and challenge-response primitives in `prototype/peer_auth.py`, with tests in `prototype/test_peer_auth.py`. Proofs are domain-separated and bind a fresh 256-bit challenge to the configured network ID, genesis hash, prover key, and verifier key. Independent challenges in both directions are required for mutual authentication. A bounded in-memory replay guard is provided. This does not yet integrate authentication into the TCP transport, establish encryption/session keys, define peer trust or admission, or make the network production-ready. The existing TCP hello transport remains unauthenticated and loopback-only. Public networking remains prohibited pending integration, adversarial testing, and independent review.


### Authenticated key agreement and encrypted-channel prototype

Added transport-agnostic primitives in `prototype/secure_transport.py`: fresh ephemeral X25519 keys, a canonical transcript binding network/genesis identity, both Ed25519 peer identities, both ephemeral keys and fresh nonces, Ed25519 transcript signatures from both sides, HKDF-SHA256 directional key derivation, and ordered ChaCha20-Poly1305 record protection. Tests are in `prototype/test_secure_transport.py`. These primitives are not yet integrated into the TCP transport. A trusted peer pinning/admission mechanism, complete network handshake state machine, bounded encrypted framing, timeout handling, rekeying, fuzzing, and independent security review remain required before any public-network deployment.

### Authenticated TCP session milestone (prototype integration)

A separate `prototype/secure_peer_transport.py` now implements a pinned, authenticated, encrypted TCP session prototype. The listener and initiator exchange bounded network/genesis hello frames, verify that the remote Ed25519 public key is present in a caller-supplied trusted pin set, sign and verify a canonical transcript, derive fresh directional keys using ephemeral X25519 and HKDF-SHA256, and protect ordered application records with ChaCha20-Poly1305. Handshake frames are capped at 4 KiB, application plaintext at 1 MiB, socket operations have configurable timeouts, and the listener backlog is bounded. `prototype/test_secure_peer_transport.py` covers two-node loopback exchange, pin rejection, network mismatch, record replay rejection, and size limits.

This is an initial transport integration, not a production P2P stack. Application bytes are not yet connected to the block/header protocol dispatcher; the listener currently accepts sessions sequentially; no key-update/rekey protocol, concurrent session manager, peer scoring, robust rate limiting, or production DoS protections exist. The previous plaintext `prototype/peer_transport.py` remains only as a local compatibility experiment and must not be exposed to untrusted networks. The new tests have been added to the repository CI suite, but their execution result must be confirmed from GitHub Actions before claiming they pass. No public-network deployment is approved.

### Encrypted application protocol milestone

`prototype/protocol_session.py` now carries the existing bounded versioned peer-message envelope inside authenticated encrypted TCP records. The initial dispatcher supports ping/pong, locator-based block-record retrieval, block retrieval by hash, and candidate block announcements. Downloaded blocks are appended only when they directly extend the local tip and a copied candidate chain passes the complete current `Chain.is_valid()` checks; invalid candidates leave the live chain unchanged. Tests cover encrypted request/response traffic, header lookup, block download, validated append, duplicate handling, and invalid/non-extending blocks.

This is linear-chain prototype synchronization, not production consensus networking. There is no fork choice or reorganization, competing-branch storage, transaction relay, peer discovery, concurrent session manager, or robust request lifecycle. Header responses currently contain full block records. CI execution must be confirmed separately; code presence alone is not a passing test result.

The application protocol now also includes an explicit `block_ack` response carrying the accepted block hash and either `accepted` or `duplicate` status. The locator responder honors the peer's locator order when selecting the common block. These additions remain prototype behavior and do not constitute fork choice or reorganization support.


### Current P2P development status (supersedes earlier prototype-stage notes)

The repository now contains the following additional prototype components:

- `prototype/chain_manager.py`: bounded storage for competing valid branches, full branch replay from configured genesis, cumulative-work fork choice under the current fixed-difficulty experiment, deterministic equal-work tie-break, and a local reorganization safety limit.
- `prototype/protocol_session.py`: locator-based automatic synchronization over encrypted sessions. The current wire format still sends complete block records in the `headers` response.
- `prototype/transaction_pool.py`: bounded in-memory UTXO mempool with signature/UTXO validation, pending-conflict detection, block-template selection, and chain-change reconciliation.
- `prototype/network.py`: bounded transaction relay and retrieval message schemas.
- `prototype/peer_session_manager.py`: bounded concurrent authenticated peer sessions with per-peer request-serving workers and orderly shutdown.

The current provisional fork-choice calculation is only suitable for the existing prototype's fixed leading-zero difficulty: each non-genesis block contributes `16 ** difficulty` work units. Equal work is resolved by lexicographically larger tip hash. This is not a final consensus rule. Dynamic difficulty, timestamp policy, block validity edge cases, network upgrades, and the monetary issuance schedule still need a formally reviewed protocol specification before any public testnet.

The peer manager currently serves inbound requests over multiple authenticated sessions. Autonomous peer discovery, reconnection/backoff, outbound request multiplexing, periodic heartbeat scheduling, peer scoring, comprehensive rate limiting, and multi-hop transaction gossip are still missing. The transaction pool is volatile and experimental, not durable storage or a finalized fee market. Transactions detached by a chain reorganization are revalidated against the new active chain and returned to the pending pool only if still valid.

CI recently ran the new synchronization and fork-choice tests successfully but reported one error in the transaction-pool test due to an incorrect test import. That import has been corrected in a subsequent commit; the corrected revision's CI run must be checked before claiming the full suite passes. A reproducible loopback encrypted-P2P load harness and CI smoke test now exist, but they do not constitute full capacity testing. Multi-machine sustained load testing, fuzzing, independent interoperability testing, and independent security review have not yet been completed. Public-network deployment and real-value use remain prohibited.


### MTP timestamp-drift stress analysis (draft, not an activation rule)

A deterministic stress model and shared vectors now exercise forward timestamp drift while every generated block remains strictly above the median timestamp of the previous up-to-11 blocks. The vectors cover timestamp advances of 60, 120, and 2,400 seconds per block over two retarget periods.

The result is important: Median Time Past is a lower-bound ordering rule, not a forward-time bound. A sequence can satisfy MTP and still move timestamps forward by a large fixed amount. Under the current raw parent-minus-anchor retarget formula, the 120-second scenario increases the target by 2x at each retarget, and the 2,400-second scenario reaches the maximum 4x adjustment at each retarget. This is a deterministic synthetic demonstration of a consensus-design weakness, not an end-to-end mined-chain exploit.

The new vectors are stored in `consensus/pow_timestamp_attack_vectors.json` and consumed by `prototype/test_pow_simulation.py`. They are analysis fixtures only. They do not add a timestamp upper bound, change the block validator, or activate numeric-target PoW.

Do not assume that replacing raw endpoint timestamps with median timestamps automatically solves the problem: a steadily advancing sequence can also move rolling medians forward. Any candidate mitigation must be simulated over multiple retarget windows and checked against honest long block gaps, clock skew, reorganization behavior, and deterministic validation across independent nodes. A local-clock future-time admission limit may be useful as a separate relay policy, but it must not be confused with a deterministic historical consensus rule.

The 10-block window and ¼x–4x clamp remain provisional. No numeric-target PoW or retarget rule is activated in the live block format. Next work is to compare candidate timestamp policies against both adversarial drift and honest stochastic block-time distributions, then publish exact cross-implementation vectors before any consensus integration.


### Timestamp-policy comparison experiment (analysis-only)

Two candidate mitigations were evaluated in isolated deterministic models and shared fixtures in `consensus/pow_timestamp_policy_vectors.json`.

1. **Retarget using MTP endpoints.** After the bootstrap retarget, calculate elapsed time as MTP(parent) minus MTP(anchor), where each MTP is the median of up to 11 timestamps ending at that height. This smooths individual timestamp outliers but does not stop a steadily advancing timestamp sequence. With a synthetic 120-second timestamp step per block, the target still doubles at every retarget. A 2,400-second step still reaches the 4x clamp at each retarget. The bootstrap interval also needs special handling because a complete earlier MTP window does not exist at genesis. This candidate is not sufficient by itself.

2. **A strict per-block upper bound relative to prior MTP.** A diagnostic model limited each new timestamp to at most 120 seconds above prior MTP. This constrains forward timestamp movement, but it can reject a legitimate block timestamp after a long period with no block. The shared example has 11 prior timestamps spaced 60 seconds apart and a candidate timestamp 3,600 seconds after genesis; it exceeds MTP + 120 seconds. Such a consensus rule could make a valid long-gap block invalid and distort real elapsed-time measurement. It is not acceptable as a default solution without a carefully justified protocol design.

The comparison tests verify the exact integer target outputs and timestamp sequences from the shared JSON vectors. These are deterministic policy-analysis models, not a mined-chain exploit demonstration, stochastic miner model, or activated consensus behavior.

**Current conclusion:** neither MTP-endpoint retargeting alone nor a tight MTP-relative per-block timestamp cap is approved. The problem is fundamental: historical consensus has no trusted wall clock, so it cannot perfectly distinguish a miner's timestamp manipulation from a genuinely long interval between blocks. A local-clock future-time rule can be a separate relay/admission policy, but it is not a substitute for deterministic historical validation. Further work must evaluate robust interval estimation, bounded retarget influence, and honest long-gap/hash-rate-drop behavior together. No timestamp policy or numeric-target PoW is activated in the live block format.

### Retarget window and hashrate-shock experiment (analysis-only)

Added `prototype/pow_retarget_experiments.py` and shared deterministic fixtures in `consensus/pow_retarget_experiment_vectors.json`. The model compares 10-, 20-, and 40-block windows over common observation horizons, abrupt 2x hashrate drops and increases (represented by explicit deterministic block intervals), a 3,600-second single gap, and a separate per-period target-movement cap. All calculations use integer arithmetic and floor division.

The experiment separates two controls: (1) elapsed-time clamp relative to the window target timespan, and (2) maximum target movement relative to the parent target. The fixture set uses a provisional 4x elapsed clamp and a 2x per-period target movement cap. A 20-block window responds more slowly than a 10-block window; this reduces sensitivity to one short noisy interval but delays recovery after a hashrate shock. A long gap is not rejected: elapsed time is bounded by the clamp and target movement cap. This avoids the known failure mode of an MTP-relative per-block timestamp ceiling rejecting an otherwise plausible long-gap block, but it does not solve timestamp manipulation.

These are deterministic timing scenarios, not stochastic mining distributions, a live-network exploit test, or a final consensus recommendation. Explicit interval sequences isolate retarget arithmetic and do not model propagation, miner strategy, or real hash variance. The 10/20-block windows and 2x movement cap remain candidates for further testing. No parameter is activated in the block format.

### Seeded stochastic PoW timing experiment (analysis-only)

Added `prototype/pow_stochastic_simulation.py` and `prototype/test_pow_stochastic_simulation.py`. The simulator samples block arrivals from an exponential distribution using a seeded Python pseudo-random generator, supports piecewise-constant hash-rate changes, and compares 10-, 20-, and 40-block retarget windows. It reports mean, median, 90th-percentile, maximum observed interval, total elapsed time, and final target. Integer timestamps are rounded upward to whole seconds.

The model is reproducible for a fixed seed and Python runtime, but it uses floating-point exponential sampling and Python's PRNG. It is strictly an analysis tool, not a consensus implementation or cross-language test-vector source. Consensus must remain integer-only and deterministic. The stochastic tests check repeatability, broad long-run timing behavior, hash-rate shock scenarios, window execution, and the long-gap tail; they do not establish security or optimal parameter selection.

The next analysis step is to run larger seed sweeps and compare distributions across windows and shock timings, then separately develop integer-only, cross-implementation consensus vectors for whichever retarget rule survives review. No numeric-target PoW or retarget rule is activated in the live block format.


### Paired multi-seed stochastic PoW sweep (analysis-only)

Added `prototype/pow_stochastic_sweep.py` with paired-seed comparisons across 10-, 20-, and 40-block retarget windows. The default scenario set includes steady hashrate, a 50% hashrate drop, a 2x increase, and a 90% drop followed by recovery. Each window and scenario is run against the same explicit seed set. Results report pooled mean, mean of per-run means, nearest-rank median/P90/P99 and maximum block interval, plus final-target distribution summaries. Tests are in `prototype/test_pow_stochastic_sweep.py`.

The sweep is reproducible for the same Python runtime and implementation, but its exponential sampling uses floating point and Python's PRNG. It is statistical analysis, not a consensus test-vector format. Seed pairing improves the fairness of relative comparisons but does not eliminate sampling noise or establish a secure/optimal retarget policy. A full reference sweep and its recorded output must be reviewed before selecting a window or activating numeric-target PoW.


#### Reference sweep results (12 paired seeds; analysis only)

The CI reference sweep used seeds 20261201–20261212, 1,000 blocks per run, and the four default hashrate scenarios. This produced 12,000 sampled block intervals per scenario/window and 144,000 sampled intervals overall. The complete machine-readable report is emitted in the GitHub Actions test log for commit `f51e0b903e8e60422f04430d02545530270a9603`.

| Window | Steady mean | 50% drop mean | 2x increase mean | 90% drop then recovery mean | Recovery scenario P99 |
|---:|---:|---:|---:|---:|---:|
| 10 | 64.92 s | 65.71 s | 64.50 s | 73.28 s | 500 s |
| 20 | 62.61 s | 64.02 s | 61.82 s | 78.28 s | 670 s |
| 40 | 61.18 s | 63.99 s | 59.79 s | 94.01 s | 1,045 s |

The observed maximum interval in the 90%-drop/recovery scenario was 2,822 s, 3,665 s, and 4,021 s for the 10-, 20-, and 40-block windows respectively. In this sample, the 40-block window had the smoothest steady-state average but the slowest response to a severe shock followed by recovery. The 10-block window recovered more quickly in that scenario, with higher variability. These observations are specific to the selected seeds, run length, initial target, and simplified piecewise-constant hashrate model; they do not prove that any window is optimal.

Both repository CI workflows completed successfully for the reference-sweep commit. The prototype test workflow reported 222 tests passing. No consensus parameter is approved by this experiment, and numeric-target PoW remains inactive.


### Adversarial timestamp-manipulation analysis (analysis-only)

Added `prototype/pow_timestamp_attack_analysis.py` and tests in `prototype/test_pow_timestamp_attack_analysis.py`. The model separates actual elapsed block-arrival time from the timestamp selected for a candidate block, applies the existing strict MTP lower-bound check, and feeds attacker-selected timestamps into the experimental raw-endpoint retarget calculation. It exercises gradual forward drift, a single forward jump, alternating positive/negative timestamp offsets, and sustained forward bias intended to increase the target (make mining easier).

The model also estimates the expected interval for honest miners from the adjusted target and an explicitly assumed honest share of total hash rate (default 70%). This is a first-order expected-work-rate calculation, not a network-level mining simulation: it does not model competing forks, attacker block-production probability, propagation delay, local-clock relay policy, or stochastic block discovery conditional on miner ownership. Its honest-miner impact figures must not be interpreted as measured real-world delays.

The strict MTP lower bound does not prevent forward timestamp manipulation. A forward-biased sequence can satisfy MTP and increase the target at subsequent retarget boundaries. A one-off timestamp jump influences the retarget window containing that timestamp and is reflected only when that window is evaluated; the attack's effect is therefore delayed to the corresponding boundary. Alternating offsets are constrained by MTP, which can clip backward proposals and produce a non-symmetric timestamp sequence.

**Security conclusion:** raw endpoint timestamps remain unsuitable as the sole elapsed-time source for difficulty adjustment. The 2x per-period target movement cap limits the speed of damage but does not remove the incentive or cumulative effect of repeated manipulation. MTP alone is insufficient. A strict MTP-relative upper timestamp cap risks rejecting honest long-gap blocks, so it is not approved. Before selecting a consensus rule, compare robust multi-block estimators and bounded influence functions against both attacker-controlled timestamp schedules and honest stochastic long gaps. Keep local future-time relay limits separate from deterministic historical consensus. No timestamp mitigation or numeric-target PoW is activated.


### Robust multi-block elapsed-time estimator study (analysis-only)

Added `prototype/pow_robust_time.py`, tests in `prototype/test_pow_robust_time.py`, and cross-implementation fixtures in `consensus/pow_robust_time_vectors.json`. The comparison evaluates four estimators over signed adjacent timestamp differences: (1) raw endpoint sum, (2) median adjacent interval scaled by the window length, (3) a one-low/one-high trimmed mean, and (4) median-absolute-deviation (MAD) winsorization with a 3*MAD bound. All outputs use integer seconds and floor division.

A single interior timestamp edit changes two adjacent differences in opposite directions. The raw sum telescopes to the endpoint difference, so an interior edit cancels exactly; the median and robust estimators also suppress the included one-block impulse fixture. This does not protect against manipulation of the window endpoints or sustained coordinated timestamp bias. A persistent +30-second-per-block bias changes every observation and all four estimators report the biased 900-second window rather than 600 seconds. Robust statistics cannot manufacture a trusted clock from attacker-controlled historical timestamps.

The honest long-gap fixtures expose a deliberate trade-off. A single 3,600-second interval is retained by raw endpoint sum (4,140 seconds total), while median, trimmed mean, and MAD-winsorized estimates return 600 seconds. This prevents one outlier from dominating adjustment, but also suppresses a genuine isolated delay and therefore delays difficulty easing after a real hash-rate collapse. Two long gaps in one window are likewise suppressed by the robust candidates in the supplied fixture. These are estimator properties, not evidence that ignoring real delays is acceptable.

**Current conclusion:** no estimator is approved for consensus. A robust estimator can limit the influence of a small number of anomalous intervals, but cannot defeat a sustained bias affecting a sufficient fraction of the window. The protocol must explicitly choose the tolerated adversarial block share, acceptable recovery delay after honest hash-rate loss, and behavior for multiple genuine long gaps. Future-time relay policy remains separate from historical consensus. The new JSON file is intended as an exact cross-implementation arithmetic contract for these estimator definitions only; it does not define a target retarget rule or activate numeric-target PoW.


### Mixed honest/adversarial timestamp and hash-rate experiments (analysis-only)

Added `prototype/pow_mixed_timestamp_experiment.py`, tests, and `consensus/pow_mixed_timestamp_experiment_vectors.json`. The simulation samples block producers independently according to attacker hash share (10%, 30%, or 50%), generates inter-arrival times from an exponential distribution, and distinguishes simulated wall-clock arrival time from the timestamp placed in a block. Honest producers use arrival time subject to MTP. Adversarial producers may add a configurable forward bias, but must also satisfy MTP. The model records actual-time intervals, timestamp lead, MTP validity, and candidate target trajectories under four elapsed-time estimators.

The reference configuration uses seed 20261212, 500 blocks, 300 seconds of forward bias per attacker-produced block, a 10-interval window, and 60-second target spacing. A separate 800-block scenario applies a 50% total hash-rate drop at height 201. The recovery metric measures blocks from the drop until a candidate target is within 20% of the ideal 2x target; it is a diagnostic, not a claim about wall-clock convergence.

Limitations: producer assignment is Bernoulli rather than derived from actual PoW races; no propagation delay, selfish mining, withholding, fork races, or difficulty-dependent mining race is modelled. Honest timestamps are idealized as local simulated arrival time. Attackers have a fixed additive forward-bias budget per block, not an optimized strategy. These experiments therefore compare estimator behavior under a transparent model and are not a security proof.

No estimator is approved and no retarget or timestamp policy is activated. Results must be interpreted alongside the honest long-gap experiments: suppressing timestamp outliers can also delay difficulty recovery after genuine hash-rate loss.


### Optimized adversarial timestamp strategy sweep (analysis-only)

Added `prototype/pow_adversarial_timestamp_sweep.py`, its tests, and `consensus/pow_adversarial_timestamp_sweep_vectors.json`. This model adds hash-rate feedback: expected block interval is proportional to `base_target / current_target` and inversely proportional to relative network hash rate. A 50% hash-rate drop begins at height 201. Retarget candidates are `window+1`, `2*window+1`, etc.; elapsed-time and per-period target movement remain clamped to the earlier experimental values.

The experiment compares:
- attacker shares of 10%, 30%, and 50%;
- windows of 10, 20, and 40 blocks;
- `mtp_floor` (choose MTP+1), `max_forward` (choose the maximum allowed forward proposal), and `greedy_estimator` (search the permitted candidate timestamps to maximize the selected estimator over the partial current window);
- all four elapsed-time estimators.

The reference sweep is configured for 250 paired random seeds per configuration, 160 blocks per run, a 50% hash-rate drop beginning at height 81, and a 600-second per-attacker-block forward proposal budget. It includes 0% attacker share as the honest control (one strategy only), plus attacker shares 10%, 30%, and 50%. The greedy search evaluates the exact lower/actual/upper candidates plus a 60-second grid. Metrics include MTP validity, timestamp lead, final target multiplier, whole-post-drop and final-20-block intervals, and median/P90 recovery delay. Recovery is now defined conservatively: the target must remain within a +/-20% band around twice the base target for a full retarget window; the reported delay ends only after that confirmation. This avoids counting a brief threshold crossing followed by renewed instability as recovery.

Important interpretation:
- MTP has no upper timestamp bound. Therefore an attacker-controlled endpoint under the raw endpoint estimator has no finite maximum influence unless some separate upper-time rule exists. The 600-second budget is an experimental constraint, not a currently adopted AHCHA consensus rule.
- The greedy strategy is a bounded, per-block heuristic over a discrete candidate grid, not a globally optimal multi-block attack. It optimizes the selected estimator on the partial current window and does not solve a full-horizon adversarial control problem.
- Producer selection is Bernoulli by hash share and block arrivals are exponential with target/hash-rate feedback. Propagation delay, withheld blocks, selfish mining, fork races, and real hardware mining are not modelled.
- The model is intended to compare trade-offs and identify failure modes. It is not a security proof and does not approve any estimator or activate numeric-target PoW.

No timestamp, retarget, or numeric-target policy is activated by these experiments.


### Bounded-influence timestamp estimator candidate (analysis-only; not approved)

Added `prototype/pow_bounded_influence.py`, `prototype/test_pow_bounded_influence.py`, and shared arithmetic fixtures in `consensus/pow_bounded_influence_vectors.json`.

Candidate rules for a 60-second target spacing:
- For each adjacent signed timestamp difference, use a per-block contribution in [15, 240] seconds (¼x to 4x target spacing).
- Sum those contributions over the retarget window.
- Bound the complete window contribution to [0.5x, 2x] its nominal timespan.
- Use integer seconds and floor division.
- Do not reject a block merely because its timestamp represents a very long gap. This estimator changes only the time contribution used by retargeting; block timestamp validity remains a separate rule.
- Discard excess beyond the window maximum. There is no carryover reservoir.

The candidate directly bounds the influence of any one interval and the total timestamp contribution of one retarget window. Example with ten intervals: one 3,600-second gap plus nine 60-second intervals contributes 780 seconds rather than 4,140; a 50/50 mix of MTP-floor-like 1-second intervals and honest 60-second intervals contributes 375 seconds; ten 120-second intervals reach the 1,200-second window ceiling.

**Critical limitations and unresolved trade-off:**
- These are per-window bounds, not a global lifetime bound. A 50% attacker can repeat a directional bias in successive windows and compound target changes. Existing per-period target movement limits slow this but do not eliminate cumulative manipulation.
- Discarding excess means a genuine long outage is accepted as a block-history event but is not fully credited to difficulty adjustment. This may delay difficulty easing after an honest hash-rate collapse.
- A hard upper timestamp validity ceiling is not introduced. However, bounding retarget influence is not the same as preserving all elapsed wall-clock time.
- Timestamp-only consensus cannot distinguish an honest long delay from a coordinated timestamp shift when both produce the same timestamp history. A strict global cap on cumulative timestamp influence would also cap the protocol's ability to adapt indefinitely to genuine sustained hash-rate changes. Any stronger guarantee therefore needs an explicit trust/adversary assumption or a separate source of time information.

The candidate is a first bounded-influence baseline for further adversarial and honest-recovery experiments. It is not wired into `pow_consensus.py`, block validation, mining, fork choice, or network activation. No consensus parameter is approved by this experiment.


### Bounded-influence stochastic adversarial and recovery sweep (analysis-only)

Added `prototype/pow_bounded_influence_sweep.py`, its tests, and the shared experiment contract `consensus/pow_bounded_influence_sweep_vectors.json`. The sweep compares the bounded-influence candidate against the four earlier elapsed estimators under the same simulated mining and retarget model.

Reference design:
- 250 paired deterministic seeds (20261201–20261450), 160 blocks per run.
- Attacker block shares: 0%, 10%, 30%, and 50%.
- Retarget windows: 10, 20, and 40 blocks.
- Attacker timestamp strategies: MTP-floor under-reporting (MTP+1), repeated +120-second forward bias, and repeated +600-second forward bias.
- Estimators: raw endpoint sum, median-rate scaled, trimmed mean scaled, MAD-winsorized sum, and bounded influence.
- Total: 150 configurations and 37,500 runs.
- Network hash rate falls by 50% at height 81 and remains at that level.
- Block arrival times are sampled exponentially with expected interval proportional to base target/current target and inversely proportional to relative network hash rate.
- Recovery requires the target to remain within +/-20% of the ideal 2x target for a complete retarget window. The sweep reports stable recovery count and median/P90 delay in blocks and simulated seconds, plus actual post-drop block intervals and final target multiplier.

Interpretation requirements:
- The MTP-floor strategy tests repeated downward timestamp pressure while satisfying the MTP lower-bound rule.
- The +120-second and +600-second strategies test repeated forward timestamp bias. Those budgets are model assumptions, not consensus timestamp ceilings.
- The 0% attacker configuration is the honest control. All strategies use paired seeds to make comparisons less sensitive to random-sequence differences.
- The model uses Bernoulli producer assignment by attacker share and exponential block arrivals. It does not simulate real PoW races, network propagation, withholding, selfish mining, fork races, or real hardware.
- The sweep is designed to expose trade-offs between timestamp manipulation and honest recovery after hash-rate loss. It is not a security proof, and its results must not be interpreted as proving safety at 50% adversarial hash share.

No estimator is approved and no timestamp or numeric-target PoW rule is activated by this experiment.


### First bounded-influence sweep findings and recovery-metric correction (2026-12-12)

The first completed 37,500-run sweep (250 paired seeds, 150 configurations) passed all 250 tests, but it falsified the assumption that per-block and per-window clipping prevents cumulative manipulation.

Selected medians for the bounded-influence candidate after a 50% network hash-rate drop:
- Honest control, windows 10/20/40: final target multipliers 1.895x / 2.013x / 1.701x; final-20 actual block intervals 61.3s / 59.2s / 72.6s.
- 50% MTP-floor timestamp under-reporting, windows 10/20/40: final target multipliers 6.354x / 4.669x / 2.404x; final-20 actual block intervals 19.3s / 24.7s / 49.5s.
- 50% repeated +120s forward bias, windows 10/20/40: final target multipliers 3.356x / 3.125x / 2.253x.
- 50% repeated +600s forward bias, windows 10/20/40: final target multipliers 6.507x / 5.526x / 2.971x.

These are model medians, not predictions of a live network. They demonstrate that clipping each interval and each window does not prevent repeated directional pressure from compounding across retarget periods. The bounded candidate is therefore **not acceptable as a consensus solution in its current form**.

The first sweep's recovery metric only required one complete retarget window inside the target tolerance band. This can count a transient recovery even if subsequent attacks push the target out of range again. The simulator now reports two separate metrics:
- transient recovery: one complete retarget window within +/-20% of the ideal 2x target;
- persistent recovery: the target enters that band and remains there through the final simulated block, with at least one full retarget window of confirmation.

Future conclusions about successful recovery must use persistent recovery and final-target-in-band counts, not the transient metric alone. A new CI sweep is running with this stricter measurement.

The current candidate remains analysis-only and must not be activated. The fundamental limitation remains: with timestamp-only inputs, coordinated timestamp shifts and genuine elapsed-time changes can be observationally indistinguishable. No purely local clipping rule can promise both unlimited honest long-gap adaptation and a global bound on adversarial cumulative influence without additional assumptions or an independent time source.


### Target movement-cap sensitivity experiment (analysis-only)

The first sweep showed cumulative target drift despite per-window timestamp clipping. To measure whether a slower per-retarget target movement cap changes this trade-off, the simulator now supports configurable caps of 125%, 150%, and 200% of the parent target.

A separate paired sweep compares:
- 250 seeds per configuration;
- 160 blocks per run and a 50% hash-rate drop at height 81;
- 0% attacker share as honest control and 50% attacker share;
- retarget windows of 10, 20, and 40 blocks;
- honest timestamps, MTP-floor under-reporting, repeated +120-second forward bias, and repeated +600-second forward bias;
- persistent recovery through the end of the simulated chain, final target multiplier, and final-20 actual block interval.

This is a parameter sensitivity experiment only. A lower per-period movement cap can slow both attacker-driven drift and legitimate adaptation. It cannot by itself establish a global cumulative bound because repeated adjustments can still compound over enough windows. No cap value is approved.


### Persistent-recovery results from corrected sweep (2026-12-12)

The corrected 37,500-run sweep completed successfully in CI. The full prototype test suite passed (250 tests). Persistent recovery is stricter than transient recovery: after entering the +/-20% target band, the target must stay there through the end of the 160-block run, with a full retarget window of confirmation.

For the bounded-influence estimator at 50% attacker share, selected persistent-recovery counts out of 250 runs were:
- MTP-floor under-reporting: 3/250, 3/250, and 121/250 for windows 10, 20, and 40.
- Repeated +120-second forward bias: 26/250, 14/250, and 182/250.
- Repeated +600-second forward bias: 0/250, 0/250, and 11/250.

For the honest 0% attacker control, persistent recovery counts were 135/250, 178/250, and 164/250 for windows 10, 20, and 40.

These results confirm that the earlier transient-recovery counts overstated robust recovery under ongoing timestamp manipulation. The 40-block window is less affected in some scenarios but reacts more slowly and is not uniformly safe. No window or estimator is approved.


### Movement-cap sensitivity results (2026-12-12)

The 9,000-run movement-cap sweep completed in CI successfully. Its machine-readable results are stored in consensus/pow_bounded_influence_movement_cap_results.json.

Key findings:
- A 125% per-retarget cap with a 40-block window gives high persistent-recovery counts under the three 50% attacker strategies (231/250 MTP-floor, 217/250 +120s, 248/250 +600s), and final target medians near 1.8x–1.95x. However, the honest 0% control with the same 40-block window and 125% cap persistently recovered in only 1/250 runs; its median final target was 1.24x and final-20 interval 94.75s. This is an unacceptable honest-recovery trade-off.
- At 125% with 10- or 20-block windows, honest persistent recovery is much better (170/250 and 186/250), but 50% attacks remain damaging. For example, at window 10, MTP-floor and +600s attacks persistently recovered in only 2/250 and 0/250 runs, with final target medians 5.13x and 5.72x.
- Raising the cap to 150% or 200% did not resolve the conflict. Under 50% +600s forward bias, persistent recovery remained 0/250 for windows 10 and 20 at both caps.
- Therefore, simply lowering the per-retarget movement cap trades attacker resistance against honest adaptation; it does not yield a satisfactory universal setting across windows and scenarios.

The current bounded-influence estimator and the tested movement-cap variants are rejected as consensus candidates for now. A further design must address the information limit rather than only tuning clipping constants. With timestamp-only deterministic inputs, the protocol cannot always distinguish a genuine long block delay from a coordinated timestamp pattern. Any claimed global bound on attacker influence must state the assumed adversarial hash share and the cost imposed on honest long-gap/hash-rate recovery, or introduce a separately verifiable source of elapsed time. No consensus activation is permitted.
