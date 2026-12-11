"""Bounded concurrent manager for authenticated persistent peer sessions.

This component serves requests on independent peer threads and relays newly
accepted blocks and transactions to other peers while excluding the source.
It does not yet provide autonomous discovery, reconnection, outbound request
multiplexing, or production-grade abuse scoring.
"""
from __future__ import annotations

import socket
import secrets
import threading
from typing import Any

from peer_auth import PeerIdentity
from protocol_session import SecureProtocolSession, block_to_record, synchronize_from_peer
from secure_peer_transport import (
    SecurePeerConnection,
    SecurePeerListener,
    connect_secure_peer,
)


class PeerSessionManager:
    def __init__(
        self,
        *,
        listener: SecurePeerListener,
        chain_manager: Any,
        transaction_pool: Any = None,
        max_peers: int = 32,
        idle_timeout: float = 60.0,
    ) -> None:
        from chain_manager import ChainManager
        if not isinstance(listener, SecurePeerListener):
            raise ValueError("listener must be a SecurePeerListener")
        if not isinstance(chain_manager, ChainManager):
            raise ValueError("chain_manager must be a ChainManager")
        if not isinstance(max_peers, int) or isinstance(max_peers, bool) or not 1 <= max_peers <= 128:
            raise ValueError("max_peers must be between 1 and 128")
        if not isinstance(idle_timeout, (int, float)) or isinstance(idle_timeout, bool) or idle_timeout <= 0:
            raise ValueError("idle_timeout must be positive")
        self.listener = listener
        self.chain_manager = chain_manager
        self.transaction_pool = transaction_pool
        self.max_peers = max_peers
        self.idle_timeout = float(idle_timeout)
        self._lock = threading.RLock()
        self._stop = threading.Event()
        self._sessions: dict[str, SecurePeerConnection] = {}
        self._workers: dict[str, threading.Thread] = {}
        self._accept_thread: threading.Thread | None = None
        self._started = False

    @property
    def peer_ids(self) -> tuple[str, ...]:
        with self._lock:
            return tuple(self._sessions)

    @property
    def peer_count(self) -> int:
        with self._lock:
            return len(self._sessions)

    def start(self) -> tuple[str, int]:
        with self._lock:
            if self._started:
                raise RuntimeError("peer session manager is already started")
            self._stop.clear()
            address = self.listener.start()
            self._started = True
            self._accept_thread = threading.Thread(
                target=self._accept_loop,
                name="ahcha-peer-accept",
                daemon=True,
            )
            self._accept_thread.start()
            return address

    def _accept_loop(self) -> None:
        while not self._stop.is_set():
            try:
                connection = self.listener.accept()
            except (socket.timeout, TimeoutError):
                continue
            except OSError:
                if self._stop.is_set():
                    return
                continue
            try:
                self.add_connection(connection)
            except Exception:
                connection.close()

    def add_connection(self, connection: SecurePeerConnection) -> str:
        if not isinstance(connection, SecurePeerConnection):
            raise ValueError("connection must be an authenticated SecurePeerConnection")
        peer_id = connection.remote_identity.public_key
        with self._lock:
            if not self._started or self._stop.is_set():
                raise RuntimeError("peer session manager is not running")
            if peer_id in self._sessions:
                raise ValueError("a session for this peer identity already exists")
            if len(self._sessions) >= self.max_peers:
                raise ValueError("maximum concurrent peer count reached")
            connection.set_timeout(self.idle_timeout)
            self._sessions[peer_id] = connection
            worker = threading.Thread(
                target=self._serve_peer,
                args=(peer_id, connection),
                name=f"ahcha-peer-{peer_id[:12]}",
                daemon=True,
            )
            self._workers[peer_id] = worker
            worker.start()
        return peer_id

    def connect_peer(
        self,
        host: str,
        port: int,
        *,
        network_id: str,
        genesis_hash: str,
        identity_private_key: Any,
        trusted_peer_public_keys: list[str] | tuple[str, ...],
        timeout: float = 5.0,
        auto_sync: bool = True,
    ) -> str:
        connection = connect_secure_peer(
            host, port,
            network_id=network_id,
            genesis_hash=genesis_hash,
            identity_private_key=identity_private_key,
            trusted_peer_public_keys=trusted_peer_public_keys,
            timeout=timeout,
        )
        try:
            with self._lock:
                if not self._started or self._stop.is_set():
                    raise RuntimeError("peer session manager is not running")
                if len(self._sessions) >= self.max_peers:
                    raise ValueError("maximum concurrent peer count reached")
                if connection.remote_identity.public_key in self._sessions:
                    raise ValueError("a session for this peer identity already exists")
            if not isinstance(auto_sync, bool):
                raise ValueError("auto_sync must be a boolean")
            if auto_sync:
                synchronize_from_peer(
                    SecureProtocolSession(connection),
                    self.chain_manager,
                    transaction_pool=self.transaction_pool,
                )
            return self.add_connection(connection)
        except Exception:
            connection.close()
            raise

    def _serve_peer(self, peer_id: str, connection: SecurePeerConnection) -> None:
        session = SecureProtocolSession(connection)
        try:
            while not self._stop.is_set():
                session.handle_once(
                    self.chain_manager,
                    self.transaction_pool,
                    on_block=lambda record: self._relay_block_record(record, exclude_peer=peer_id),
                    on_transaction=lambda record: self._relay_transaction_record(record, exclude_peer=peer_id),
                )
        except (ConnectionError, OSError, TimeoutError, ValueError, PermissionError):
            pass
        finally:
            session.close()
            with self._lock:
                if self._sessions.get(peer_id) is connection:
                    self._sessions.pop(peer_id, None)
                    self._workers.pop(peer_id, None)


    def _send_to_peers(
        self,
        message_type: str,
        payload: dict[str, Any],
        *,
        exclude_peer: str | None = None,
    ) -> dict[str, bool]:
        with self._lock:
            peers = [
                (peer_id, connection)
                for peer_id, connection in self._sessions.items()
                if peer_id != exclude_peer
            ]
        results: dict[str, bool] = {}
        failed = []
        for peer_id, connection in peers:
            try:
                SecureProtocolSession(connection).send(
                    message_type, secrets.token_hex(16), payload
                )
                results[peer_id] = True
            except Exception:
                results[peer_id] = False
                failed.append(peer_id)
        for peer_id in failed:
            self.disconnect(peer_id)
        return results

    def _relay_transaction_record(
        self, record: dict[str, Any], *, exclude_peer: str | None = None
    ) -> dict[str, bool]:
        return self._send_to_peers(
            "tx_relay", {"transaction": record}, exclude_peer=exclude_peer
        )

    def _relay_block_record(
        self, record: dict[str, Any], *, exclude_peer: str | None = None
    ) -> dict[str, bool]:
        return self._send_to_peers(
            "new_block", {"block": record}, exclude_peer=exclude_peer
        )

    def broadcast_transaction(self, record: dict[str, Any]) -> dict[str, bool]:
        if self.transaction_pool is None:
            raise ValueError("broadcasting transactions requires a configured transaction pool")
        self.transaction_pool.add_record(self.chain_manager.active_chain, record)
        return self._relay_transaction_record(record)

    def broadcast_block(self, block: Any) -> dict[str, bool]:
        update = self.chain_manager.add_block(block)
        if not update.accepted:
            return {}
        if update.active_chain_changed and self.transaction_pool is not None:
            detached_transactions = [
                item for detached in update.disconnected_blocks
                for item in detached.data if item.get("type") == "transaction"
            ]
            self.transaction_pool.reconcile(
                self.chain_manager.active_chain,
                reintroduced_records=detached_transactions,
            )
        return self._relay_block_record(block_to_record(block))

    def disconnect(self, peer_id: str) -> bool:
        with self._lock:
            connection = self._sessions.pop(peer_id, None)
            self._workers.pop(peer_id, None)
        if connection is None:
            return False
        connection.close()
        return True

    def close(self) -> None:
        self._stop.set()
        self.listener.close()
        with self._lock:
            connections = list(self._sessions.values())
            workers = list(self._workers.values())
            self._sessions.clear()
            self._workers.clear()
        for connection in connections:
            connection.close()
        for worker in workers:
            if worker is not threading.current_thread():
                worker.join(timeout=2.0)
        if self._accept_thread is not None:
            self._accept_thread.join(timeout=2.0)
        self._started = False

    def __enter__(self) -> "PeerSessionManager":
        self.start()
        return self

    def __exit__(self, exc_type: Any, exc: Any, traceback: Any) -> None:
        self.close()
