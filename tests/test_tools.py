import tempfile
import unittest
from pathlib import Path

from harness.tools import dispatch_tool
from harness.tools import list_files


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

    def test_list_files_skips_runtime_noise(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "README.md").write_text("ok", encoding="utf-8")
            (root / ".git" / "objects").mkdir(parents=True)
            (root / ".git" / "objects" / "abc").write_text("noise", encoding="utf-8")
            (root / "sessions").mkdir()
            (root / "sessions" / "run.jsonl").write_text("noise", encoding="utf-8")
            (root / "reports" / "runs").mkdir(parents=True)
            (root / "reports" / "runs" / "run.md").write_text("noise", encoding="utf-8")

            self.assertEqual(list_files(tmp), ["README.md"])


if __name__ == "__main__":
    unittest.main()
