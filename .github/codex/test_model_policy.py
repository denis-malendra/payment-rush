"""Offline tests for shared model settings; no network or credentials."""
import unittest
from unittest.mock import patch
from model_policy import RetryPlan, settings


class ModelPolicyTests(unittest.TestCase):
    def test_defaults_and_qa_isolation(self):
        dev = settings("DEV", {}, 180)
        self.assertEqual((dev["initial"], dev["retry"], dev["timeout"], dev["attempts"], dev["deadline"]),
                         (12000, 16000, 240, 3, 600))
        qa = settings("QA", {"AI_DEV_MAX_OUTPUT_TOKENS": "bad", "AI_MODEL_TIMEOUT_SECONDS": "999"}, 180)
        self.assertEqual((qa["initial"], qa["retry"], qa["timeout"], qa["attempts"], qa["effort"]),
                         (6000, 12000, 180, 2, "medium"))
        self.assertFalse(qa["transport_retry"])

    def test_overrides_and_validation(self):
        config = settings("DEV", {"AI_DEV_MAX_OUTPUT_TOKENS": "8000",
                                  "AI_DEV_RETRY_OUTPUT_TOKENS": "10000",
                                  "AI_MODEL_TIMEOUT_SECONDS": "90",
                                  "AI_MODEL_JOB_TIMEOUT_MINUTES": "4",
                                  "AI_DEV_REASONING_EFFORT": "high"}, 180)
        self.assertEqual((config["initial"], config["retry"], config["timeout"], config["deadline"], config["effort"]),
                         (8000, 10000, 90, 180, "high"))
        for values in ({"AI_MODEL_MAX_ATTEMPTS": "9"}, {"AI_MODEL_TIMEOUT_SECONDS": "not-a-number"},
                       {"AI_DEV_MAX_OUTPUT_TOKENS": "30000", "AI_DEV_RETRY_OUTPUT_TOKENS": "1000"},
                       {"AI_DEV_REASONING_EFFORT": "bad"}):
            with self.subTest(values=values), self.assertRaises(ValueError):
                settings("DEV", values, 180)

    def test_attempts_share_one_budget(self):
        with patch("time.sleep") as sleep:
            plan = RetryPlan(settings("DEV", {}, 180))
            self.assertEqual(plan.begin(), 240)
            self.assertTrue(plan.retry_after("max_output_tokens"))
            self.assertEqual(plan.budget, 16000)
            plan.begin()
            self.assertTrue(plan.retry_after("timeout"))
            sleep.assert_called_once_with(4)
            self.assertEqual(plan.budget, 16000)
            plan.begin()
            self.assertFalse(plan.retry_after("server-error"))
            with self.assertRaises(TimeoutError):
                plan.begin()

    def test_deadline_and_permanent_errors(self):
        with patch("time.monotonic", return_value=0) as clock:
            plan = RetryPlan(settings("DEV", {"AI_MODEL_TOTAL_DEADLINE_SECONDS": "100"}, 180))
            self.assertEqual(plan.begin(), 100)
            self.assertFalse(plan.retry_after("authentication"))
            self.assertFalse(plan.retry_after("content_filter"))
            clock.return_value = 99
            self.assertFalse(plan.retry_after("timeout"))
            self.assertEqual(plan.begin(), 1)
            clock.return_value = 100
            with self.assertRaises(TimeoutError):
                plan.begin()


if __name__ == "__main__":
    unittest.main()
