import unittest

from pow_consensus import POW_LIMIT
from pow_timestamp_attack_analysis import (
    simulate_timestamp_attack, summarize_honest_miner_impact,
    timestamp_attack_scenarios,
)


class TimestampAttackAnalysisTests(unittest.TestCase):
    def _run(self, offsets, blocks=81, window=10, actual=60):
        return simulate_timestamp_attack(
            blocks=blocks,
            base_target=POW_LIMIT // 256,
            window=window,
            actual_intervals=[actual] * blocks,
            timestamp_offsets=offsets,
        )

    def test_gradual_forward_drift_passes_mtp_but_eases_target(self):
        blocks, window = 81, 10
        baseline = self._run([0] * blocks, blocks, window)
        attacked = self._run([30] * blocks, blocks, window)
        for item in attacked[1:]:
            self.assertGreater(item["timestamp"], item["mtp"])
        self.assertGreater(attacked[-1]["target"], baseline[-1]["target"])

    def test_single_forward_jump_creates_a_transient_difficulty_easing(self):
        blocks, window = 41, 10
        offsets = [0] * blocks
        offsets[window] = window * 60
        baseline = self._run([0] * blocks, blocks, window)
        attacked = self._run(offsets, blocks, window)
        self.assertGreater(attacked[2 * window + 1]["target"], baseline[2 * window + 1]["target"])
        self.assertGreater(attacked[2 * window + 1]["retarget_elapsed"],
                           baseline[2 * window + 1]["retarget_elapsed"])

    def test_alternating_fast_slow_timestamps_remain_mtp_valid(self):
        blocks, window = 81, 10
        offsets = [120 if i % 2 == 0 else -120 for i in range(blocks)]
        history = self._run(offsets, blocks, window)
        for item in history[1:]:
            self.assertGreater(item["timestamp"], item["mtp"])

    def test_easing_attempt_and_honest_miner_impact_are_measured(self):
        blocks, window = 81, 10
        baseline = self._run([0] * blocks, blocks, window)
        attacked = self._run([120] * blocks, blocks, window)
        impact = summarize_honest_miner_impact(baseline, attacked)
        self.assertGreater(impact["final_target_multiplier"], 1)
        self.assertLess(impact["final_honest_interval_seconds"],
                        impact["baseline_final_honest_interval_seconds"])

    def test_scenario_factory_and_invalid_inputs(self):
        scenarios = timestamp_attack_scenarios(25, 10)
        self.assertEqual(set(scenarios), {
            "gradual_forward_drift", "single_forward_jump",
            "alternating_fast_slow", "difficulty_easing_attempt"
        })
        with self.assertRaises(ValueError):
            self._run([0], blocks=2)
        with self.assertRaises(ValueError):
            timestamp_attack_scenarios(0, 10)


if __name__ == "__main__":
    unittest.main()
