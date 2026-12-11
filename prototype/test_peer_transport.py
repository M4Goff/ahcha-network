import socket
import threading
import unittest

from peer_transport import PeerListener, connect_peer


class PeerTransportTests(unittest.TestCase):
    NETWORK_ID = "ahcha-local-test"
    GENESIS_HASH = "a" * 64

    def test_loopback_peer_handshake_succeeds(self):
        listener = PeerListener(
            network_id=self.NETWORK_ID,
            genesis_hash=self.GENESIS_HASH,
            software_version="test-server",
        )
        address = listener.start()
        results = []
        errors = []

        def serve():
            try:
                results.append(listener.serve_once())
            except Exception as exc:
                errors.append(exc)

        thread = threading.Thread(target=serve)
        thread.start()
        try:
            remote = connect_peer(
                address[0],
                address[1],
                network_id=self.NETWORK_ID,
                genesis_hash=self.GENESIS_HASH,
                software_version="test-client",
            )
        finally:
            thread.join(timeout=3)
            listener.close()

        self.assertFalse(thread.is_alive())
        self.assertEqual(errors, [])
        self.assertEqual(remote["software_version"], "test-server")
        self.assertEqual(results[0]["software_version"], "test-client")

    def test_wrong_network_is_rejected_by_listener(self):
        listener = PeerListener(
            network_id=self.NETWORK_ID,
            genesis_hash=self.GENESIS_HASH,
            software_version="test-server",
        )
        address = listener.start()
        errors = []

        def serve():
            try:
                listener.serve_once()
            except Exception as exc:
                errors.append(exc)

        thread = threading.Thread(target=serve)
        thread.start()
        try:
            with self.assertRaises(ConnectionError):
                connect_peer(
                    address[0],
                    address[1],
                    network_id="different-network",
                    genesis_hash=self.GENESIS_HASH,
                    software_version="test-client",
                )
        finally:
            thread.join(timeout=3)
            listener.close()

        self.assertFalse(thread.is_alive())
        self.assertEqual(len(errors), 1)
        self.assertRegex(str(errors[0]), "different network")

    def test_wrong_genesis_is_rejected_by_listener(self):
        listener = PeerListener(
            network_id=self.NETWORK_ID,
            genesis_hash=self.GENESIS_HASH,
            software_version="test-server",
        )
        address = listener.start()
        errors = []

        def serve():
            try:
                listener.serve_once()
            except Exception as exc:
                errors.append(exc)

        thread = threading.Thread(target=serve)
        thread.start()
        try:
            with self.assertRaises(ConnectionError):
                connect_peer(
                    address[0],
                    address[1],
                    network_id=self.NETWORK_ID,
                    genesis_hash="b" * 64,
                    software_version="test-client",
                )
        finally:
            thread.join(timeout=3)
            listener.close()

        self.assertFalse(thread.is_alive())
        self.assertEqual(len(errors), 1)
        self.assertRegex(str(errors[0]), "different genesis")

    def test_listener_rejects_invalid_configuration(self):
        with self.assertRaises(ValueError):
            PeerListener(
                network_id=self.NETWORK_ID,
                genesis_hash=self.GENESIS_HASH,
                software_version="test",
                port=65536,
            )
        with self.assertRaises(ValueError):
            PeerListener(
                network_id=self.NETWORK_ID,
                genesis_hash=self.GENESIS_HASH,
                software_version="test",
                timeout=0,
            )

    def test_listener_must_be_started_before_serving(self):
        listener = PeerListener(
            network_id=self.NETWORK_ID,
            genesis_hash=self.GENESIS_HASH,
            software_version="test-server",
        )
        with self.assertRaisesRegex(RuntimeError, "not been started"):
            listener.serve_once()
        listener.close()


if __name__ == "__main__":
    unittest.main()
