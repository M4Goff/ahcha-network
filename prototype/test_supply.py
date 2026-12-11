import unittest

from supply import SupplyTracker


class SupplyTrackerTests(unittest.TestCase):
    def test_issuance_within_cap_updates_total_and_remaining(self):
        supply = SupplyTracker(100)
        self.assertEqual(supply.issue(35), 35)
        self.assertEqual(supply.total_issued_units, 35)
        self.assertEqual(supply.remaining_units, 65)

    def test_issuance_can_reach_exact_cap(self):
        supply = SupplyTracker(100)
        supply.issue(40)
        self.assertEqual(supply.issue(60), 100)
        self.assertEqual(supply.remaining_units, 0)

    def test_issuance_above_cap_is_rejected_without_mutation(self):
        supply = SupplyTracker(100)
        supply.issue(90)
        with self.assertRaises(ValueError):
            supply.issue(11)
        self.assertEqual(supply.total_issued_units, 90)
        self.assertEqual(supply.remaining_units, 10)

    def test_zero_negative_and_boolean_issuance_are_rejected(self):
        supply = SupplyTracker(100)
        for amount in (0, -1, True):
            with self.subTest(amount=amount):
                with self.assertRaises(ValueError):
                    supply.issue(amount)
        self.assertEqual(supply.total_issued_units, 0)

    def test_invalid_cap_is_rejected(self):
        for cap in (0, -1, True):
            with self.subTest(cap=cap):
                with self.assertRaises(ValueError):
                    SupplyTracker(cap)


if __name__ == "__main__":
    unittest.main()
