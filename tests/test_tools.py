import tempfile
import unittest
from pathlib import Path

from harness.tools import dispatch_tool


class ToolsTest(unittest.TestCase):
    def test_write_replace_checkpoint_rollback(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / ".whale").mkdir()
            (root / ".whale" / "hooks.json").write_text(
                '{"allow_commands":["pwd"],"deny_commands":["rm"]}',
                encoding="utf-8",
            )
            dispatch_tool("checkpoint", {"label": "before"}, workspace=tmp)
            dispatch_tool("write_file", {"path": "notes/demo.txt", "content": "alpha\n"}, workspace=tmp)
            self.assertEqual((root / "notes" / "demo.txt").read_text(), "alpha\n")
            dispatch_tool(
                "replace_text",
                {"path": "notes/demo.txt", "old": "alpha", "new": "beta"},
                workspace=tmp,
            )
            self.assertEqual((root / "notes" / "demo.txt").read_text(), "beta\n")
            dispatch_tool("rollback", {"checkpoint": "latest"}, workspace=tmp)
            self.assertFalse((root / "notes" / "demo.txt").exists())

    def test_deny_command(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / ".whale").mkdir()
            (root / ".whale" / "hooks.json").write_text(
                '{"allow_commands":["pwd"],"deny_commands":["rm"]}',
                encoding="utf-8",
            )
            with self.assertRaises(ValueError):
                dispatch_tool("run_command", {"command": ["rm", "-rf", "x"]}, workspace=tmp)


if __name__ == "__main__":
    unittest.main()

