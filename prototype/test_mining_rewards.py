import unittest

from mining_rewards import MiningRewardSchedule


class MiningRewardScheduleTests(unittest.TestCase):
    def setUp(self):
        self.schedule = MiningRewardSchedule(
            initial_subsidy_units=100,
            halving_interval=10,
            mining_allocation_units=1_000,
        )

    def test_genesis_has_no_subsidy(self):
        self.assertEqual(self.schedule.subsidy_for_height(0), 0)

    def test_subsidy_is_constant_inside_each_era(self):
        self.assertEqual(self.schedule.subsidy_for_height(1), 100)
        self.assertEqual(self.schedule.subsidy_for_height(10), 100)
        self.assertEqual(self.schedule.subsidy_for_height(11), 50)
        self.assertEqual(self.schedule.subsidy_for_height(21), 25)

    def test_integer_halving_eventually_reaches_zero(self):
        schedule = MiningRewardSchedule(3, 2, 100)
        self.assertEqual(schedule.subsidy_for_height(1), 3)
        self.assertEqual(schedule.subsidy_for_height(3), 1)
        self.assertEqual(schedule.subsidy_for_height(5), 0)
        self.assertEqual(schedule.subsidy_for_height(10_000), 0)

    def test_claimable_subsidy_respects_remaining_mining_allocation(self):
        self.assertEqual(self.schedule.claimable_units(1, 950), 50)
        self.assertEqual(self.schedule.claimable_units(1, 1_000), 0)

    def test_claimable_subsidy_never_exceeds_scheduled_subsidy(self):
        self.assertEqual(self.schedule.claimable_units(11, 0), 50)

    def test_scheduled_total_uses_integer_rounding(self):
        schedule = MiningRewardSchedule(3, 2, 100)
        # Per block: 3, 1, then 0. Two blocks in each non-zero era.
        self.assertEqual(schedule.total_scheduled_units, 8)

    def test_mineable_total_is_bounded_by_allocation(self):
        self.assertEqual(self.schedule.maximum_mineable_units, 1_000)
        small_pool = MiningRewardSchedule(100, 10, 75)
        self.assertEqual(small_pool.maximum_mineable_units, 75)

    def test_invalid_height_and_mined_amount_are_rejected(self):
        for value in (-1, True, 1.5):
            with self.subTest(height=value), self.assertRaises(ValueError):
                self.schedule.subsidy_for_height(value)
        for value in (-1, True, 1.5, 1_001):
            with self.subTest(already_mined=value), self.assertRaises(ValueError):
                self.schedule.claimable_units(1, value)

    def test_invalid_schedule_parameters_are_rejected(self):
        for values in (
            (0, 10, 100),
            (100, 0, 100),
            (100, 10, 0),
            (True, 10, 100),
            (100, True, 100),
            (100, 10, True),
        ):
            with self.subTest(values=values), self.assertRaises(ValueError):
                MiningRewardSchedule(*values)


if __name__ == "__main__":
    unittest.main()
