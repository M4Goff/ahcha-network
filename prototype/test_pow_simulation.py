import unittest

from pow_consensus import POW_LIMIT, TARGET_SPACING
from pow_simulation import HashrateChange, simulate, summarize


class PowSimulationTests(unittest.TestCase):
    def test_steady_hashrate_keeps_sixty_second_blocks(self):
        history = simulate(blocks=30, base_target=POW_LIMIT // 16)
        self.assertEqual(summarize(history)["average_seconds_per_block"], TARGET_SPACING)
        self.assertEqual(len({block["target"] for block in history[1:]}), 1)

    def test_double_hashrate_is_compensated_after_retarget(self):
        history = simulate(blocks=40, base_target=POW_LIMIT // 16,
                           hashrate_changes=[HashrateChange(1, 2)])
        self.assertEqual(history[10]["target"], POW_LIMIT // 16)
        self.assertEqual(history[11]["target"], POW_LIMIT // 32)
        # Integer-second ceiling plus floor-rounded target can add one second
        # per block in this deliberately deterministic expected-time model.
        self.assertEqual(history[20]["timestamp"] - history[10]["timestamp"], 610)
        self.assertEqual(history[21]["timestamp"] - history[20]["timestamp"], 60)

    def test_half_hashrate_is_compensated_after_retarget(self):
        base = POW_LIMIT // 64
        history = simulate(blocks=40, base_target=base,
                           hashrate_changes=[HashrateChange(1, 1, 2)])
        self.assertEqual(history[11]["target"], base * 2)
        self.assertEqual(history[21]["target"], base * 2)

    def test_hashrate_change_is_not_applied_before_its_height(self):
        history = simulate(blocks=30, base_target=POW_LIMIT // 64,
                           hashrate_changes=[HashrateChange(1, 1),
                                             HashrateChange(11, 2)])
        self.assertEqual(history[11]["target"], POW_LIMIT // 64)
        self.assertEqual(history[21]["target"], POW_LIMIT // 128)

    def test_timestamp_bias_changes_diagnostic_retarget(self):
        base = POW_LIMIT // 64
        neutral = simulate(blocks=11, base_target=base)
        biased = simulate(blocks=11, base_target=base, timestamp_bias_per_block=10)
        self.assertGreater(biased[11]["target"], neutral[11]["target"])

    def test_invalid_simulation_inputs_rejected(self):
        cases = (
            {"blocks": 0, "base_target": 1},
            {"blocks": 2, "base_target": True},
            {"blocks": 2, "base_target": 1, "hashrate_changes": []},
            {"blocks": 2, "base_target": 1,
             "hashrate_changes": [HashrateChange(1, 0)]},
        )
        for kwargs in cases:
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                simulate(**kwargs)


if __name__ == "__main__":
    unittest.main()
