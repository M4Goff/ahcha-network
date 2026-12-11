import hashlib
import unittest
from dataclasses import replace

from ahcha_node import Chain, calculate_hash, canonical_json, mine_block
from mining_rewards import MiningRewardSchedule
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from transactions import CoinbaseTransaction, Transaction, TxInput, TxOutput, OutPoint, public_key_hex


def coinbase_record(height, amount, owner="a" * 64):
    transaction = CoinbaseTransaction(height, (TxOutput(owner, amount),))
    return transaction.to_record()


class ChainPrototypeTests(unittest.TestCase):
    def test_genesis_is_valid(self):
        chain = Chain(difficulty=1)
        self.assertTrue(chain.is_valid())
        self.assertEqual(chain.tip.height, 0)

    def test_add_block(self):
        chain = Chain(difficulty=1)
        block = chain.add_demo_block([{"type": "note", "text": "hello"}], 2)
        self.assertEqual(block.height, 1)
        self.assertTrue(chain.is_valid())

    def test_detects_changed_data(self):
        chain = Chain(difficulty=1)
        chain.add_demo_block([{"type": "note", "text": "hello"}], 2)
        original = chain.blocks[1]
        chain.blocks[1] = replace(original, data=({"type": "note", "text": "tampered"},))
        self.assertFalse(chain.is_valid())

    def test_detects_broken_link(self):
        chain = Chain(difficulty=1)
        chain.add_demo_block([{"type": "note"}], 2)
        original = chain.blocks[1]
        chain.blocks[1] = replace(original, previous_hash="f" * 64)
        self.assertFalse(chain.is_valid())

    def test_canonical_hash_is_stable(self):
        self.assertEqual(calculate_hash({"b": 2, "a": 1}), calculate_hash({"a": 1, "b": 2}))

    def test_median_time_past_rejects_timestamp_not_above_prior_median(self):
        chain = Chain(difficulty=0)
        chain.add_demo_block([{"type": "note", "n": 1}], 2)
        chain.add_demo_block([{"type": "note", "n": 2}], 1000)
        invalid = mine_block(
            height=3,
            previous_hash=chain.tip.block_hash,
            data=[{"type": "note", "n": 3}],
            difficulty=0,
            timestamp=2,
        )
        chain.blocks.append(invalid)
        self.assertFalse(chain.is_valid())

    def test_median_time_past_allows_timestamp_below_parent_when_above_median(self):
        chain = Chain(difficulty=0)
        chain.add_demo_block([{"type": "note", "n": 1}], 2)
        chain.add_demo_block([{"type": "note", "n": 2}], 1000)
        block = chain.add_demo_block([{"type": "note", "n": 3}], 3)
        self.assertLess(block.timestamp, chain.blocks[-2].timestamp)
        self.assertTrue(chain.is_valid())

    def test_mining_rejects_invalid_timestamp_and_nonce(self):
        for kwargs in (
            {"timestamp": -1},
            {"timestamp": True},
            {"start_nonce": -1},
            {"start_nonce": True},
        ):
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                mine_block(
                    height=1,
                    previous_hash="0" * 64,
                    data=[],
                    difficulty=0,
                    **kwargs,
                )

    def test_invalid_difficulty_rejected(self):
        with self.assertRaises(ValueError):
            mine_block(height=0, previous_hash="0" * 64, data=[], difficulty=7)

    def test_issuance_within_cap_is_accepted(self):
        chain = Chain(difficulty=1, max_supply_units=100)
        chain.add_demo_block([{"type": "issuance", "amount_units": 40}], 2)
        chain.add_demo_block([{"type": "issuance", "amount_units": 60}], 3)
        self.assertTrue(chain.is_valid())

    def test_issuance_over_cap_is_rejected_and_chain_unchanged(self):
        chain = Chain(difficulty=1, max_supply_units=100)
        chain.add_demo_block([{"type": "issuance", "amount_units": 90}], 2)
        with self.assertRaises(ValueError):
            chain.add_demo_block([{"type": "issuance", "amount_units": 11}], 3)
        self.assertEqual(chain.tip.height, 1)
        self.assertTrue(chain.is_valid())

    def test_issuance_requires_explicit_cap(self):
        chain = Chain(difficulty=1)
        with self.assertRaises(ValueError):
            chain.add_demo_block([{"type": "issuance", "amount_units": 1}], 2)

    def test_validation_detects_replayed_chain_over_cap(self):
        chain = Chain(difficulty=1, max_supply_units=100)
        first = chain.add_demo_block([{"type": "issuance", "amount_units": 60}], 2)
        second = mine_block(height=2, previous_hash=first.block_hash,
                            data=[{"type": "issuance", "amount_units": 50}],
                            difficulty=1, timestamp=3)
        chain.blocks.append(second)
        self.assertFalse(chain.is_valid())

    def test_duplicate_and_invalid_issuance_records_are_rejected(self):
        chain = Chain(difficulty=1, max_supply_units=100)
        invalid_data = (
            [{"type": "issuance", "amount_units": 1}, {"type": "issuance", "amount_units": 1}],
            [{"type": "issuance", "amount_units": True}],
            [{"type": "issuance", "amount_units": 0}],
            [{"type": "issuance", "amount_units": -1}],
        )
        for data in invalid_data:
            with self.subTest(data=data), self.assertRaises(ValueError):
                chain.add_demo_block(data, 2)

    def test_invalid_cap_is_rejected(self):
        for cap in (0, -1, True):
            with self.subTest(cap=cap), self.assertRaises(ValueError):
                Chain(max_supply_units=cap)


class CoinbaseConsensusPrototypeTests(unittest.TestCase):
    def setUp(self):
        self.schedule = MiningRewardSchedule(
            initial_subsidy_units=100,
            halving_interval=2,
            mining_allocation_units=250,
        )

    def make_chain(self):
        return Chain(
            difficulty=1,
            max_supply_units=300,
            reward_schedule=self.schedule,
        )

    def test_valid_coinbase_within_subsidy_is_accepted(self):
        chain = self.make_chain()
        block = chain.add_demo_block(
            [coinbase_record(1, 80)],
            2,
        )
        self.assertEqual(block.height, 1)
        self.assertTrue(chain.is_valid())

    def test_block_may_forfeit_reward(self):
        chain = self.make_chain()
        chain.add_demo_block([{"type": "note"}], 2)
        self.assertTrue(chain.is_valid())

    def test_coinbase_cannot_exceed_height_subsidy(self):
        chain = self.make_chain()
        with self.assertRaises(ValueError):
            chain.add_demo_block(
                [coinbase_record(1, 101)],
                2,
            )

    def test_coinbase_cannot_exceed_remaining_mining_allocation(self):
        chain = self.make_chain()
        chain.add_demo_block(
            [coinbase_record(1, 100)], 2
        )
        chain.add_demo_block(
            [coinbase_record(2, 100, "b" * 64)], 3
        )
        with self.assertRaises(ValueError):
            chain.add_demo_block(
                [coinbase_record(3, 51, "c" * 64)], 4
            )

    def test_duplicate_coinbase_is_rejected(self):
        chain = self.make_chain()
        with self.assertRaises(ValueError):
            chain.add_demo_block([
                coinbase_record(1, 1),
                coinbase_record(1, 1, "b" * 64),
            ], 2)

    def test_coinbase_requires_valid_public_key_and_positive_outputs(self):
        invalid = (
            {"type": "coinbase", "height": 1, "outputs": []},
            {"type": "coinbase", "height": 1, "outputs": [{"owner_public_key": "bad", "amount": 1}]},
            {"type": "coinbase", "height": 1, "outputs": [{"owner_public_key": "a" * 64, "amount": True}]},
            {"type": "coinbase", "height": 1, "outputs": [{"owner_public_key": "a" * 64, "amount": 0}]},
        )
        chain = self.make_chain()
        for record in invalid:
            with self.subTest(record=record), self.assertRaises(ValueError):
                chain.add_demo_block([record], 2)

    def test_coinbase_height_and_transaction_id_are_bound_to_contents(self):
        chain = self.make_chain()
        record = coinbase_record(2, 10)
        with self.assertRaises(ValueError):
            chain.add_demo_block([record], 2)
        record = coinbase_record(1, 10)
        record["txid"] = "0" * 64
        with self.assertRaises(ValueError):
            chain.add_demo_block([record], 2)

    def test_genesis_cannot_contain_coinbase(self):
        chain = self.make_chain()
        genesis = chain.blocks[0]
        tampered = replace(
            genesis,
            data=(coinbase_record(1, 1),),
        )
        tampered = replace(tampered, block_hash=calculate_hash(tampered.hash_payload()))
        chain.blocks[0] = tampered
        self.assertFalse(chain.is_valid())

    def test_reward_schedule_disables_legacy_issuance_records(self):
        chain = self.make_chain()
        with self.assertRaises(ValueError):
            chain.add_demo_block([{"type": "issuance", "amount_units": 1}], 2)

    def test_coinbase_replay_can_reach_exact_overall_supply_cap(self):
        schedule = MiningRewardSchedule(100, 2, 250)
        chain = Chain(difficulty=1, max_supply_units=250, reward_schedule=schedule)
        chain.add_demo_block(
            [coinbase_record(1, 100)], 2
        )
        chain.add_demo_block(
            [coinbase_record(2, 100, "b" * 64)], 3
        )
        chain.add_demo_block(
            [coinbase_record(3, 50, "c" * 64)], 4
        )
        self.assertTrue(chain.is_valid())

    def test_mining_allocation_cannot_exceed_overall_cap(self):
        with self.assertRaises(ValueError):
            Chain(
                difficulty=1,
                max_supply_units=100,
                reward_schedule=MiningRewardSchedule(100, 1, 101),
            )

    def test_schedule_requires_overall_supply_cap_for_coinbase(self):
        chain = Chain(difficulty=1, reward_schedule=self.schedule)
        with self.assertRaises(ValueError):
            chain.add_demo_block(
                [coinbase_record(1, 1)], 2
            )


    def test_signed_transaction_and_fee_are_validated_in_block_replay(self):
        alice = Ed25519PrivateKey.generate()
        bob = Ed25519PrivateKey.generate()
        miner = Ed25519PrivateKey.generate()
        alice_key = public_key_hex(alice)
        bob_key = public_key_hex(bob)
        miner_key = public_key_hex(miner)
        chain = Chain(
            difficulty=1,
            max_supply_units=300,
            reward_schedule=MiningRewardSchedule(100, 2, 200),
        )
        first_reward = CoinbaseTransaction(
            1, (TxOutput(alice_key, 100),)
        )
        chain.add_demo_block([first_reward.to_record()], 2)
        payment = Transaction(
            (TxInput(OutPoint(first_reward.txid, 0)),),
            (TxOutput(bob_key, 90),),
        ).sign_input(0, alice)
        second_reward = CoinbaseTransaction(
            2, (TxOutput(miner_key, 110),)
        )
        chain.add_demo_block(
            [payment.to_record(), second_reward.to_record()], 3
        )
        self.assertTrue(chain.is_valid())
        state = chain.replay_state()
        self.assertEqual(state.balance(bob_key), 90)
        self.assertEqual(state.balance(miner_key), 110)
        self.assertEqual(state.balance(alice_key), 0)

    def test_coinbase_cannot_claim_unvalidated_or_excess_fees(self):
        alice = Ed25519PrivateKey.generate()
        bob = Ed25519PrivateKey.generate()
        miner = Ed25519PrivateKey.generate()
        chain = self.make_chain()
        first_reward = CoinbaseTransaction(
            1, (TxOutput(public_key_hex(alice), 100),)
        )
        chain.add_demo_block([first_reward.to_record()], 2)
        payment = Transaction(
            (TxInput(OutPoint(first_reward.txid, 0)),),
            (TxOutput(public_key_hex(bob), 90),),
        ).sign_input(0, alice)
        excessive_reward = CoinbaseTransaction(
            2, (TxOutput(public_key_hex(miner), 111),)
        )
        with self.assertRaises(ValueError):
            chain.add_demo_block(
                [payment.to_record(), excessive_reward.to_record()], 3
            )
        self.assertEqual(chain.tip.height, 1)
        self.assertTrue(chain.is_valid())

    def test_invalid_signature_rejects_entire_block_without_state_change(self):
        alice = Ed25519PrivateKey.generate()
        bob = Ed25519PrivateKey.generate()
        attacker = Ed25519PrivateKey.generate()
        chain = self.make_chain()
        reward = CoinbaseTransaction(1, (TxOutput(public_key_hex(alice), 100),))
        chain.add_demo_block([reward.to_record()], 2)
        payment = Transaction(
            (TxInput(OutPoint(reward.txid, 0)),),
            (TxOutput(public_key_hex(bob), 90),),
        ).sign_input(0, attacker)
        with self.assertRaises(ValueError):
            chain.add_demo_block([payment.to_record()], 3)
        state = chain.replay_state()
        self.assertEqual(state.balance(public_key_hex(alice)), 100)
        self.assertEqual(state.balance(public_key_hex(bob)), 0)

    def test_double_spend_inside_block_is_rejected(self):
        alice = Ed25519PrivateKey.generate()
        bob = Ed25519PrivateKey.generate()
        carol = Ed25519PrivateKey.generate()
        chain = self.make_chain()
        reward = CoinbaseTransaction(1, (TxOutput(public_key_hex(alice), 100),))
        chain.add_demo_block([reward.to_record()], 2)
        first = Transaction(
            (TxInput(OutPoint(reward.txid, 0)),),
            (TxOutput(public_key_hex(bob), 90),),
        ).sign_input(0, alice)
        second = Transaction(
            (TxInput(OutPoint(reward.txid, 0)),),
            (TxOutput(public_key_hex(carol), 80),),
        ).sign_input(0, alice)
        with self.assertRaises(ValueError):
            chain.add_demo_block([first.to_record(), second.to_record()], 3)
        self.assertEqual(chain.tip.height, 1)

if __name__ == "__main__":
    unittest.main()
