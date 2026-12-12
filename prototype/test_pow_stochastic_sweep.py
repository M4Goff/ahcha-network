import json
import unittest

from pow_consensus import POW_LIMIT
from pow_simulation import HashrateChange
from pow_stochastic_sweep import default_hashrate_scenarios, run_seed_sweep


class StochasticSweepTests(unittest.TestCase):
    def test_default_scenarios_cover_baseline_shocks_and_recovery(self):
        scenarios = default_hashrate_scenarios()
        self.assertEqual(set(scenarios), {
            "steady", "drop_50_percent", "increase_2x", "drop_90_then_recover"
        })
        self.assertEqual(scenarios["drop_90_then_recover"][-1].start_height, 601)

    def test_paired_seed_sweep_is_reproducible_and_complete(self):
        kwargs = dict(
            seeds=(11, 22, 33),
            blocks=300,
            base_target=POW_LIMIT // 64,
            windows=(10, 20, 40),
            scenarios={
                "steady": (HashrateChange(1, 1),),
                "drop": (HashrateChange(1, 1), HashrateChange(101, 1, 2)),
            },
        )
        first = run_seed_sweep(**kwargs)
        second = run_seed_sweep(**kwargs)
        self.assertEqual(first, second)
        self.assertEqual(first["format"], "ahcha-pow-stochastic-sweep-v1")
        self.assertEqual(first["seed_count"], 3)
        self.assertEqual(set(first["windows"]), {"10", "20", "40"})
        for window in first["windows"].values():
            self.assertEqual(set(window), {"steady", "drop"})
            for result in window.values():
                self.assertEqual(result["runs"], 3)
                self.assertEqual(result["sampled_blocks"], 900)
                self.assertLessEqual(result["median_interval_seconds"],
                                     result["p90_interval_seconds"])
                self.assertLessEqual(result["p90_interval_seconds"],
                                     result["p99_interval_seconds"])
                self.assertLessEqual(result["p99_interval_seconds"],
                                     result["maximum_interval_seconds"])

    def test_same_seed_set_and_scenarios_can_be_compared_across_windows(self):
        result = run_seed_sweep(
            seeds=(2026, 2027),
            blocks=500,
            base_target=POW_LIMIT // 32,
            windows=(10, 20),
            scenarios={
                "shock": (HashrateChange(1, 1), HashrateChange(201, 1, 2))
            },
        )
        self.assertEqual(result["seeds"], [2026, 2027])
        self.assertEqual(result["windows"]["10"]["shock"]["sampled_blocks"], 1000)
        self.assertEqual(result["windows"]["20"]["shock"]["sampled_blocks"], 1000)


    def test_reference_multi_seed_sweep_report(self):
        report = run_seed_sweep(
            seeds=tuple(range(20261201, 20261213)),
            blocks=1000,
            base_target=POW_LIMIT // 64,
            windows=(10, 20, 40),
        )
        # Emit a compact, reproducible benchmark report into the CI log.
        print("AHCHA_STOCHASTIC_SWEEP_REPORT=" + json.dumps(report, sort_keys=True))
        self.assertEqual(report["seed_count"], 12)
        for window in report["windows"].values():
            self.assertEqual(set(window), {
                "steady", "drop_50_percent", "increase_2x", "drop_90_then_recover"
            })
            for scenario in window.values():
                self.assertEqual(scenario["sampled_blocks"], 12000)
                self.assertGreater(scenario["maximum_interval_seconds"], 0)

    def test_invalid_sweep_inputs_are_rejected(self):
        common = dict(blocks=10, base_target=POW_LIMIT // 2, windows=(10,))
        invalid = (
            {"seeds": (), **common},
            {"seeds": (1, 1), **common},
            {"seeds": (1,), **{**common, "windows": (0,)}},
            {"seeds": (1,), **{**common, "base_target": True}},
            {"seeds": (1,), **{**common, "blocks": True}},
            {"seeds": (1,), **{**common, "scenarios": {}}},
        )
        for kwargs in invalid:
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                run_seed_sweep(**kwargs)


if __name__ == "__main__":
    unittest.main()
