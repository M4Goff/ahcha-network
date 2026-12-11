import unittest

from ahcha_node import Chain, mine_block
from chain_manager import ChainManager


class ChainManagerTests(unittest.TestCase):
    def setUp(self):
        self.chain = Chain(difficulty=0)
        self.manager = ChainManager(self.chain, max_retained_blocks=100)

    def branch_block(self, parent, value, timestamp):
        return mine_block(
            height=parent.height + 1,
            previous_hash=parent.block_hash,
            data=[{"type": "branch", "value": value}],
            difficulty=0,
            timestamp=timestamp,
        )

    def test_accepts_and_stores_valid_side_branch_without_switching(self):
        first = self.chain.add_demo_block([{"type": "main", "n": 1}], 2)
        side = self.branch_block(self.chain.blocks[0], "side", 2)
        result = self.manager.add_block(side)
        self.assertTrue(result.accepted)
        self.assertFalse(result.active_chain_changed)
        self.assertEqual(self.manager.chain.tip.block_hash, first.block_hash)
        self.assertEqual(self.manager.get_block(side.block_hash), side)

    def test_switches_to_branch_with_more_cumulative_work(self):
        old_first = self.chain.add_demo_block([{"type": "main", "n": 1}], 2)
        old_second = self.chain.add_demo_block([{"type": "main", "n": 2}], 3)
        side_first = self.branch_block(self.chain.blocks[0], "side-1", 2)
        self.manager.add_block(side_first)
        side_second = self.branch_block(side_first, "side-2", 3)
        result = self.manager.add_block(side_second)
        self.assertTrue(result.active_chain_changed)
        self.assertEqual(result.reorg_depth, 2)
        self.assertEqual(self.manager.chain.tip.block_hash, side_second.block_hash)
        self.assertTrue(self.manager.chain.is_valid())
        self.assertNotEqual(self.manager.chain.tip.block_hash, old_second.block_hash)

    def test_equal_work_uses_deterministic_tip_hash_tiebreak(self):
        first = self.branch_block(self.chain.tip, "a", 2)
        second = self.branch_block(self.chain.tip, "b", 2)
        chosen = max(first.block_hash, second.block_hash)
        self.manager.add_block(first)
        self.manager.add_block(second)
        self.assertEqual(self.manager.chain.tip.block_hash, chosen)

    def test_rejects_unknown_parent_and_wrong_height(self):
        unknown = mine_block(
            height=1, previous_hash="f" * 64, data=[], difficulty=0, timestamp=2
        )
        with self.assertRaisesRegex(ValueError, "unknown parent"):
            self.manager.add_block(unknown)
        wrong_height = mine_block(
            height=2, previous_hash=self.chain.tip.block_hash,
            data=[], difficulty=0, timestamp=2,
        )
        with self.assertRaisesRegex(ValueError, "height"):
            self.manager.add_block(wrong_height)

    def test_rejects_invalid_block_without_mutating_active_chain_or_store(self):
        valid = self.branch_block(self.chain.tip, "valid", 2)
        from dataclasses import replace
        bad = replace(valid, nonce=valid.nonce + 1)
        with self.assertRaisesRegex(ValueError, "consensus validation"):
            self.manager.add_block(bad)
        self.assertEqual(self.manager.retained_block_count, 1)
        self.assertEqual(len(self.manager.chain.blocks), 1)

    def test_enforces_storage_and_reorg_safety_limits(self):
        limited = ChainManager(
            self.chain, max_retained_blocks=2, max_reorg_depth=1
        )
        main1 = self.chain.add_demo_block([{"type": "main"}], 2)
        # The manager has its own original one-block chain snapshot.
        side1 = self.branch_block(self.chain.blocks[0], "side", 2)
        limited.add_block(side1)
        side2 = self.branch_block(side1, "side-2", 3)
        with self.assertRaisesRegex(ValueError, "storage limit"):
            limited.add_block(side2)

    def test_locator_and_block_range_follow_active_chain(self):
        self.chain.add_demo_block([{"type": "a"}], 2)
        self.chain.add_demo_block([{"type": "b"}], 3)
        self.assertEqual(self.manager.locator()[-1], self.chain.blocks[0].block_hash)
        blocks = self.manager.blocks_after([self.chain.blocks[0].block_hash], 10)
        self.assertEqual(len(blocks), 2)


if __name__ == "__main__":
    unittest.main()
