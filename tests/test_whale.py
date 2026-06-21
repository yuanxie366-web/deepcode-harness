import unittest

from harness.whale import infer_read_only_action, parse_action


class WhaleTest(unittest.TestCase):
    def test_parse_nested_action_from_markdown(self):
        output = '```json\n{"thought":"why","action":"read_file","args":{"path":"README.md"}}\n```'
        self.assertEqual(parse_action(output)["action"], "read_file")

    def test_parse_nested_action_from_surrounding_text(self):
        output = 'I should do this: {"thought":"why","action":"final","args":{"answer":"ok"}}'
        self.assertEqual(parse_action(output)["args"]["answer"], "ok")

    def test_infer_read_only_action_for_named_file(self):
        action = infer_read_only_action("Read README.md and summarize.", "I should call read_file now.")
        self.assertEqual(action["action"], "read_file")
        self.assertEqual(action["args"]["path"], "README.md")


if __name__ == "__main__":
    unittest.main()
