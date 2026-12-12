"""Tests for the bounded-influence stochastic comparison sweep."""
import json
import unittest

from pow_bounded_influence_sweep import (
    run_bounded_influence_sweep,
    run_movement_cap_sweep,
    simulate_bounded_sweep_run,
)


class BoundedInfluenceSweepTests(unittest.TestCase):
    def test_strategies_are_reproducible_and_mtp_valid(self):
        for strategy in ("mtp_floor", "forward_bias_120", "max_forward_600"):
            kwargs = dict(
                blocks=100, seed=20261212, attacker_share_percent=50,
                window=10, estimator="bounded_influence",
                strategy=strategy, drop_height=80,
            )
            first = simulate_bounded_sweep_run(**kwargs)
            second = simulate_bounded_sweep_run(**kwargs)
            self.assertEqual(first, second)
            self.assertTrue(first["mtp_valid"])

    def test_honest_control_has_no_attacker_blocks(self):
        result = simulate_bounded_sweep_run(
            blocks=100, seed=9, attacker_share_percent=0,
            window=10, estimator="bounded_influence",
            strategy="honest", drop_height=80,
        )
        self.assertEqual(result["attacker_blocks"], 0)
        self.assertTrue(result["mtp_valid"])

    def test_hashrate_drop_produces_measurable_recovery_metrics(self):
        result = simulate_bounded_sweep_run(
            blocks=160, seed=77, attacker_share_percent=0,
            window=10, estimator="bounded_influence",
            strategy="honest", drop_height=81,
        )
        self.assertGreater(result["post_drop_mean_interval_seconds"], 0)
        self.assertGreaterEqual(result["recovery_blocks"], -1)
        self.assertGreaterEqual(result["sustained_recovery_blocks"], -1)
        if result["sustained_recovery_blocks"] >= 0:
            self.assertTrue(result["final_target_in_recovery_band"])

    def test_all_estimators_accept_signed_timestamp_differences(self):
        for estimator in (
            "raw_endpoint_sum", "median_rate_scaled",
            "trimmed_mean_scaled", "mad_winsorized_sum",
            "bounded_influence",
        ):
            result = simulate_bounded_sweep_run(
                blocks=100, seed=123, attacker_share_percent=50,
                window=10, estimator=estimator,
                strategy="mtp_floor", drop_height=80,
            )
            self.assertTrue(result["mtp_valid"])


    def test_movement_cap_sensitivity_reference_sweep(self):
        report = run_movement_cap_sweep()
        self.assertEqual(report["seeds"], 250)
        self.assertEqual(report["configuration_count"], 36)
        self.assertEqual(report["total_runs"], 9000)
        self.assertTrue(all(row["samples"] == 250 for row in report["configurations"]))
        self.assertTrue(all(row["sustained_recovery_runs"] <= 250 for row in report["configurations"]))
        print("AHCHA_MOVEMENT_CAP_SWEEP=" + json.dumps(
            report, sort_keys=True, separators=(",", ":")
        ))

    def test_reference_sweep_contract(self):
        report = run_bounded_influence_sweep()
        self.assertEqual(report["seeds"], 250)
        self.assertEqual(report["blocks_per_run"], 160)
        self.assertEqual(report["drop_height"], 81)
        self.assertEqual(report["configuration_count"], 150)
        self.assertEqual(report["total_runs"], 37500)
        self.assertTrue(all(row["samples"] == 250 for row in report["configurations"]))
        self.assertTrue(all(row["mtp_valid_runs"] == 250 for row in report["configurations"]))
        self.assertTrue(all(row["stable_recovery_runs"] <= 250 for row in report["configurations"]))
        self.assertTrue(all(row["sustained_recovery_runs"] <= row["stable_recovery_runs"] for row in report["configurations"]))
        self.assertTrue(all(row["final_target_in_band_runs"] <= 250 for row in report["configurations"]))
        print("AHCHA_BOUNDED_INFLUENCE_SWEEP=" + json.dumps(
            report, sort_keys=True, separators=(",", ":")
        ))


if __name__ == "__main__":
    unittest.main()
