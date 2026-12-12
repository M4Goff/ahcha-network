"""Tests for mixed-producer timestamp and hashrate experiments."""
import unittest

from pow_consensus import POW_LIMIT
from pow_mixed_timestamp_experiment import (
    recovery_blocks_after_hashrate_drop,
    simulate_mixed_producers,
    summarize_mixed_run,
)


class MixedTimestampExperimentTests(unittest.TestCase):
    def test_reproducible_and_mtp_valid_for_each_attacker_share(self):
        for share in (10, 30, 50):
            first = simulate_mixed_producers(
                blocks=500, seed=20261212, attacker_share_percent=share,
                attacker_forward_bias_seconds=300,
            )
            second = simulate_mixed_producers(
                blocks=500, seed=20261212, attacker_share_percent=share,
                attacker_forward_bias_seconds=300,
            )
            self.assertEqual(first, second)
            self.assertEqual(summarize_mixed_run(first, POW_LIMIT // 64)["mtp_valid"], 1)
            self.assertLessEqual(
                abs(summarize_mixed_run(first, POW_LIMIT // 64)["attacker_blocks"] / 500
                    - share / 100), 0.08
            )

    def test_zero_attacker_bias_matches_honest_producer_timestamps(self):
        honest = simulate_mixed_producers(
            blocks=300, seed=7, attacker_share_percent=0,
        )
        nominal = simulate_mixed_producers(
            blocks=300, seed=7, attacker_share_percent=50,
            attacker_forward_bias_seconds=0,
        )
        self.assertEqual([r["timestamp"] for r in honest],
                         [r["timestamp"] for r in nominal])

    def test_forward_bias_creates_lead_and_changes_targets(self):
        baseline = simulate_mixed_producers(
            blocks=500, seed=20261212, attacker_share_percent=0,
        )
        attacked = simulate_mixed_producers(
            blocks=500, seed=20261212, attacker_share_percent=50,
            attacker_forward_bias_seconds=300,
        )
        base_summary = summarize_mixed_run(baseline, POW_LIMIT // 64)
        attack_summary = summarize_mixed_run(attacked, POW_LIMIT // 64)
        self.assertGreater(attack_summary["maximum_timestamp_lead_seconds"], 0)
        self.assertNotEqual(
            base_summary["final_target_multiplier_mad_winsorized_sum"],
            attack_summary["final_target_multiplier_mad_winsorized_sum"],
        )

    def test_hashrate_drop_recovery_metric(self):
        history = simulate_mixed_producers(
            blocks=800, seed=99, attacker_share_percent=0,
            hashrate_changes=((1, 1, 1), (201, 1, 2)),
        )
        result = recovery_blocks_after_hashrate_drop(
            history, base_target=POW_LIMIT // 64, target_spacing=60,
            drop_height=201,
        )
        self.assertGreaterEqual(result, -1)

    def test_rejects_invalid_inputs(self):
        with self.assertRaises(ValueError):
            simulate_mixed_producers(blocks=10, seed=1, attacker_share_percent=101)


if __name__ == "__main__":
    unittest.main()
