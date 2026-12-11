"""Repeatable local encrypted-P2P concurrency benchmark.

Example:
  python prototype/load_test.py --peers 8 --messages 250

This is a controlled loopback benchmark, not evidence of internet-scale capacity.
"""
from __future__ import annotations

import argparse
import json
import math
import statistics
import threading
import time
from typing import Any

from ahcha_node import Chain
from chain_manager import ChainManager
from peer_auth import generate_identity
from peer_session_manager import PeerSessionManager
from protocol_session import SecureProtocolSession
from secure_peer_transport import SecurePeerListener, connect_secure_peer


def percentile(values: list[float], fraction: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    index = max(0, min(len(ordered) - 1, math.ceil(fraction * len(ordered)) - 1))
    return ordered[index]


def run_benchmark(*, peers: int = 4, messages_per_peer: int = 100) -> dict[str, Any]:
    if not isinstance(peers, int) or isinstance(peers, bool) or not 1 <= peers <= 32:
        raise ValueError("peers must be between 1 and 32")
    if (not isinstance(messages_per_peer, int) or isinstance(messages_per_peer, bool)
            or not 1 <= messages_per_peer <= 10_000):
        raise ValueError("messages_per_peer must be between 1 and 10000")

    server_private, server_identity = generate_identity()
    clients = [generate_identity() for _ in range(peers)]
    chain = Chain(difficulty=0)
    listener = SecurePeerListener(
        network_id="ahcha-local-load-test",
        genesis_hash=chain.tip.block_hash,
        identity_private_key=server_private,
        trusted_peer_public_keys=[identity.public_key for _, identity in clients],
        timeout=10,
        backlog=peers,
    )
    manager = PeerSessionManager(
        listener=listener,
        chain_manager=ChainManager(chain),
        max_peers=peers,
        idle_timeout=30,
    )
    address = manager.start()
    sessions = []
    try:
        for private_key, _identity in clients:
            connection = connect_secure_peer(
                *address,
                network_id="ahcha-local-load-test",
                genesis_hash=chain.tip.block_hash,
                identity_private_key=private_key,
                trusted_peer_public_keys=[server_identity.public_key],
                timeout=10,
            )
            sessions.append(SecureProtocolSession(connection))

        deadline = time.monotonic() + 10
        while manager.peer_count < peers and time.monotonic() < deadline:
            time.sleep(0.01)
        if manager.peer_count != peers:
            raise TimeoutError("not all peer sessions were registered")

        latencies: list[float] = []
        errors: list[str] = []
        sample_lock = threading.Lock()
        start = time.perf_counter()

        def run_client(index: int, session: SecureProtocolSession) -> None:
            local_latencies = []
            local_errors = []
            for sequence in range(messages_per_peer):
                request_id = f"p{index}-m{sequence}"
                began = time.perf_counter()
                try:
                    session.send("ping", request_id, {"nonce": request_id})
                    response = session.receive()
                    if (response["message_type"] != "pong"
                            or response["request_id"] != request_id
                            or response["payload"]["nonce"] != request_id):
                        raise ValueError("invalid ping response")
                    local_latencies.append(time.perf_counter() - began)
                except Exception as exc:
                    local_errors.append(f"peer {index}: {type(exc).__name__}: {exc}")
                    break
            with sample_lock:
                latencies.extend(local_latencies)
                errors.extend(local_errors)

        workers = [
            threading.Thread(target=run_client, args=(index, session), daemon=True)
            for index, session in enumerate(sessions)
        ]
        for worker in workers:
            worker.start()
        for worker in workers:
            worker.join(timeout=60)
        duration = time.perf_counter() - start
        if any(worker.is_alive() for worker in workers):
            errors.append("benchmark worker exceeded 60-second deadline")

        completed = len(latencies)
        requested = peers * messages_per_peer
        return {
            "peers": peers,
            "messages_per_peer": messages_per_peer,
            "requested_messages": requested,
            "completed_messages": completed,
            "failed_messages": requested - completed,
            "duration_seconds": round(duration, 6),
            "messages_per_second": round(completed / duration, 3) if duration else 0.0,
            "latency_ms_p50": round(percentile(latencies, 0.50) * 1000, 3),
            "latency_ms_p95": round(percentile(latencies, 0.95) * 1000, 3),
            "latency_ms_mean": round(statistics.mean(latencies) * 1000, 3) if latencies else 0.0,
            "errors": errors,
            "scope": "loopback authenticated encrypted ping concurrency only",
        }
    finally:
        for session in sessions:
            session.close()
        manager.close()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--peers", type=int, default=4)
    parser.add_argument("--messages", type=int, default=100)
    args = parser.parse_args()
    print(json.dumps(
        run_benchmark(peers=args.peers, messages_per_peer=args.messages),
        indent=2,
        sort_keys=True,
    ))


if __name__ == "__main__":
    main()
