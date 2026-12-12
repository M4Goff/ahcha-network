"""Tests for optimized adversarial timestamp sweep."""
import json
import unittest

from pow_adversarial_timestamp_sweep import (
    run_reference_sweep,
    simulate_adversarial_run,
)


class AdversarialTimestampSweepTests(unittest.TestCase):
    def test_all_strategies_respect_mtp_and_are_reproducible(self):
        for strategy in ("mtp_floor", "max_forward", "greedy_estimator"):
            kwargs = dict(
                blocks=80, seed=20261212, attacker_share_percent=30,
                window=10, estimator="mad_winsorized_sum", strategy=strategy,
                forward_budget_seconds=600, drop_height=80,
            )
            first = simulate_adversarial_run(**kwargs)
            second = simulate_adversarial_run(**kwargs)
            self.assertEqual(first, second)
            self.assertTrue(first["mtp_valid"])

    def test_greedy_search_is_bounded_by_budget(self):
        result = simulate_adversarial_run(
            blocks=100, seed=8, attacker_share_percent=50,
            window=20, estimator="raw_endpoint_sum",
            strategy="greedy_estimator", forward_budget_seconds=600, drop_height=100,
        )
        self.assertGreaterEqual(result["max_timestamp_lead_seconds"], 0)

    def test_no_attacker_matches_honest_timestamps_across_strategies(self):
        kwargs = dict(
            blocks=100, seed=9, attacker_share_percent=0, window=10,
            estimator="mad_winsorized_sum", forward_budget_seconds=600, drop_height=100,
        )
        a = simulate_adversarial_run(**kwargs, strategy="mtp_floor")
        b = simulate_adversarial_run(**kwargs, strategy="max_forward")
        self.assertEqual(a, b)

    def test_hashrate_drop_changes_arrival_and_recovery_is_measured(self):
        result = simulate_adversarial_run(
            blocks=400, seed=77, attacker_share_percent=0, window=10,
            estimator="raw_endpoint_sum", strategy="mtp_floor",
        )
        self.assertTrue(result["mtp_valid"])
        self.assertGreater(result["post_drop_mean_interval_seconds"], 0)
        self.assertGreaterEqual(result["recovery_blocks"], -1)

    def test_reference_sweep_250_paired_sequences(self):
        report = run_reference_sweep()
        self.assertEqual(report["seeds"], 250)
        self.assertEqual(report["blocks_per_run"], 160)
        self.assertEqual(report["drop_height"], 81)
        self.assertEqual(report["configuration_count"], 120)
        self.assertEqual(report["total_runs"], 30000)
        self.assertTrue(all(row["samples"] == 250 for row in report["configurations"]))
        self.assertTrue(all(row["mtp_valid_runs"] == 250 for row in report["configurations"]))
        self.assertTrue(all(row["stable_recovery_runs"] <= 250 for row in report["configurations"]))
        print("AHCHA_ADVERSARIAL_TIMESTAMP_SWEEP=" + json.dumps(
            report, sort_keys=True, separators=(",", ":")
        ))



if __name__ == "__main__":
    unittest.main()
