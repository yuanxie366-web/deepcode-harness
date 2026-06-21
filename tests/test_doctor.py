import unittest

from harness.whale import check_status, ollama_api_base


class DoctorTest(unittest.TestCase):
    def test_ollama_api_base_strips_openai_suffix(self):
        self.assertEqual(ollama_api_base("http://localhost:11434/v1"), "http://localhost:11434")
        self.assertEqual(ollama_api_base("http://localhost:11434"), "http://localhost:11434")

    def test_check_status_shape(self):
        self.assertEqual(
            check_status(True, "ollama cli", "/usr/local/bin/ollama"),
            {"ok": True, "label": "ollama cli", "detail": "/usr/local/bin/ollama"},
        )


if __name__ == "__main__":
    unittest.main()
