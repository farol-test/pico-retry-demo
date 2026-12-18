import unittest

from demo import evaluate


class LostAcknowledgementTest(unittest.TestCase):
    def test_retry_reuses_sequence_and_counts_once(self):
        report = evaluate()
        self.assertTrue(report["passed"])
        self.assertEqual(report["sequences"], [37, 37])
        self.assertEqual(report["result"]["sample_count"], 1)

    def test_new_sequence_makes_the_same_assertion_fail(self):
        report = evaluate("retry_new_seq")
        self.assertFalse(report["passed"])
        self.assertEqual(report["sequences"], [37, 38])
        self.assertEqual(
            report["differences"], {"sample_count": {"expected": 1, "observed": 2}}
        )
