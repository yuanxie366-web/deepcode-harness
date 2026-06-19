import unittest

from harness.metrics import check_expectation


class MetricsTest(unittest.TestCase):
    def test_valid_json(self):
        self.assertTrue(check_expectation('{"ok": true}', "valid_json"))
        self.assertFalse(check_expectation("not json", "valid_json"))

    def test_contains_code(self):
        self.assertTrue(check_expectation("```python\nprint('hi')\n```", "contains_code"))
        self.assertFalse(check_expectation("plain text", "contains_code"))


if __name__ == "__main__":
    unittest.main()

