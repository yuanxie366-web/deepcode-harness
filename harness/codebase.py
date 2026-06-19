from __future__ import annotations

import argparse
import json
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path


DEFAULT_IGNORE_DIRS = {
    ".git",
    ".hg",
    ".svn",
    ".venv",
    "node_modules",
    "__pycache__",
    "dist",
    "build",
    "target",
    ".mypy_cache",
    ".pytest_cache",
}

CODE_EXTENSIONS = {
    ".c",
    ".cc",
    ".cpp",
    ".cu",
    ".go",
    ".h",
    ".hpp",
    ".java",
    ".js",
    ".jsx",
    ".mjs",
    ".py",
    ".rs",
    ".sh",
    ".ts",
    ".tsx",
}


@dataclass
class CodebaseIndex:
    root: str
    file_count: int = 0
    code_file_count: int = 0
    line_count: int = 0
    bytes_count: int = 0
    extensions: Counter[str] = field(default_factory=Counter)
    top_dirs: Counter[str] = field(default_factory=Counter)
    largest_files: list[dict[str, int | str]] = field(default_factory=list)

    def as_dict(self) -> dict[str, object]:
        return {
            "root": self.root,
            "file_count": self.file_count,
            "code_file_count": self.code_file_count,
            "line_count": self.line_count,
            "bytes_count": self.bytes_count,
            "extensions": dict(self.extensions.most_common()),
            "top_dirs": dict(self.top_dirs.most_common(40)),
            "largest_files": self.largest_files[:30],
        }


def should_ignore(path: Path) -> bool:
    return any(part in DEFAULT_IGNORE_DIRS for part in path.parts)


def count_lines(path: Path) -> int:
    try:
        with path.open("rb") as handle:
            return sum(1 for _ in handle)
    except OSError:
        return 0


def index_codebase(root: Path) -> CodebaseIndex:
    root = root.resolve()
    index = CodebaseIndex(root=str(root))
    largest: list[dict[str, int | str]] = []

    for path in root.rglob("*"):
        rel = path.relative_to(root)
        if should_ignore(rel) or not path.is_file():
            continue

        suffix = path.suffix.lower()
        size = path.stat().st_size
        index.file_count += 1
        index.bytes_count += size
        index.extensions[suffix or "[no_ext]"] += 1
        index.top_dirs[rel.parts[0] if len(rel.parts) > 1 else "."] += 1

        if suffix in CODE_EXTENSIONS:
            lines = count_lines(path)
            index.code_file_count += 1
            index.line_count += lines
            largest.append({"path": str(rel), "lines": lines, "bytes": size})

    index.largest_files = sorted(largest, key=lambda item: int(item["lines"]), reverse=True)
    return index


def write_markdown(index: CodebaseIndex, path: Path) -> None:
    data = index.as_dict()
    lines = [
        "# Codebase Index",
        "",
        f"- Root: `{data['root']}`",
        f"- Files: {data['file_count']}",
        f"- Code files: {data['code_file_count']}",
        f"- Approx code lines: {data['line_count']}",
        f"- Bytes: {data['bytes_count']}",
        "",
        "## Top Directories",
        "",
    ]
    for name, count in index.top_dirs.most_common(20):
        lines.append(f"- `{name}`: {count} files")

    lines.extend(["", "## Extensions", ""])
    for name, count in index.extensions.most_common(20):
        lines.append(f"- `{name}`: {count} files")

    lines.extend(["", "## Largest Code Files", ""])
    for item in index.largest_files[:20]:
        lines.append(f"- `{item['path']}`: {item['lines']} lines")

    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description="Create a lightweight index for a large codebase.")
    parser.add_argument("root", help="Codebase root to index.")
    parser.add_argument("--json", default="reports/codebase-index.json")
    parser.add_argument("--md", default="reports/codebase-index.md")
    args = parser.parse_args()

    index = index_codebase(Path(args.root))
    Path(args.json).parent.mkdir(parents=True, exist_ok=True)
    Path(args.json).write_text(json.dumps(index.as_dict(), ensure_ascii=False, indent=2), encoding="utf-8")
    write_markdown(index, Path(args.md))
    print(f"Indexed {index.code_file_count} code files, {index.line_count} lines.")
    print(f"JSON: {args.json}")
    print(f"Markdown: {args.md}")


if __name__ == "__main__":
    main()
