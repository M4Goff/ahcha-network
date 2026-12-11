import unittest
from dataclasses import replace

from ahcha_node import Chain, calculate_hash, mine_block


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


if __name__ == "__main__":
    unittest.main()
