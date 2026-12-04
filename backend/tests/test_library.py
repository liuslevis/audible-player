from __future__ import annotations

from pathlib import Path

import pytest

from app.library import FileNode, FolderNode, PathEscapeError, resolve_safe, scan_library, to_relative


def _touch(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"fake-mp3-bytes")


def test_scan_library_builds_nested_tree(tmp_path: Path) -> None:
    data_dir = tmp_path / "data"
    _touch(data_dir / "album" / "01.mp3")
    _touch(data_dir / "album" / "02.mp3")
    _touch(data_dir / "album" / "03.mp4")
    _touch(data_dir / "top.mp3")
    (data_dir / "album" / "notes.txt").parent.mkdir(parents=True, exist_ok=True)
    (data_dir / "album" / "notes.txt").write_text("not audio")

    tree = scan_library(data_dir)

    assert isinstance(tree, FolderNode)
    names = {child.name for child in tree.children}
    assert names == {"album", "top.mp3"}

    album = next(c for c in tree.children if c.name == "album")
    assert isinstance(album, FolderNode)
    file_names = sorted(f.name for f in album.children)
    # notes.txt is not supported media and must be excluded
    assert file_names == ["01.mp3", "02.mp3", "03.mp4"]
    assert all(isinstance(f, FileNode) for f in album.children)
    assert album.children[0].path == "album/01.mp3"


def test_scan_library_skips_dotfiles(tmp_path: Path) -> None:
    data_dir = tmp_path / "data"
    _touch(data_dir / ".hidden" / "x.mp3")
    _touch(data_dir / "visible.mp3")

    tree = scan_library(data_dir)

    assert [c.name for c in tree.children] == ["visible.mp3"]


def test_scan_library_missing_dir_returns_empty_root(tmp_path: Path) -> None:
    tree = scan_library(tmp_path / "does-not-exist")
    assert tree.children == []


def test_scan_library_uses_injected_lookups(tmp_path: Path) -> None:
    data_dir = tmp_path / "data"
    _touch(data_dir / "a.mp3")

    tree = scan_library(
        data_dir,
        status_lookup=lambda rel: "done" if rel == "a.mp3" else "pending",
        duration_lookup=lambda rel: 12.5 if rel == "a.mp3" else None,
    )

    node = tree.children[0]
    assert node.status == "done"
    assert node.duration_sec == 12.5


@pytest.mark.parametrize(
    "bad_path",
    ["../escape.mp3", "/etc/passwd", "a/../../b.mp3", ""],
)
def test_resolve_safe_rejects_escapes(tmp_path: Path, bad_path: str) -> None:
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    with pytest.raises(PathEscapeError):
        resolve_safe(data_dir, bad_path)


def test_resolve_safe_accepts_nested_relative_path(tmp_path: Path) -> None:
    data_dir = tmp_path / "data"
    _touch(data_dir / "album" / "01.mp3")

    resolved = resolve_safe(data_dir, "album/01.mp3")

    assert resolved == (data_dir / "album" / "01.mp3").resolve()


def test_resolve_safe_rejects_symlink_escape(tmp_path: Path) -> None:
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    outside = tmp_path / "outside.mp3"
    outside.write_bytes(b"x")
    link = data_dir / "link.mp3"
    try:
        link.symlink_to(outside)
    except OSError:
        pytest.skip("symlinks not supported in this environment")

    with pytest.raises(PathEscapeError):
        resolve_safe(data_dir, "link.mp3")


def test_to_relative_round_trips_resolve_safe(tmp_path: Path) -> None:
    data_dir = tmp_path / "data"
    _touch(data_dir / "album" / "01.mp3")

    resolved = resolve_safe(data_dir, "album/01.mp3")

    assert to_relative(data_dir, resolved) == "album/01.mp3"
