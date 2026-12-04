"""Folder-tree scan over ``data/`` and safe relative-path resolution.

Every path that crosses the API boundary is a forward-slash relative path
(e.g. ``"课程/001.mp3"``), never an absolute filesystem path. ``resolve_safe``
is the single choke point that turns one of those back into a real path on
disk, rejecting anything that would escape ``data_dir``.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath

AUDIO_SUFFIXES = {".mp3", ".mp4"}


class PathEscapeError(ValueError):
    """Raised when a client-supplied relative path resolves outside data_dir."""


@dataclass
class FileNode:
    name: str
    path: str  # relative, forward-slash, posix-style
    kind: str = "file"
    duration_sec: float | None = None
    status: str = "unknown"  # pending | processing | done | error | skipped | unknown


@dataclass
class FolderNode:
    name: str
    path: str
    kind: str = "folder"
    children: list["FolderNode | FileNode"] = field(default_factory=list)


def resolve_safe(data_dir: Path, relative_path: str) -> Path:
    """Resolve ``relative_path`` against ``data_dir``, refusing escapes.

    Raises :class:`PathEscapeError` for ``..`` traversal, absolute paths, or
    (via a resolved-path containment check) symlinks that point outside
    ``data_dir``.
    """
    if not relative_path or relative_path.startswith("/") or relative_path.startswith("\\"):
        raise PathEscapeError(f"invalid relative path: {relative_path!r}")

    posix = PurePosixPath(relative_path)
    if any(part in ("..", "") for part in posix.parts) or posix.is_absolute():
        raise PathEscapeError(f"invalid relative path: {relative_path!r}")

    root = data_dir.resolve()
    candidate = (root / Path(*posix.parts)).resolve()
    try:
        candidate.relative_to(root)
    except ValueError as exc:
        raise PathEscapeError(f"path escapes data dir: {relative_path!r}") from exc
    return candidate


def to_relative(data_dir: Path, absolute_path: Path) -> str:
    root = data_dir.resolve()
    rel = absolute_path.resolve().relative_to(root)
    return rel.as_posix()


def scan_library(
    data_dir: Path,
    *,
    status_lookup=lambda rel_path: "unknown",
    duration_lookup=lambda rel_path: None,
) -> FolderNode:
    """Build the folder tree for ``data_dir``.

    ``status_lookup``/``duration_lookup`` are injected so this stays a pure
    filesystem-walk function in tests, decoupled from the sqlite index.
    """
    root_name = data_dir.name or "data"

    def walk(dir_path: Path, rel_prefix: str) -> FolderNode:
        node = FolderNode(name=dir_path.name or root_name, path=rel_prefix)
        try:
            entries = sorted(dir_path.iterdir(), key=lambda p: p.name.lower())
        except FileNotFoundError:
            return node
        for entry in entries:
            if entry.name.startswith("."):
                continue
            rel_path = f"{rel_prefix}/{entry.name}" if rel_prefix else entry.name
            if entry.is_dir():
                node.children.append(walk(entry, rel_path))
            elif entry.is_file() and entry.suffix.lower() in AUDIO_SUFFIXES:
                node.children.append(
                    FileNode(
                        name=entry.name,
                        path=rel_path,
                        status=status_lookup(rel_path),
                        duration_sec=duration_lookup(rel_path),
                    )
                )
        return node

    if not data_dir.exists():
        return FolderNode(name=root_name, path="")
    return walk(data_dir, "")
