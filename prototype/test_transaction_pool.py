import unittest

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from ahcha_node import Chain
from mining_rewards import MiningRewardSchedule
from transactions import CoinbaseTransaction, OutPoint, Transaction, TxInput, TxOutput, public_key_hex
from transaction_pool import TransactionPool


class TransactionPoolTests(unittest.TestCase):
    def setUp(self):
        self.alice = Ed25519PrivateKey.generate()
        self.bob = Ed25519PrivateKey.generate()
        self.carol = Ed25519PrivateKey.generate()
        self.chain = Chain(
            difficulty=0,
            max_supply_units=1000,
            reward_schedule=MiningRewardSchedule(100, 10, 1000),
        )
        reward = CoinbaseTransaction(1, (TxOutput(public_key_hex(self.alice), 100),))
        self.chain.add_demo_block([reward.to_record()], 2)
        self.funding = OutPoint(reward.txid, 0)
        self.pool = TransactionPool(self.chain, max_transactions=2)

    def payment(self, recipient, amount=90):
        return Transaction(
            (TxInput(self.funding),),
            (TxOutput(public_key_hex(recipient), amount),),
        ).sign_input(0, self.alice).to_record()

    def test_accepts_signed_transaction_and_deduplicates(self):
        record = self.payment(self.bob)
        self.assertEqual(self.pool.add_record(self.chain, record), "accepted")
        self.assertEqual(self.pool.add_record(self.chain, record), "duplicate")
        self.assertEqual(len(self.pool), 1)

    def test_rejects_invalid_signature_and_double_spend(self):
        invalid = Transaction(
            (TxInput(self.funding),),
            (TxOutput(public_key_hex(self.bob), 90),),
        ).sign_input(0, self.carol).to_record()
        with self.assertRaises(ValueError):
            self.pool.add_record(self.chain, invalid)
        self.pool.add_record(self.chain, self.payment(self.bob))
        conflict = Transaction(
            (TxInput(self.funding),),
            (TxOutput(public_key_hex(self.carol), 80),),
        ).sign_input(0, self.alice).to_record()
        with self.assertRaises(ValueError):
            self.pool.add_record(self.chain, conflict)

    def test_pool_is_bounded(self):
        self.pool.add_record(self.chain, self.payment(self.bob))
        self.pool.max_transactions = 1
        other_chain = Chain(
            difficulty=0,
            max_supply_units=1000,
            reward_schedule=MiningRewardSchedule(100, 10, 1000),
        )
        reward = CoinbaseTransaction(1, (TxOutput(public_key_hex(self.carol), 100),))
        other_chain.add_demo_block([reward.to_record()], 2)
        with self.assertRaises(ValueError):
            self.pool.add_record(other_chain, Transaction(
                (TxInput(OutPoint(reward.txid, 0)),),
                (TxOutput(public_key_hex(self.bob), 90),),
            ).sign_input(0, self.carol).to_record())

    def test_reconcile_requeues_transaction_from_disconnected_block(self):
        record = self.payment(self.bob)
        self.pool.add_record(self.chain, record)
        reward = CoinbaseTransaction(
            2, (TxOutput(public_key_hex(self.carol), 110),)
        )
        self.chain.add_demo_block([record, reward.to_record()], 3)
        self.pool.reconcile(self.chain)
        self.assertEqual(len(self.pool), 0)

        alternate = Chain(
            difficulty=0,
            max_supply_units=1000,
            reward_schedule=MiningRewardSchedule(100, 10, 1000),
        )
        alternate.blocks = list(self.chain.blocks[:2])
        alternate.add_demo_block([{"type": "alternate-branch"}], 3)
        removed = self.pool.reconcile(
            alternate, reintroduced_records=[record]
        )
        self.assertEqual(removed, [])
        self.assertIn(record["txid"], self.pool.txids)
        self.assertEqual(len(self.pool), 1)

    def test_reconcile_removes_confirmed_transaction(self):
        record = self.payment(self.bob)
        self.pool.add_record(self.chain, record)
        from ahcha_node import transaction_from_record
        # Build a valid block including the pending payment and its miner fee claim.
        tx = transaction_from_record(record)
        miner_key = public_key_hex(self.carol)
        reward = CoinbaseTransaction(2, (TxOutput(miner_key, 110),))
        self.chain.add_demo_block([record, reward.to_record()], 3)
        removed = self.pool.reconcile(self.chain)
        self.assertIn(tx.txid, removed)
        self.assertEqual(len(self.pool), 0)


if __name__ == "__main__":
    unittest.main()
