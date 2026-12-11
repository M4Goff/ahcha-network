# AHCHA network load-test plan

**Status:** repeatable loopback harness and CI smoke test exist. Full multi-machine capacity testing has not been completed.

## Current automated baseline

The CI suite exercises four authenticated encrypted peer sessions with 25 sequential ping/pong exchanges per peer (100 successful message round trips expected). It checks that all peers remain connected during the run and records throughput and p50/p95 latency in the benchmark result.

Run the harness manually:

```bash
python prototype/load_test.py --peers 8 --messages 250
```

The benchmark is loopback-only and measures encrypted ping/pong concurrency. It is not a substitute for testing block synchronization, transaction gossip, real network latency, packet loss, or adversarial traffic.

## Test stages

### 1. Loopback concurrency

- Run 1, 4, 8, 16, and 32 peers.
- Run 100, 1,000, and 10,000 messages per peer where runtime permits.
- Repeat each profile at least five times.
- Record completed/failed messages, throughput, p50/p95/mean latency, CPU, and peak resident memory.

### 2. Block and reorganization stress

- Synchronize chains of increasing length and record validation time per block.
- Exercise multiple competing branches and deterministic tie-breaking.
- Test branch-storage exhaustion and reorganization-depth rejection.
- Confirm that invalid blocks never mutate active state.
- Measure time and memory for full branch replay and chain replacement.

### 3. Transaction relay stress

- Relay signed transactions across 3–5 connected nodes.
- Include valid transactions, duplicates, conflicting spends, malformed records, and transactions invalidated by reorganization.
- Measure acceptance rate, propagation latency, pool size, validation CPU, and memory.
- Confirm that a transaction is not repeatedly rebroadcast around a gossip loop.

### 4. Network impairment

Use a controlled test environment to add latency, jitter, packet loss, bandwidth limits, disconnects, and reconnect attempts. Confirm that a slow or malicious peer cannot exhaust all worker capacity.

### 5. Soak and recovery

- Run a multi-node testnet continuously for at least 6 hours initially, then 24 hours.
- Force process restarts, peer disconnects, and chain divergence.
- Verify recovery, mempool reconciliation, and deterministic convergence after reconnection.
- Record resource growth and leaked sessions.

## Acceptance criteria

Numerical throughput and latency targets must be agreed only after the consensus and message formats are stable and the target hardware/network profile is selected. Every run must retain its exact commit SHA, configuration, machine specifications, logs, and result JSON. Do not treat a passing loopback smoke test as evidence of internet-scale capacity.
