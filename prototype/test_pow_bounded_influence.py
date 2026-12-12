"""Tests for the analysis-only bounded-influence time estimator."""
import unittest

from pow_bounded_influence import estimate_bounded_window_elapsed


class BoundedInfluenceTests(unittest.TestCase):
    def test_nominal_window_is_unchanged(self):
        result = estimate_bounded_window_elapsed([60] * 10)
        self.assertEqual(result["estimated_elapsed"], 600)

    def test_single_long_gap_has_bounded_influence_but_is_not_rejected(self):
        result = estimate_bounded_window_elapsed([60] * 9 + [3600])
        self.assertEqual(result["raw_sum"], 4140)
        self.assertEqual(result["per_block_bounded_sum"], 780)
        self.assertEqual(result["estimated_elapsed"], 780)

    def test_per_block_forward_influence_is_capped(self):
        result = estimate_bounded_window_elapsed([660] * 10)
        self.assertEqual(result["estimated_elapsed"], 1200)

    def test_per_block_underreporting_is_floored(self):
        result = estimate_bounded_window_elapsed([0] * 10)
        self.assertEqual(result["estimated_elapsed"], 300)

    def test_fifty_percent_mtp_floor_attack_has_bounded_single_window_effect(self):
        result = estimate_bounded_window_elapsed([1] * 5 + [60] * 5)
        self.assertEqual(result["estimated_elapsed"], 375)
        self.assertGreaterEqual(result["estimated_elapsed"], 300)
        self.assertLessEqual(result["estimated_elapsed"], 1200)

    def test_fifty_percent_sequential_forward_bias_hits_window_cap(self):
        result = estimate_bounded_window_elapsed([120] * 10)
        self.assertEqual(result["estimated_elapsed"], 1200)

    def test_no_hard_timestamp_ceiling_and_no_carried_credit(self):
        short = estimate_bounded_window_elapsed([60] * 9 + [3600])
        huge = estimate_bounded_window_elapsed([60] * 9 + [360000])
        self.assertEqual(short["estimated_elapsed"], huge["estimated_elapsed"])
        self.assertEqual(huge["raw_sum"], 360540)

    def test_rejects_invalid_inputs(self):
        for intervals in ([], [60, True], [60, 1.5]):
            with self.subTest(intervals=intervals):
                with self.assertRaises(ValueError):
                    estimate_bounded_window_elapsed(intervals)
        with self.assertRaises(ValueError):
            estimate_bounded_window_elapsed([60], target_spacing=0)


if __name__ == "__main__":
    unittest.main()
