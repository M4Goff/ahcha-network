import unittest

from pow_consensus import POW_LIMIT
from pow_timestamp_policy_analysis import (
    simulate_mtp_endpoint_retarget,
    simulate_mtp_relative_timestamp_cap,
    validate_mtp_relative_timestamp_cap,
)


class PowTimestampPolicyAnalysisTests(unittest.TestCase):
    def test_mtp_endpoint_retarget_does_not_stop_smooth_forward_drift(self):
        base = POW_LIMIT // 256
        nominal = simulate_mtp_endpoint_retarget(
            blocks=31, base_target=base, timestamp_advance_per_block=60)
        biased = simulate_mtp_endpoint_retarget(
            blocks=31, base_target=base, timestamp_advance_per_block=120)
        self.assertEqual(nominal[11]["target"], base)
        self.assertEqual(nominal[21]["target"], base)
        self.assertEqual(nominal[31]["target"], base)
        self.assertEqual(biased[11]["target"], base * 2)
        self.assertEqual(biased[21]["target"], base * 4)
        self.assertEqual(biased[31]["target"], base * 8)

    def test_mtp_endpoint_retarget_still_hits_clamp_under_large_drift(self):
        base = POW_LIMIT // 256
        history = simulate_mtp_endpoint_retarget(
            blocks=31, base_target=base, timestamp_advance_per_block=2400)
        self.assertEqual(history[11]["target"], base * 4)
        self.assertEqual(history[21]["target"], base * 16)
        self.assertEqual(history[31]["target"], base * 64)

    def test_mtp_relative_cap_limits_timestamp_advance_but_changes_retarget(self):
        base = POW_LIMIT // 256
        history = simulate_mtp_relative_timestamp_cap(
            blocks=21, base_target=base, proposed_advance_per_block=2400,
            max_forward_from_mtp=120)
        for height in range(1, len(history)):
            prior = sorted(item["timestamp"] for item in history[max(0, height - 11):height])
            mtp = prior[len(prior) // 2]
            self.assertGreater(history[height]["timestamp"], mtp)
            self.assertLessEqual(history[height]["timestamp"], mtp + 120)
        self.assertLess(history[21]["target"], history[11]["target"])

    def test_mtp_relative_cap_rejects_an_honest_long_gap(self):
        previous = [height * 60 for height in range(11)]
        mtp = sorted(previous)[len(previous) // 2]
        with self.assertRaises(ValueError):
            validate_mtp_relative_timestamp_cap(
                candidate_timestamp=3600, previous_timestamps=previous,
                max_forward_from_mtp=120)
        validate_mtp_relative_timestamp_cap(
            candidate_timestamp=mtp + 120, previous_timestamps=previous,
            max_forward_from_mtp=120)

    def test_mtp_relative_cap_rejects_invalid_values(self):
        for candidate, previous, cap in (
            (True, [0], 120),
            (-1, [0], 120),
            (1, [], 120),
            (1, [0], True),
            (1, [0], 0),
        ):
            with self.subTest(candidate=candidate, previous=previous, cap=cap):
                with self.assertRaises(ValueError):
                    validate_mtp_relative_timestamp_cap(candidate, previous, cap)

    def test_simulators_reject_invalid_parameters(self):
        with self.assertRaises(ValueError):
            simulate_mtp_endpoint_retarget(
                blocks=0, base_target=1, timestamp_advance_per_block=60)
        with self.assertRaises(ValueError):
            simulate_mtp_relative_timestamp_cap(
                blocks=2, base_target=1, proposed_advance_per_block=60,
                max_forward_from_mtp=0)


if __name__ == "__main__":
    unittest.main()
