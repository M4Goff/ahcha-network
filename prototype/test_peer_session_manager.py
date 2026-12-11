import time
import unittest

from ahcha_node import Chain
from mining_rewards import MiningRewardSchedule
from transactions import CoinbaseTransaction, OutPoint, Transaction, TxInput, TxOutput, public_key_hex
from transaction_pool import TransactionPool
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

    def test_incoming_transaction_is_gossiped_to_other_peers(self):
        server_private, server_identity = generate_identity()
        alice_private, alice_identity = generate_identity()
        carol_private, carol_identity = generate_identity()
        owner_private, _ = generate_identity()
        recipient_private, _ = generate_identity()
        chain = Chain(
            difficulty=0,
            max_supply_units=1000,
            reward_schedule=MiningRewardSchedule(100, 10, 1000),
        )
        owner_key = public_key_hex(owner_private)
        reward = CoinbaseTransaction(1, (TxOutput(owner_key, 100),))
        chain.add_demo_block([reward.to_record()], 2)
        pool = TransactionPool(chain)
        manager = ChainManager(chain)
        listener = SecurePeerListener(
            network_id="ahcha-gossip-test",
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
            transaction_pool=pool,
            max_peers=2,
            idle_timeout=10,
        )
        address = peers.start()
        alice = connect_secure_peer(
            *address,
            network_id="ahcha-gossip-test",
            genesis_hash=chain.tip.block_hash,
            identity_private_key=alice_private,
            trusted_peer_public_keys=[server_identity.public_key],
        )
        carol = connect_secure_peer(
            *address,
            network_id="ahcha-gossip-test",
            genesis_hash=chain.tip.block_hash,
            identity_private_key=carol_private,
            trusted_peer_public_keys=[server_identity.public_key],
        )
        alice_session = SecureProtocolSession(alice)
        carol_session = SecureProtocolSession(carol)
        transaction = Transaction(
            (TxInput(OutPoint(reward.txid, 0)),),
            (TxOutput(public_key_hex(recipient_private), 90),),
        ).sign_input(0, owner_private)
        try:
            deadline = time.monotonic() + 3
            while peers.peer_count < 2 and time.monotonic() < deadline:
                time.sleep(0.01)
            self.assertEqual(peers.peer_count, 2)
            alice_session.send(
                "tx_relay", "gossip-tx-1",
                {"transaction": transaction.to_record()},
            )
            ack = alice_session.receive()
            relayed = carol_session.receive()
            self.assertEqual(ack["message_type"], "tx_ack")
            self.assertEqual(ack["payload"]["status"], "accepted")
            self.assertEqual(relayed["message_type"], "tx_relay")
            self.assertEqual(
                relayed["payload"]["transaction"]["txid"], transaction.txid
            )
            self.assertEqual(len(pool), 1)
            carol_session.send(
                "tx_ack", "gossip-ack-1",
                {"txid": transaction.txid, "status": "accepted"},
            )
        finally:
            alice.close()
            carol.close()
            peers.close()

    def test_outbound_connection_automatically_synchronizes_chain(self):
        server_private, server_identity = generate_identity()
        client_private, client_identity = generate_identity()
        server_chain = Chain(difficulty=0)
        expected_block = server_chain.add_demo_block(
            [{"type": "server", "height": 1}], timestamp=2
        )
        client_chain = Chain(difficulty=0)
        genesis_hash = server_chain.blocks[0].block_hash
        server_manager = PeerSessionManager(
            listener=SecurePeerListener(
                network_id="ahcha-auto-sync-test",
                genesis_hash=genesis_hash,
                identity_private_key=server_private,
                trusted_peer_public_keys=[client_identity.public_key],
                timeout=2,
            ),
            chain_manager=ChainManager(server_chain),
            max_peers=2,
            idle_timeout=10,
        )
        client_manager = PeerSessionManager(
            listener=SecurePeerListener(
                network_id="ahcha-auto-sync-test",
                genesis_hash=genesis_hash,
                identity_private_key=client_private,
                trusted_peer_public_keys=[server_identity.public_key],
                timeout=2,
            ),
            chain_manager=ChainManager(client_chain),
            max_peers=2,
            idle_timeout=10,
        )
        server_address = server_manager.start()
        client_manager.start()
        try:
            client_manager.connect_peer(
                *server_address,
                network_id="ahcha-auto-sync-test",
                genesis_hash=genesis_hash,
                identity_private_key=client_private,
                trusted_peer_public_keys=[server_identity.public_key],
                timeout=5,
            )
            self.assertEqual(
                client_manager.chain_manager.active_chain.tip.block_hash,
                expected_block.block_hash,
            )
            self.assertEqual(client_manager.peer_count, 1)
        finally:
            client_manager.close()
            server_manager.close()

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
