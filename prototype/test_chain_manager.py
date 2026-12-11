import unittest
from dataclasses import replace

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

    def add_active(self, value, timestamp):
        block = mine_block(
            height=self.manager.chain.tip.height + 1,
            previous_hash=self.manager.chain.tip.block_hash,
            data=[{"type": "main", "value": value}],
            difficulty=0,
            timestamp=timestamp,
        )
        self.manager.add_block(block)
        return block

    def test_stores_shorter_valid_side_branch_without_switching(self):
        self.add_active("main-1", 2)
        self.add_active("main-2", 3)
        genesis = self.manager.chain.blocks[0]
        side = self.branch_block(genesis, "side", 2)
        result = self.manager.add_block(side)
        self.assertTrue(result.accepted)
        self.assertFalse(result.active_chain_changed)
        self.assertEqual(self.manager.chain.tip.height, 2)
        self.assertEqual(self.manager.get_block(side.block_hash), side)

    def test_switches_to_branch_with_more_cumulative_work(self):
        self.add_active("main-1", 2)
        self.add_active("main-2", 3)
        genesis = self.manager.chain.blocks[0]
        side_first = self.branch_block(genesis, "side-1", 2)
        self.manager.add_block(side_first)
        side_second = self.branch_block(side_first, "side-2", 3)
        self.manager.add_block(side_second)
        side_third = self.branch_block(side_second, "side-3", 4)
        self.manager.add_block(side_third)
        self.assertEqual(self.manager.chain.tip.block_hash, side_third.block_hash)
        self.assertTrue(self.manager.chain.is_valid())

    def test_reorg_reports_detached_and_attached_blocks(self):
        genesis = self.manager.chain.tip
        candidate_a = self.branch_block(genesis, "main-choice-a", 2)
        candidate_b = self.branch_block(genesis, "main-choice-b", 2)
        main_first, side_first = sorted(
            (candidate_a, candidate_b),
            key=lambda block: block.block_hash,
            reverse=True,
        )
        self.manager.add_block(main_first)
        main_second = self.branch_block(main_first, "main-second", 3)
        self.manager.add_block(main_second)
        self.manager.add_block(side_first)

        side_second = None
        for index in range(100):
            candidate = self.branch_block(side_first, f"side-second-{index}", 3)
            if candidate.block_hash < main_second.block_hash:
                side_second = candidate
                break
        self.assertIsNotNone(side_second)
        self.manager.add_block(side_second)
        side_third = self.branch_block(side_second, "side-third", 4)
        update = self.manager.add_block(side_third)

        self.assertTrue(update.active_chain_changed)
        self.assertEqual(update.reorg_depth, 2)
        self.assertEqual(
            [block.block_hash for block in update.disconnected_blocks],
            [main_first.block_hash, main_second.block_hash],
        )
        self.assertEqual(
            [block.block_hash for block in update.connected_blocks],
            [side_first.block_hash, side_second.block_hash, side_third.block_hash],
        )

    def test_equal_work_uses_deterministic_tip_hash_tiebreak(self):
        genesis = self.manager.chain.tip
        first = self.branch_block(genesis, "a", 2)
        second = self.branch_block(genesis, "b", 2)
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
            height=2, previous_hash=self.manager.chain.tip.block_hash,
            data=[], difficulty=0, timestamp=2,
        )
        with self.assertRaisesRegex(ValueError, "height"):
            self.manager.add_block(wrong_height)

    def test_rejects_invalid_block_without_mutating_state(self):
        valid = self.branch_block(self.manager.chain.tip, "valid", 2)
        bad = replace(valid, nonce=valid.nonce + 1)
        with self.assertRaisesRegex(ValueError, "consensus validation"):
            self.manager.add_block(bad)
        self.assertEqual(self.manager.retained_block_count, 1)
        self.assertEqual(len(self.manager.chain.blocks), 1)

    def test_enforces_storage_and_reorg_safety_limits(self):
        limited = ChainManager(
            self.chain, max_retained_blocks=2, max_reorg_depth=1
        )
        side1 = self.branch_block(limited.chain.tip, "side", 2)
        limited.add_block(side1)
        side2 = self.branch_block(side1, "side-2", 3)
        with self.assertRaisesRegex(ValueError, "storage limit"):
            limited.add_block(side2)

    def test_rejects_reorganization_beyond_local_safety_limit(self):
        limited = ChainManager(
            Chain(difficulty=0),
            max_retained_blocks=100,
            max_reorg_depth=1,
        )
        genesis = limited.chain.tip
        main_first = self.branch_block(genesis, "main-first", 2)
        limited.add_block(main_first)
        main_second = self.branch_block(main_first, "main-second", 3)
        limited.add_block(main_second)

        side_first = None
        for index in range(100):
            candidate = self.branch_block(genesis, f"side-first-{index}", 2)
            if candidate.block_hash < main_first.block_hash:
                side_first = candidate
                break
        self.assertIsNotNone(side_first)
        limited.add_block(side_first)

        side_second = None
        for index in range(100):
            candidate = self.branch_block(side_first, f"side-second-{index}", 3)
            if candidate.block_hash < main_second.block_hash:
                side_second = candidate
                break
        self.assertIsNotNone(side_second)
        limited.add_block(side_second)

        side_third = self.branch_block(side_second, "side-third", 4)
        with self.assertRaisesRegex(ValueError, "safety limit"):
            limited.add_block(side_third)
        self.assertEqual(limited.chain.tip.block_hash, main_second.block_hash)
        self.assertIsNone(limited.get_block(side_third.block_hash))

    def test_locator_and_block_range_follow_active_chain(self):
        self.add_active("a", 2)
        self.add_active("b", 3)
        self.assertEqual(self.manager.locator()[-1], self.manager.chain.blocks[0].block_hash)
        blocks = self.manager.blocks_after([self.manager.chain.blocks[0].block_hash], 10)
        self.assertEqual(len(blocks), 2)


if __name__ == "__main__":
    unittest.main()
