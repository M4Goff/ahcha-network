import time
import unittest

from ahcha_node import Chain
from chain_manager import ChainManager
from peer_auth import generate_identity
from peer_session_manager import PeerSessionManager
from secure_peer_transport import SecurePeerListener, connect_secure_peer
from protocol_session import SecureProtocolSession


class PeerSessionManagerTests(unittest.TestCase):
    def test_manages_multiple_authenticated_persistent_sessions(self):
        server_private, server_identity = generate_identity()
        alice_private, alice_identity = generate_identity()
        carol_private, carol_identity = generate_identity()
        chain = Chain(difficulty=0)
        manager = ChainManager(chain)
        listener = SecurePeerListener(
            network_id="ahcha-peer-manager-test",
            genesis_hash=chain.tip.block_hash,
            identity_private_key=server_private,
            trusted_peer_public_keys=[
                alice_identity.public_key,
                carol_identity.public_key,
            ],
            timeout=2,
        )
        peers = PeerSessionManager(
            listener=listener,
            chain_manager=manager,
            max_peers=2,
            idle_timeout=10,
        )
        address = peers.start()
        alice = connect_secure_peer(
            *address,
            network_id="ahcha-peer-manager-test",
            genesis_hash=chain.tip.block_hash,
            identity_private_key=alice_private,
            trusted_peer_public_keys=[server_identity.public_key],
        )
        carol = connect_secure_peer(
            *address,
            network_id="ahcha-peer-manager-test",
            genesis_hash=chain.tip.block_hash,
            identity_private_key=carol_private,
            trusted_peer_public_keys=[server_identity.public_key],
        )
        alice_session = SecureProtocolSession(alice)
        carol_session = SecureProtocolSession(carol)
        try:
            deadline = time.monotonic() + 3
            while peers.peer_count < 2 and time.monotonic() < deadline:
                time.sleep(0.01)
            self.assertEqual(peers.peer_count, 2)
            alice_session.send("ping", "alice-1", {"nonce": "ping-a"})
            carol_session.send("ping", "carol-1", {"nonce": "ping-c"})
            self.assertEqual(alice_session.receive()["payload"]["nonce"], "ping-a")
            self.assertEqual(carol_session.receive()["payload"]["nonce"], "ping-c")
            self.assertEqual(peers.peer_count, 2)
        finally:
            alice.close()
            carol.close()
            peers.close()
        self.assertEqual(peers.peer_count, 0)

    def test_rejects_invalid_capacity(self):
        private, identity = generate_identity()
        chain = Chain(difficulty=0)
        listener = SecurePeerListener(
            network_id="ahcha-test",
            genesis_hash=chain.tip.block_hash,
            identity_private_key=private,
            trusted_peer_public_keys=[identity.public_key],
        )
        with self.assertRaises(ValueError):
            PeerSessionManager(
                listener=listener,
                chain_manager=ChainManager(chain),
                max_peers=0,
            )


if __name__ == "__main__":
    unittest.main()
