import json
import unittest
from pathlib import Path

from pow_consensus import (
    MAX_TIMESPAN, MIN_TIMESPAN, POW_LIMIT, RETARGET_INTERVAL,
    TARGET_SPACING, TARGET_TIMESPAN, block_work, calculate_next_target,
    hash_meets_target, target_from_hex, target_to_hex,
)


def history(parent_height, parent_timestamp, anchor_timestamp, target):
    blocks = [
        {"height": 0, "timestamp": anchor_timestamp, "target": target}
    ]
    for height in range(1, parent_height + 1):
        timestamp = anchor_timestamp
        if height == parent_height:
            timestamp = parent_timestamp
        blocks.append({"height": height, "timestamp": timestamp, "target": target})
    return blocks


class NumericPowTests(unittest.TestCase):
    def test_constants_are_explicit(self):
        self.assertEqual(TARGET_SPACING, 60)
        self.assertEqual(RETARGET_INTERVAL, 10)
        self.assertEqual(TARGET_TIMESPAN, 600)
        self.assertEqual(MIN_TIMESPAN, 150)
        self.assertEqual(MAX_TIMESPAN, 2400)

    def test_target_hex_round_trip(self):
        for value in (1, 0x1234, POW_LIMIT):
            self.assertEqual(target_from_hex(target_to_hex(value)), value)

    def test_target_hex_rejects_noncanonical_values(self):
        for value in ("1", "G" * 64, "A" * 64, "0" * 64, None):
            with self.subTest(value=value), self.assertRaises(ValueError):
                target_from_hex(value)

    def test_hash_target_boundary_is_inclusive(self):
        target = 0x1234
        self.assertTrue(hash_meets_target(f"{target:064x}", target))
        self.assertTrue(hash_meets_target(f"{target - 1:064x}", target))
        self.assertFalse(hash_meets_target(f"{target + 1:064x}", target))

    def test_block_work_is_exact_integer(self):
        self.assertEqual(block_work(POW_LIMIT), 1)
        self.assertEqual(block_work(1), 1 << 255)

    def test_non_boundary_keeps_parent_target(self):
        target = POW_LIMIT // 16
        blocks = history(9, 1000, 400, target)
        self.assertEqual(calculate_next_target(10, blocks), target)

    def test_first_retarget_boundary_uses_ten_intervals(self):
        target = POW_LIMIT // 16
        blocks = history(10, 1000, 400, target)
        self.assertEqual(calculate_next_target(11, blocks), target)

    def test_fast_timespan_is_clamped_to_quarter(self):
        target = POW_LIMIT // 16
        blocks = history(10, 1000, 999, target)
        self.assertEqual(calculate_next_target(11, blocks), target // 4)

    def test_slow_timespan_is_clamped_to_four_times(self):
        target = POW_LIMIT // 16
        blocks = history(10, 4000, 0, target)
        self.assertEqual(calculate_next_target(11, blocks), target * 4)

    def test_target_never_exceeds_pow_limit(self):
        blocks = history(10, 4000, 0, POW_LIMIT)
        self.assertEqual(calculate_next_target(11, blocks), POW_LIMIT)

    def test_target_never_becomes_zero(self):
        blocks = history(10, 1000, 850, 1)
        self.assertEqual(calculate_next_target(11, blocks), 1)

    def test_missing_retarget_anchor_rejected(self):
        blocks = [{"height": 10, "timestamp": 1000, "target": POW_LIMIT // 16}]
        with self.assertRaises(ValueError):
            calculate_next_target(11, blocks)

    def test_invalid_parent_height_rejected(self):
        blocks = [{"height": 8, "timestamp": 1000, "target": POW_LIMIT // 16}]
        with self.assertRaises(ValueError):
            calculate_next_target(10, blocks)

    def test_invalid_target_and_bool_rejected(self):
        for target in (0, -1, POW_LIMIT + 1, True, 1.5):
            with self.subTest(target=target), self.assertRaises(ValueError):
                block_work(target)

    def test_shared_json_vectors_match_reference_calculation(self):
        vector_path = Path(__file__).resolve().parents[1] / "consensus" / "pow_retarget_vectors.json"
        vectors = json.loads(vector_path.read_text(encoding="utf-8"))
        self.assertEqual(vectors["format"], "ahcha-pow-retarget-v1-draft")
        for vector in vectors["vectors"]:
            with self.subTest(vector=vector["name"]):
                target = int(vector["parent_target_hex"], 16)
                if vector["anchor_height"] is None:
                    blocks = history(9, 1000, 400, target)
                else:
                    blocks = history(
                        vector["parent_height"],
                        vector["parent_timestamp"],
                        vector["anchor_timestamp"],
                        target,
                    )
                actual = calculate_next_target(vector["candidate_height"], blocks)
                self.assertEqual(f"{actual:064x}", vector["expected_target_hex"])

        for vector in vectors["hash_vectors"]:
            with self.subTest(vector=vector["name"]):
                self.assertEqual(
                    hash_meets_target(vector["hash_hex"], int(vector["target_hex"], 16)),
                    vector["valid"],
                )

        for vector in vectors["work_vectors"]:
            with self.subTest(vector=vector["name"]):
                self.assertEqual(
                    str(block_work(int(vector["target_hex"], 16))),
                    vector["expected_work"],
                )

    def test_parent_target_above_pow_limit_rejected(self):
        blocks = history(9, 1000, 400, POW_LIMIT)
        blocks[-1]["target"] = POW_LIMIT
        with self.assertRaises(ValueError):
            calculate_next_target(10, blocks, pow_limit=POW_LIMIT // 2)

    def test_history_rejects_duplicate_or_skipped_heights(self):
        target = POW_LIMIT // 16
        blocks = history(10, 1000, 400, target)
        blocks[5]["height"] = 4
        with self.assertRaises(ValueError):
            calculate_next_target(11, blocks)

        blocks = history(10, 1000, 400, target)
        blocks[5]["height"] = 6
        with self.assertRaises(ValueError):
            calculate_next_target(11, blocks)

    def test_history_rejects_target_above_pow_limit(self):
        blocks = history(10, 1000, 400, POW_LIMIT // 16)
        blocks[3]["target"] = POW_LIMIT
        with self.assertRaises(ValueError):
            calculate_next_target(11, blocks, pow_limit=POW_LIMIT // 2)

    def test_timestamp_bool_and_negative_rejected(self):
        for stamp in (True, -1):
            blocks = history(10, 1000, 400, POW_LIMIT // 16)
            blocks[-1]["timestamp"] = stamp
            with self.subTest(stamp=stamp), self.assertRaises(ValueError):
                calculate_next_target(11, blocks)


if __name__ == "__main__":
    unittest.main()
