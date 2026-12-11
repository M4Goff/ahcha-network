import threading
import unittest

from ahcha_node import Chain
from chain_manager import ChainManager
from mining_rewards import MiningRewardSchedule
from transactions import CoinbaseTransaction, OutPoint, Transaction, TxInput, TxOutput, public_key_hex
from transaction_pool import TransactionPool
from peer_auth import generate_identity
from protocol_session import (
    SecureProtocolSession,
    append_validated_block,
    block_to_record,
    synchronize_from_peer,
)
from secure_peer_transport import SecurePeerListener, connect_secure_peer


class SecureProtocolSessionTests(unittest.TestCase):
    NETWORK = "ahcha-protocol-test"

    def setUp(self):
        self.alice_private, self.alice = generate_identity()
        self.bob_private, self.bob = generate_identity()
        self.alice_chain = Chain(difficulty=0)
        self.bob_chain = Chain(difficulty=0)
        self.genesis_hash = self.alice_chain.tip.block_hash
        self.bob_chain.add_demo_block(
            [{"type": "demo", "value": "block one"}], timestamp=2
        )

    def _connect(self):
        listener = SecurePeerListener(
            network_id=self.NETWORK,
            genesis_hash=self.genesis_hash,
            identity_private_key=self.bob_private,
            trusted_peer_public_keys=[self.alice.public_key],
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
        client = connect_secure_peer(
            *address,
            network_id=self.NETWORK,
            genesis_hash=self.genesis_hash,
            identity_private_key=self.alice_private,
            trusted_peer_public_keys=[self.bob.public_key],
        )
        thread.join(timeout=3)
        self.assertFalse(thread.is_alive())
        self.assertEqual(errors, [])
        return listener, client, accepted[0]

    def test_protocol_messages_travel_inside_encrypted_session(self):
        listener, client_connection, server_connection = self._connect()
        client = SecureProtocolSession(client_connection)
        server = SecureProtocolSession(server_connection)
        try:
            request_id = client.request_id()
            client.send("ping", request_id, {"nonce": "healthcheck-1"})
            response = server.handle_once(self.bob_chain)
            self.assertEqual(response["message_type"], "pong")
            self.assertEqual(response["request_id"], request_id)
            self.assertEqual(client.receive()["payload"]["nonce"], "healthcheck-1")

            request_id = client.request_id()
            client.send(
                "get_headers", request_id,
                {"locator": [self.genesis_hash], "limit": 20},
            )
            response = server.handle_once(self.bob_chain)
            self.assertEqual(len(response["payload"]["headers"]), 1)
            self.assertEqual(response["payload"]["headers"][0]["block_hash"],
                             self.bob_chain.blocks[1].block_hash)
            self.assertEqual(client.receive()["request_id"], request_id)
        finally:
            client.close()
            server.close()
            listener.close()

    def test_block_download_and_consensus_validated_append(self):
        listener, client_connection, server_connection = self._connect()
        client = SecureProtocolSession(client_connection)
        server = SecureProtocolSession(server_connection)
        try:
            block_hash = self.bob_chain.blocks[1].block_hash
            request_id = client.request_id()
            client.send("get_blocks", request_id, {"block_hashes": [block_hash]})
            server.handle_once(self.bob_chain)
            response = client.receive()
            self.assertEqual(response["message_type"], "blocks")
            record = response["payload"]["blocks"][0]
            self.assertTrue(append_validated_block(self.alice_chain, record))
            self.assertEqual(self.alice_chain.tip.block_hash, block_hash)
            self.assertFalse(append_validated_block(self.alice_chain, record))
        finally:
            client.close()
            server.close()
            listener.close()


    def test_new_block_announcement_is_consensus_validated_and_acknowledged(self):
        listener, client_connection, server_connection = self._connect()
        client = SecureProtocolSession(client_connection)
        server = SecureProtocolSession(server_connection)
        try:
            record = block_to_record(self.bob_chain.blocks[1])
            request_id = client.request_id()
            client.send("new_block", request_id, {"block": record})
            response = server.handle_once(self.alice_chain)
            self.assertEqual(response["message_type"], "block_ack")
            self.assertEqual(response["payload"]["status"], "accepted")
            self.assertEqual(self.alice_chain.tip.block_hash, record["block_hash"])
            received = client.receive()
            self.assertEqual(received["request_id"], request_id)
            self.assertEqual(received["payload"]["block_hash"], record["block_hash"])
        finally:
            client.close()
            server.close()
            listener.close()

    def test_block_announcement_is_stored_by_chain_manager(self):
        manager = ChainManager(self.alice_chain)
        listener, client_connection, server_connection = self._connect()
        client = SecureProtocolSession(client_connection)
        server = SecureProtocolSession(server_connection)
        try:
            record = block_to_record(self.bob_chain.blocks[1])
            request_id = client.request_id()
            client.send("new_block", request_id, {"block": record})
            response = server.handle_once(manager)
            self.assertEqual(response["payload"]["status"], "accepted")
            self.assertEqual(manager.chain.tip.block_hash, record["block_hash"])
            client.send("new_block", client.request_id(), {"block": record})
            duplicate = server.handle_once(manager)
            self.assertEqual(duplicate["payload"]["status"], "duplicate")
        finally:
            client.close()
            server.close()
            listener.close()

    def test_automatic_sync_downloads_and_selects_remote_branch(self):
        self.alice_chain.add_demo_block(
            [{"type": "local", "value": "competing"}], timestamp=2
        )
        remote_second = self.bob_chain.add_demo_block(
            [{"type": "remote", "value": "longer"}], timestamp=3
        )
        manager = ChainManager(self.alice_chain)
        listener, client_connection, server_connection = self._connect()
        client = SecureProtocolSession(client_connection)
        server = SecureProtocolSession(server_connection)
        errors = []

        def serve_sync_request():
            try:
                server.handle_once(self.bob_chain)
            except Exception as exc:
                errors.append(exc)

        thread = threading.Thread(target=serve_sync_request, daemon=True)
        thread.start()
        try:
            received = synchronize_from_peer(client, manager)
            thread.join(timeout=3)
            self.assertFalse(thread.is_alive())
            self.assertEqual(errors, [])
            self.assertEqual(received, 2)
            self.assertEqual(manager.chain.tip.block_hash, remote_second.block_hash)
            self.assertTrue(manager.chain.is_valid())
        finally:
            client.close()
            server.close()
            listener.close()

    def test_encrypted_transaction_relay_and_retrieval(self):
        owner = generate_identity()[0]
        recipient = generate_identity()[0]
        owner_key = public_key_hex(owner)
        recipient_key = public_key_hex(recipient)
        server_chain = Chain(
            difficulty=0,
            max_supply_units=1000,
            reward_schedule=MiningRewardSchedule(100, 10, 1000),
        )
        reward = CoinbaseTransaction(1, (TxOutput(owner_key, 100),))
        server_chain.add_demo_block([reward.to_record()], 2)
        pool = TransactionPool(server_chain)
        transaction = Transaction(
            (TxInput(OutPoint(reward.txid, 0)),),
            (TxOutput(recipient_key, 90),),
        ).sign_input(0, owner)
        listener, client_connection, server_connection = self._connect()
        client = SecureProtocolSession(client_connection)
        server = SecureProtocolSession(server_connection)
        try:
            client.send(
                "tx_relay", "tx-relay-1",
                {"transaction": transaction.to_record()},
            )
            ack = server.handle_once(server_chain, pool)
            self.assertEqual(ack["message_type"], "tx_ack")
            self.assertEqual(ack["payload"]["status"], "accepted")
            self.assertEqual(client.receive()["request_id"], "tx-relay-1")

            client.send(
                "get_transactions", "tx-get-1",
                {"txids": [transaction.txid]},
            )
            response = server.handle_once(server_chain, pool)
            self.assertEqual(response["message_type"], "transactions")
            received = client.receive()
            self.assertEqual(received["payload"]["transactions"][0]["txid"], transaction.txid)
        finally:
            client.close()
            server.close()
            listener.close()

    def test_invalid_block_does_not_change_chain(self):
        record = block_to_record(self.bob_chain.blocks[1])
        record["nonce"] += 1
        original_length = len(self.alice_chain.blocks)
        with self.assertRaisesRegex(ValueError, "consensus validation"):
            append_validated_block(self.alice_chain, record)
        self.assertEqual(len(self.alice_chain.blocks), original_length)

    def test_non_extending_block_is_rejected(self):
        record = block_to_record(self.bob_chain.blocks[1])
        record["height"] = 5
        with self.assertRaisesRegex(ValueError, "directly extend"):
            append_validated_block(self.alice_chain, record)


if __name__ == "__main__":
    unittest.main()
