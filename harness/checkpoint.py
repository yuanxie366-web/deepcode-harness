from __future__ import annotations

import json
import shutil
from datetime import datetime, timezone
from pathlib import Path


def checkpoint_id() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")


def should_skip(path: Path) -> bool:
    return any(part in {".git", ".venv", "__pycache__", ".pytest_cache"} for part in path.parts)


def create_checkpoint(workspace: str = ".", label: str = "") -> str:
    root = Path(workspace).resolve()
    cid = checkpoint_id()
    target_root = root / ".whale" / "checkpoints" / cid / "files"
    target_root.mkdir(parents=True, exist_ok=True)
    files: list[str] = []
    for path in root.rglob("*"):
        rel = path.relative_to(root)
        if should_skip(rel) or not path.is_file():
            continue
        if rel.parts[:2] == (".whale", "checkpoints"):
            continue
        dest = target_root / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(path, dest)
        files.append(str(rel))

    meta = {
        "id": cid,
        "label": label,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "file_count": len(files),
        "files": files,
    }
    meta_path = target_root.parent / "meta.json"
    meta_path.write_text(json.dumps(meta, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return f"checkpoint {cid} created with {len(files)} files"


def list_checkpoints(workspace: str = ".") -> str:
    root = Path(workspace).resolve() / ".whale" / "checkpoints"
    if not root.exists():
        return "no checkpoints"
    rows = []
    for meta_path in sorted(root.glob("*/meta.json"), reverse=True):
        data = json.loads(meta_path.read_text(encoding="utf-8"))
        rows.append(f"{data['id']} files={data['file_count']} label={data.get('label') or ''}".rstrip())
    return "\n".join(rows) if rows else "no checkpoints"


def rollback_checkpoint(workspace: str = ".", checkpoint: str = "latest") -> str:
    root = Path(workspace).resolve()
    checkpoints_root = root / ".whale" / "checkpoints"
    if checkpoint == "latest":
        candidates = sorted(checkpoints_root.glob("*/meta.json"), reverse=True)
        if not candidates:
            raise ValueError("no checkpoint available")
        checkpoint_dir = candidates[0].parent
    else:
        checkpoint_dir = checkpoints_root / checkpoint
    files_root = checkpoint_dir / "files"
    meta_path = checkpoint_dir / "meta.json"
    if not files_root.exists() or not meta_path.exists():
        raise ValueError(f"checkpoint not found: {checkpoint}")

    data = json.loads(meta_path.read_text(encoding="utf-8"))
    snapshot_files = set(data.get("files") or [])
    removed = 0
    for path in root.rglob("*"):
        rel = path.relative_to(root)
        if should_skip(rel) or not path.is_file():
            continue
        if rel.parts[:2] == (".whale", "checkpoints"):
            continue
        if str(rel) not in snapshot_files:
            path.unlink()
            removed += 1

    restored = 0
    for src in files_root.rglob("*"):
        if not src.is_file():
            continue
        rel = src.relative_to(files_root)
        dest = root / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dest)
        restored += 1
    return f"checkpoint {checkpoint_dir.name} restored with {restored} files; removed {removed} new files"
