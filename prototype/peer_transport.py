"""Small TCP transport for local AHCHA peer-handshake experiments.

The listener binds to loopback by default. This transport is not encrypted and
must not be exposed to untrusted networks.
"""
from __future__ import annotations

import socket
from typing import Any

from network import (
    make_hello_payload,
    make_message,
    receive_message,
    send_message,
    validate_hello_payload,
)


class PeerListener:
    """Accept one TCP connection and complete a network-identity hello exchange."""

    def __init__(
        self,
        *,
        network_id: str,
        genesis_hash: str,
        software_version: str,
        host: str = "127.0.0.1",
        port: int = 0,
        timeout: float = 5.0,
    ) -> None:
        if not isinstance(timeout, (int, float)) or isinstance(timeout, bool) or timeout <= 0:
            raise ValueError("timeout must be a positive number")
        if not isinstance(port, int) or isinstance(port, bool) or not 0 <= port <= 65535:
            raise ValueError("port must be an integer from 0 to 65535")
        self.host = host
        self.port = port
        self.timeout = float(timeout)
        self.hello = make_hello_payload(
            network_id, genesis_hash, software_version
        )
        self._socket: socket.socket | None = None

    def start(self) -> tuple[str, int]:
        """Bind and listen. Defaults to loopback and an OS-assigned port."""
        if self._socket is not None:
            raise RuntimeError("peer listener is already started")
        listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        try:
            listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            listener.bind((self.host, self.port))
            listener.listen(8)
            listener.settimeout(self.timeout)
        except Exception:
            listener.close()
            raise
        self._socket = listener
        address = listener.getsockname()
        return address[0], address[1]

    def serve_once(self) -> dict[str, Any]:
        """Accept one peer, validate its hello, reply, and close the connection."""
        if self._socket is None:
            raise RuntimeError("peer listener has not been started")
        connection, _address = self._socket.accept()
        with connection:
            connection.settimeout(self.timeout)
            message = receive_message(connection)
            if message["message_type"] != "hello":
                raise ValueError("first peer message must be hello")
            remote_hello = validate_hello_payload(
                message["payload"],
                expected_network_id=self.hello["network_id"],
                expected_genesis_hash=self.hello["genesis_hash"],
            )
            send_message(connection, make_message("hello", "handshake", self.hello))
            return remote_hello

    def close(self) -> None:
        """Close the listening socket."""
        if self._socket is not None:
            self._socket.close()
            self._socket = None

    def __enter__(self) -> "PeerListener":
        self.start()
        return self

    def __exit__(self, exc_type: Any, exc: Any, traceback: Any) -> None:
        self.close()


def connect_peer(
    host: str,
    port: int,
    *,
    network_id: str,
    genesis_hash: str,
    software_version: str,
    timeout: float = 5.0,
) -> dict[str, Any]:
    """Connect to a peer and verify its network identity in a hello exchange."""
    if not isinstance(timeout, (int, float)) or isinstance(timeout, bool) or timeout <= 0:
        raise ValueError("timeout must be a positive number")
    local_hello = make_hello_payload(
        network_id, genesis_hash, software_version
    )
    with socket.create_connection((host, port), timeout=float(timeout)) as connection:
        connection.settimeout(float(timeout))
        send_message(connection, make_message("hello", "handshake", local_hello))
        response = receive_message(connection)
        if response["message_type"] != "hello":
            raise ValueError("peer did not answer with hello")
        return validate_hello_payload(
            response["payload"],
            expected_network_id=network_id,
            expected_genesis_hash=genesis_hash,
        )
