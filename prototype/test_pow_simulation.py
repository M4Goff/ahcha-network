import json
import unittest
from pathlib import Path

from pow_consensus import POW_LIMIT, TARGET_SPACING
from pow_simulation import (HashrateChange, simulate, simulate_mtp_compliant_forward_drift, summarize)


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

    def test_mtp_compliant_forward_timestamp_drift_shared_vectors(self):
        vector_path = Path(__file__).resolve().parents[1] / "consensus" / "pow_timestamp_attack_vectors.json"
        vectors = json.loads(vector_path.read_text(encoding="utf-8"))
        self.assertEqual(vectors["format"], "ahcha-pow-mtp-timestamp-stress-v1-draft")
        for vector in vectors["vectors"]:
            with self.subTest(vector=vector["name"]):
                history = simulate_mtp_compliant_forward_drift(
                    blocks=vector["blocks"],
                    base_target=int(vector["base_target_hex"], 16),
                    timestamp_advance_per_block=vector["timestamp_advance_per_block"],
                )
                self.assertEqual(history[10]["target"], int(vector["base_target_hex"], 16))
                self.assertEqual(history[11]["target"], int(vector["height_11_target_hex"], 16))
                self.assertEqual(history[21]["target"], int(vector["height_21_target_hex"], 16))
                for height in range(1, len(history)):
                    previous = sorted(item["timestamp"] for item in history[max(0, height - 11):height])
                    median = previous[len(previous) // 2]
                    self.assertGreater(history[height]["timestamp"], median)

    def test_mtp_drift_simulation_rejects_invalid_inputs(self):
        for kwargs in (
            {"blocks": 0, "base_target": 1, "timestamp_advance_per_block": 1},
            {"blocks": 2, "base_target": True, "timestamp_advance_per_block": 1},
            {"blocks": 2, "base_target": 1, "timestamp_advance_per_block": 0},
            {"blocks": 2, "base_target": 1, "timestamp_advance_per_block": True},
        ):
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                simulate_mtp_compliant_forward_drift(**kwargs)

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
