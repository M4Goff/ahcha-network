import json
import unittest
from pathlib import Path

from pow_consensus import POW_LIMIT
from pow_retarget_experiments import (
    calculate_experimental_target, simulate_explicit_intervals,
)


class RetargetExperimentTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        path = Path(__file__).resolve().parents[1] / "consensus" / "pow_retarget_experiment_vectors.json"
        cls.vectors = json.loads(path.read_text(encoding="utf-8"))

    def test_shared_vectors(self):
        self.assertEqual(self.vectors["format"], "ahcha-pow-retarget-experiments-v1")
        for vector in self.vectors["vectors"]:
            with self.subTest(vector=vector["name"]):
                history = simulate_explicit_intervals(
                    base_target=int(self.vectors["parameters"]["base_target_hex"], 16),
                    intervals=vector["intervals_seconds"],
                    window=vector["window"],
                    min_elapsed_factor=vector["min_elapsed_factor"],
                    max_elapsed_factor=vector["max_elapsed_factor"],
                    max_target_change_factor=vector["max_target_change_factor"],
                )
                for height, expected in vector["expected_targets"].items():
                    self.assertEqual(history[int(height)]["target"], int(expected, 16))

    def test_window_lengths_delay_response_but_reduce_single_window_noise(self):
        base = POW_LIMIT // 16
        # First 10 intervals are nominal; then 20 intervals are twice as long.
        intervals = [60] * 10 + [120] * 50
        targets = {}
        for window in (10, 20):
            history = simulate_explicit_intervals(
                base_target=base, intervals=intervals, window=window,
                max_target_change_factor=2,
            )
            targets[window] = history[-1]["target"]
        history_40 = simulate_explicit_intervals(
            base_target=base, intervals=[60] * 10 + [120] * 50,
            window=40, max_target_change_factor=2,
        )
        targets[40] = history_40[-1]["target"]
        self.assertGreater(targets[10], targets[20])
        self.assertGreater(targets[20], targets[40])

    def test_per_period_change_cap_limits_fourfold_raw_adjustment(self):
        base = POW_LIMIT // 16
        bounded = calculate_experimental_target(
            parent_target=base, elapsed_seconds=2400, window=10,
            max_elapsed_factor=4, max_target_change_factor=2,
        )
        self.assertEqual(bounded, base * 2)

    def test_long_gap_is_not_silently_rejected_and_is_bounded(self):
        base = POW_LIMIT // 16
        target = calculate_experimental_target(
            parent_target=base, elapsed_seconds=3600, window=10,
            max_elapsed_factor=4, max_target_change_factor=2,
        )
        self.assertEqual(target, base * 2)

    def test_extreme_fast_window_is_bounded_by_change_cap(self):
        base = POW_LIMIT // 16
        target = calculate_experimental_target(
            parent_target=base, elapsed_seconds=1, window=10,
            min_elapsed_factor=4, max_target_change_factor=2,
        )
        self.assertEqual(target, base // 2)

    def test_target_limits_are_respected(self):
        self.assertEqual(calculate_experimental_target(
            parent_target=POW_LIMIT, elapsed_seconds=2400, window=10,
            max_target_change_factor=4,
        ), POW_LIMIT)
        self.assertGreaterEqual(calculate_experimental_target(
            parent_target=1, elapsed_seconds=1, window=10,
            min_elapsed_factor=4,
        ), 1)

    def test_invalid_inputs_rejected(self):
        for kwargs in (
            {"parent_target": True, "elapsed_seconds": 60, "window": 10},
            {"parent_target": 1, "elapsed_seconds": -1, "window": 10},
            {"parent_target": 1, "elapsed_seconds": 60, "window": 0},
            {"parent_target": 1, "elapsed_seconds": 60, "window": 10,
             "max_target_change_factor": True},
        ):
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                calculate_experimental_target(**kwargs)


if __name__ == "__main__":
    unittest.main()
