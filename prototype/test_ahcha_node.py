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
        chain.blocks[1] = replace(
            original, data=({"type": "note", "text": "tampered"},)
        )
        self.assertFalse(chain.is_valid())

    def test_detects_broken_link(self):
        chain = Chain(difficulty=1)
        chain.add_demo_block([{"type": "note"}], 2)
        original = chain.blocks[1]
        chain.blocks[1] = replace(original, previous_hash="f" * 64)
        self.assertFalse(chain.is_valid())

    def test_canonical_hash_is_stable(self):
        self.assertEqual(
            calculate_hash({"b": 2, "a": 1}),
            calculate_hash({"a": 1, "b": 2}),
        )

    def test_invalid_difficulty_rejected(self):
        with self.assertRaises(ValueError):
            mine_block(
                height=0, previous_hash="0" * 64, data=[], difficulty=7
            )


if __name__ == "__main__":
    unittest.main()
