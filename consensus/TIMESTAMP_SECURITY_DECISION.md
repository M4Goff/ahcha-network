# AHCHA timestamp and difficulty-adjustment security decision

**Status:** Design decision record; no consensus activation  
**Date:** 2026-12-12  
**Scope:** Numeric-target PoW retargeting and timestamp manipulation

## 1. Decision

The bounded-influence estimator and the tested 125%, 150%, and 200% per-retarget movement-cap variants are not approved for consensus.

The experiments show that:
- Per-block clipping and per-window clipping do not prevent repeated timestamp bias from compounding across retarget periods.
- Reducing the target movement cap slows manipulation, but can also prevent honest difficulty recovery after a genuine hash-rate collapse or long outage.
- A single parameter set did not provide both reliable honest recovery and robust resistance across the tested windows and timestamp strategies.

No timestamp estimator, retarget window, or movement cap is selected by this record.

## 2. Fundamental information limit

A deterministic node validates only the data committed to the chain. If two different real-world histories produce the same ordered block timestamps and headers, a node replaying those headers cannot distinguish them.

In particular, timestamp-only consensus cannot always tell apart:
- a genuine long delay caused by low hash rate or an outage; and
- a coordinated timestamp pattern that claims a similar elapsed time.

A per-block or per-window bound limits how much one observation can contribute, but does not create information about actual elapsed wall-clock time. A global cumulative influence cap would also limit the protocol's ability to adapt to arbitrarily long genuine changes. Therefore, a strict guarantee of both unlimited honest long-gap adaptation and a global bound on timestamp manipulation cannot be obtained from timestamp history alone without additional assumptions or another verifiable time source.

## 3. PoW threat-model boundary

The standard longest/heaviest-chain security model relies on the honest side controlling a strict majority of effective hash power. An attacker at 50% is at the boundary where the usual honest-majority guarantees no longer apply. Testing 50% remains useful as a stress test, but AHCHA must not promise timestamp-attack resistance or guaranteed liveness at that boundary.

The protocol must state an explicit adversarial hash-share assumption before choosing a retarget estimator. Results at 10%, 30%, and 50% must be reported separately; a successful 10% test does not establish safety at 30% or 50%.

## 4. Design paths to evaluate

### Path A: Timestamp-only retarget under an explicit honest-majority assumption

Continue with deterministic timestamps, MTP, bounded estimator influence, and conservative target movement. Specify:
- the maximum adversarial hash share the design is intended to tolerate;
- maximum acceptable target drift under sustained directional bias;
- maximum acceptable honest recovery delay after 50% and 90% hash-rate drops;
- how multiple genuine long gaps are treated;
- separate local future-time relay policy versus historical consensus validity.

This path can limit attack speed, but cannot promise a global bound against a sustained attacker who violates the stated hash-share assumption.

### Path B: Independently verifiable elapsed-time evidence

Evaluate a time source that is not solely chosen by block producers:
- threshold-signed time attestations from a distributed committee (adds committee trust, availability, and collusion assumptions);
- externally anchored time proofs (adds dependency on the external network and its finality);
- verifiable delay functions (adds assumptions about sequential computation, hardware calibration, and implementation; a VDF is not automatically a proof of civil wall-clock time).

Each option needs a separate threat model and failure analysis. Do not silently add a centralized time authority to a permissionless network.

### Path C: Slow retarget with bounded per-period movement

Use only as a liveness/security trade-off experiment. A lower movement cap reduces the speed of both honest adaptation and adversarial drift. It is not a complete timestamp manipulation defense and must be measured across many consecutive retarget periods, not one window.

## 5. Required next experiments

Before a candidate can be reconsidered:
1. Extend simulations to longer chains and more retarget periods to measure cumulative drift.
2. Test sustained 10%, 30%, and 50% attacker shares separately, including MTP-floor and sequential forward-bias strategies.
3. Include multiple consecutive genuine long gaps and 50%/90% hash-rate drops and recoveries.
4. Compare transient recovery with persistent recovery through the end of each run.
5. Quantify the trade-off for every proposed movement cap and window.
6. If pursuing an external time source, prototype its message format, verification, quorum/failure rules, and attack model before wiring it into block consensus.
7. Produce shared deterministic test vectors and independent implementation checks.

## 6. Current implementation boundary

The numeric-target PoW module and all timestamp experiments remain isolated analysis code. They are not connected to block serialization, block hashing, mining, chain validation, fork choice, persistence, or network activation. The legacy prototype consensus remains unchanged.

**Release gate:** no public testnet consensus activation until the threat model, time source, retarget algorithm, target arithmetic, chainwork, and cross-implementation test vectors are reviewed and fixed.
