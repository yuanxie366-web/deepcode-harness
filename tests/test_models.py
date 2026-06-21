import unittest

from harness.models import profile_by_name, recommended_profile


class ModelsTest(unittest.TestCase):
    def test_profile_lookup(self):
        self.assertEqual(profile_by_name("tool-caller").model, "gemma3:4b")
        self.assertIsNone(profile_by_name("missing"))

    def test_recommended_profile_prefers_role(self):
        profile = recommended_profile(["deepseek-r1:8b", "gemma3:4b"], role="tool-caller")
        self.assertEqual(profile.name, "tool-caller")

    def test_recommended_profile_falls_back_to_installed(self):
        profile = recommended_profile(["deepseek-r1:8b"], role="tool-caller")
        self.assertEqual(profile.name, "reasoning-core")


if __name__ == "__main__":
    unittest.main()
