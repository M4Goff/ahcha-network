import socket
import threading
import unittest

from peer_auth import generate_identity
from secure_peer_transport import (
    MAX_PLAINTEXT_BYTES,
    SecurePeerListener,
    connect_secure_peer,
)


class SecurePeerTransportTests(unittest.TestCase):
    NETWORK = "ahcha-secure-test"
    GENESIS = "ab" * 32

    def setUp(self):
        self.alice_private, self.alice = generate_identity()
        self.bob_private, self.bob = generate_identity()

    def _start_server(self, trusted=None):
        listener = SecurePeerListener(
            network_id=self.NETWORK,
            genesis_hash=self.GENESIS,
            identity_private_key=self.bob_private,
            trusted_peer_public_keys=trusted or [self.alice.public_key],
        )
        address = listener.start()
        accepted, errors = [], []

        def serve():
            try:
                accepted.append(listener.accept())
            except Exception as exc:
                errors.append(exc)

        thread = threading.Thread(target=serve, daemon=True)
        thread.start()
        return listener, address, accepted, errors, thread

    def test_two_independent_nodes_authenticate_and_exchange_both_directions(self):
        listener, address, accepted, errors, thread = self._start_server()
        client = None
        try:
            client = connect_secure_peer(
                *address,
                network_id=self.NETWORK,
                genesis_hash=self.GENESIS,
                identity_private_key=self.alice_private,
                trusted_peer_public_keys=[self.bob.public_key],
            )
            thread.join(timeout=3)
            self.assertFalse(thread.is_alive())
            self.assertEqual(errors, [])
            server = accepted[0]
            client.send(b"hello from initiator")
            self.assertEqual(server.receive(), b"hello from initiator")
            server.send(b"reply from responder")
            self.assertEqual(client.receive(), b"reply from responder")
            self.assertEqual(client.remote_identity, self.bob)
            self.assertEqual(server.remote_identity, self.alice)
            server.close()
        finally:
            if client:
                client.close()
            listener.close()

    def test_unpinned_peer_is_rejected(self):
        listener, address, accepted, errors, thread = self._start_server(trusted=["00" * 32])
        try:
            with self.assertRaises((PermissionError, ConnectionError, OSError)):
                connect_secure_peer(
                    *address,
                    network_id=self.NETWORK,
                    genesis_hash=self.GENESIS,
                    identity_private_key=self.alice_private,
                    trusted_peer_public_keys=[self.bob.public_key],
                )
            thread.join(timeout=3)
            self.assertFalse(thread.is_alive())
            self.assertEqual(len(errors), 1)
            self.assertIsInstance(errors[0], PermissionError)
        finally:
            listener.close()

    def test_wrong_network_is_rejected(self):
        listener, address, accepted, errors, thread = self._start_server()
        try:
            with self.assertRaises((ConnectionError, ValueError)):
                connect_secure_peer(
                    *address,
                    network_id="wrong-network",
                    genesis_hash=self.GENESIS,
                    identity_private_key=self.alice_private,
                    trusted_peer_public_keys=[self.bob.public_key],
                )
            thread.join(timeout=3)
            self.assertFalse(thread.is_alive())
        finally:
            listener.close()

    def test_record_tampering_and_replay_are_rejected(self):
        listener, address, accepted, errors, thread = self._start_server()
        client = None
        try:
            client = connect_secure_peer(
                *address, network_id=self.NETWORK, genesis_hash=self.GENESIS,
                identity_private_key=self.alice_private,
                trusted_peer_public_keys=[self.bob.public_key],
            )
            thread.join(timeout=3)
            server = accepted[0]
            client.send(b"authentic")
            record = server._channel.seal(b"other direction")
            tampered = bytearray(record)
            tampered[-1] ^= 1
            with self.assertRaisesRegex(ValueError, "authentication"):
                client._channel.open(bytes(tampered))
            self.assertEqual(client._channel.open(record), b"other direction")
            with self.assertRaisesRegex(ValueError, "sequence"):
                client._channel.open(record)
            server.close()
        finally:
            if client:
                client.close()
            listener.close()

    def test_plaintext_limit_is_enforced(self):
        listener, address, accepted, errors, thread = self._start_server()
        client = None
        try:
            client = connect_secure_peer(
                *address, network_id=self.NETWORK, genesis_hash=self.GENESIS,
                identity_private_key=self.alice_private,
                trusted_peer_public_keys=[self.bob.public_key],
            )
            thread.join(timeout=3)
            with self.assertRaisesRegex(ValueError, "1 MiB"):
                client.send(b"x" * (MAX_PLAINTEXT_BYTES + 1))
            accepted[0].close()
        finally:
            if client:
                client.close()
            listener.close()

    def test_malformed_pin_is_rejected(self):
        with self.assertRaises(ValueError):
            SecurePeerListener(
                network_id=self.NETWORK, genesis_hash=self.GENESIS,
                identity_private_key=self.bob_private, trusted_peer_public_keys=["not-a-key"],
            )

    def test_listener_requires_pins_and_valid_configuration(self):
        with self.assertRaises(ValueError):
            SecurePeerListener(
                network_id=self.NETWORK, genesis_hash=self.GENESIS,
                identity_private_key=self.bob_private, trusted_peer_public_keys=[],
            )
        with self.assertRaises(ValueError):
            SecurePeerListener(
                network_id=self.NETWORK, genesis_hash=self.GENESIS,
                identity_private_key=self.bob_private,
                trusted_peer_public_keys=[self.alice.public_key], backlog=0,
            )


if __name__ == "__main__":
    unittest.main()
