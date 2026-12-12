import unittest

from pow_consensus import POW_LIMIT
from pow_simulation import HashrateChange
from pow_stochastic_simulation import simulate_stochastic, summarize_stochastic


class StochasticPowSimulationTests(unittest.TestCase):
    def test_seeded_run_is_reproducible(self):
        kwargs = dict(blocks=500, base_target=POW_LIMIT // 16,
                      seed=20261212, window=10)
        self.assertEqual(simulate_stochastic(**kwargs), simulate_stochastic(**kwargs))

    def test_exponential_arrivals_have_reasonable_long_run_mean(self):
        history = simulate_stochastic(
            blocks=5000, base_target=POW_LIMIT // 16,
            seed=20261212, window=10,
            max_target_change_factor=2,
        )
        summary = summarize_stochastic(history)
        self.assertGreater(summary["mean_seconds"], 48)
        self.assertLess(summary["mean_seconds"], 72)

    def test_hashrate_drop_and_growth_are_simulated(self):
        base = POW_LIMIT // 64
        drop = simulate_stochastic(
            blocks=600, base_target=base, seed=77, window=20,
            hashrate_changes=[HashrateChange(1, 1), HashrateChange(201, 1, 2)],
        )
        growth = simulate_stochastic(
            blocks=600, base_target=base, seed=77, window=20,
            hashrate_changes=[HashrateChange(1, 1), HashrateChange(201, 2)],
        )
        self.assertNotEqual(drop[-1]["target"], growth[-1]["target"])
        self.assertGreater(drop[-1]["target"], growth[-1]["target"])

    def test_window_comparison_is_seeded_and_runs(self):
        base = POW_LIMIT // 32
        results = {}
        for window in (10, 20, 40):
            history = simulate_stochastic(
                blocks=1200, base_target=base, seed=12345, window=window,
                hashrate_changes=[HashrateChange(1, 1), HashrateChange(401, 1, 2)],
            )
            results[window] = summarize_stochastic(history)
        self.assertEqual(set(results), {10, 20, 40})
        self.assertTrue(all(item["blocks"] == 1200 for item in results.values()))
        self.assertTrue(all(item["max_interval_seconds"] >= item["median_seconds"]
                            for item in results.values()))

    def test_long_gap_tail_is_measured_not_discarded(self):
        history = simulate_stochastic(
            blocks=10000, base_target=POW_LIMIT // 16,
            seed=999, window=10,
        )
        summary = summarize_stochastic(history)
        self.assertGreater(summary["p90_seconds"], summary["median_seconds"])
        self.assertGreaterEqual(summary["max_interval_seconds"], summary["p90_seconds"])

    def test_severe_hashrate_drop_then_recovery_reverses_target_pressure(self):
        base = POW_LIMIT // 64
        history = simulate_stochastic(
            blocks=1000, base_target=base, seed=20261212, window=20,
            hashrate_changes=[
                HashrateChange(1, 1),
                HashrateChange(201, 1, 10),
                HashrateChange(601, 1),
            ],
        )
        # During the prolonged 90% hash-rate loss, target must become easier.
        self.assertGreater(history[601]["target"], base)
        # After the original hash rate returns, later retargets must tighten it.
        self.assertLess(history[1000]["target"], history[601]["target"])

    def test_long_gap_statistics_under_severe_hashrate_loss(self):
        history = simulate_stochastic(
            blocks=1000, base_target=POW_LIMIT // 64,
            seed=424242, window=20,
            hashrate_changes=[HashrateChange(1, 1), HashrateChange(201, 1, 20)],
        )
        summary = summarize_stochastic(history)
        self.assertGreater(summary["max_interval_seconds"], 60 * 5)
        self.assertGreater(summary["mean_seconds"], 60)

    def test_invalid_inputs_rejected(self):
        cases = (
            {"blocks": 0, "base_target": 1, "seed": 1, "window": 10},
            {"blocks": 2, "base_target": True, "seed": 1, "window": 10},
            {"blocks": 2, "base_target": 1, "seed": True, "window": 10},
            {"blocks": 2, "base_target": 1, "seed": 1, "window": 0},
            {"blocks": 2, "base_target": 1, "seed": 1, "window": 10,
             "hashrate_changes": []},
        )
        for kwargs in cases:
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                simulate_stochastic(**kwargs)


if __name__ == "__main__":
    unittest.main()
