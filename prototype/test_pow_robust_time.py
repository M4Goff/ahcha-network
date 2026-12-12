"""Tests for shared robust-estimator vectors and edge cases."""
from __future__ import annotations

import json
from pathlib import Path
import unittest

from pow_robust_time import estimate_elapsed


ROOT = Path(__file__).resolve().parents[1]
VECTORS = ROOT / "consensus" / "pow_robust_time_vectors.json"


class RobustTimeEstimatorTests(unittest.TestCase):
    def test_shared_vectors(self):
        data = json.loads(VECTORS.read_text(encoding="utf-8"))
        self.assertEqual(data["format"], "ahcha-pow-robust-time-vectors-v1")
        for vector in data["vectors"]:
            with self.subTest(vector=vector["name"]):
                self.assertEqual(
                    estimate_elapsed(vector["signed_intervals_seconds"]),
                    vector["expected_estimates_seconds"],
                )

    def test_interior_timestamp_impulse_cancels_in_raw_endpoint_sum(self):
        nominal = [60] * 10
        impulse = [60, 60, 360, -240, 60, 60, 60, 60, 60, 60]
        self.assertEqual(sum(nominal), sum(impulse))
        self.assertEqual(estimate_elapsed(nominal)["raw_endpoint_sum"],
                         estimate_elapsed(impulse)["raw_endpoint_sum"])
        self.assertEqual(estimate_elapsed(nominal)["median_rate_scaled"],
                         estimate_elapsed(impulse)["median_rate_scaled"])

    def test_sequential_bias_affects_all_estimators(self):
        result = estimate_elapsed([90] * 10)
        self.assertEqual(set(result.values()), {900})

    def test_single_long_gap_tradeoff_is_explicit(self):
        result = estimate_elapsed([60] * 9 + [3600])
        self.assertEqual(result["raw_endpoint_sum"], 4140)
        self.assertEqual(result["median_rate_scaled"], 600)
        self.assertEqual(result["trimmed_mean_scaled"], 600)

    def test_rejects_empty_non_integer_and_boolean_inputs(self):
        for values in ([], [1, True], [1, 2.0]):
            with self.subTest(values=values):
                with self.assertRaises(ValueError):
                    estimate_elapsed(values)


if __name__ == "__main__":
    unittest.main()
