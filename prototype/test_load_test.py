import unittest

from load_test import percentile, run_benchmark


class LocalLoadTestHarnessTests(unittest.TestCase):
    def test_percentile_is_deterministic(self):
        self.assertEqual(percentile([4.0, 1.0, 3.0, 2.0], 0.50), 2.0)
        self.assertEqual(percentile([4.0, 1.0, 3.0, 2.0], 0.95), 4.0)
        self.assertEqual(percentile([], 0.95), 0.0)

    def test_rejects_unbounded_load_parameters(self):
        for peers, messages in ((0, 1), (33, 1), (1, 0), (1, 10_001)):
            with self.subTest(peers=peers, messages=messages), self.assertRaises(ValueError):
                run_benchmark(peers=peers, messages_per_peer=messages)

    def test_loopback_encrypted_concurrency_smoke(self):
        result = run_benchmark(peers=4, messages_per_peer=25)
        self.assertEqual(result["completed_messages"], 100)
        self.assertEqual(result["failed_messages"], 0)
        self.assertEqual(result["errors"], [])
        self.assertGreater(result["messages_per_second"], 0)


if __name__ == "__main__":
    unittest.main()
