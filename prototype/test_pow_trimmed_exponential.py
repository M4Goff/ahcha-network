"""Tests for the exponential-calibrated symmetric trimmed estimator."""
import unittest

from pow_trimmed_exponential import estimate_trimmed_exponential_elapsed


class TrimmedExponentialTests(unittest.TestCase):
    def test_extreme_low_and_high_single_intervals_are_trimmed(self):
        base = [30, 40, 50, 60, 70, 80, 90, 100, 110, 120]
        low = [-100000, *base[1:]]
        high = [*base[:-1], 100000]
        self.assertEqual(
            estimate_trimmed_exponential_elapsed(low),
            estimate_trimmed_exponential_elapsed(base),
        )
        self.assertEqual(
            estimate_trimmed_exponential_elapsed(high),
            estimate_trimmed_exponential_elapsed(base),
        )

    def test_signed_intervals_are_supported(self):
        result = estimate_trimmed_exponential_elapsed(
            [-100, -50, -10, 10, 20, 30, 40, 50, 60, 100000]
        )
        self.assertGreaterEqual(result, 0)

    def test_integer_arithmetic_and_known_vectors(self):
        self.assertEqual(
            estimate_trimmed_exponential_elapsed([60] * 10), 782
        )
        self.assertEqual(
            estimate_trimmed_exponential_elapsed([60] * 20), 1610
        )
        self.assertEqual(
            estimate_trimmed_exponential_elapsed([60] * 40), 3272
        )

    def test_rejects_unsupported_window_and_invalid_types(self):
        for values in ([60] * 9, [60] * 11, [60] * 10 + [True]):
            with self.subTest(length=len(values)):
                with self.assertRaises(ValueError):
                    estimate_trimmed_exponential_elapsed(values)


if __name__ == "__main__":
    unittest.main()
