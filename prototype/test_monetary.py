import unittest

from monetary import from_atomic_units, to_atomic_units


class MonetaryUnitTests(unittest.TestCase):
    def test_exact_conversion_with_eight_decimals_as_example_only(self):
        self.assertEqual(to_atomic_units("1.25", 8), 125_000_000)
        self.assertEqual(from_atomic_units(125_000_000, 8), "1.25000000")

    def test_precision_is_parameterized_not_hardcoded(self):
        self.assertEqual(to_atomic_units("1.25", 2), 125)
        self.assertEqual(to_atomic_units("1.25", 6), 1_250_000)

    def test_excess_fractional_digits_are_rejected(self):
        with self.assertRaises(ValueError):
            to_atomic_units("0.000000001", 8)

    def test_float_like_input_uses_decimal_string_conversion(self):
        self.assertEqual(to_atomic_units("0.1", 8), 10_000_000)

    def test_zero_negative_and_non_finite_amounts_are_rejected(self):
        for amount in ("0", "-1", "NaN", "Infinity"):
            with self.subTest(amount=amount), self.assertRaises(ValueError):
                to_atomic_units(amount, 8)

    def test_invalid_precision_is_rejected(self):
        for decimals in (-1, 19, True):
            with self.subTest(decimals=decimals), self.assertRaises(ValueError):
                to_atomic_units("1", decimals)

    def test_invalid_atomic_units_are_rejected(self):
        for units in (-1, True, 1.5):
            with self.subTest(units=units), self.assertRaises(ValueError):
                from_atomic_units(units, 8)


if __name__ == "__main__":
    unittest.main()
