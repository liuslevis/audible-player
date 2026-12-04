"""find_candidates / needs_processing scope logic, plus run_once driving a
mocked pipeline so a single bad file can't stop the loop.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from app.config import Settings
from app.scope import set_scope
from app.store import Store
from app.watcher import convert_wma_files, find_candidates, needs_processing, run_once


def _touch(settings: Settings, relative_path: str, content: bytes = b"data") -> None:
    path = settings.data_dir / relative_path
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content)


def test_needs_processing_true_for_unseen_file(tmp_store: Store) -> None:
    assert needs_processing(tmp_store, "a.mp3", 1.0, 10) is True


def test_needs_processing_false_when_done_and_unchanged(tmp_store: Store) -> None:
    tmp_store.upsert("a.mp3", status="done", mtime=1.0, size=10)
    assert needs_processing(tmp_store, "a.mp3", 1.0, 10) is False


def test_needs_processing_true_when_done_but_fingerprint_changed(tmp_store: Store) -> None:
    tmp_store.upsert("a.mp3", status="done", mtime=1.0, size=10)
    assert needs_processing(tmp_store, "a.mp3", 2.0, 10) is True


def test_needs_processing_false_for_persistent_error(tmp_store: Store) -> None:
    tmp_store.upsert("a.mp3", status="error", mtime=1.0, size=10, error="boom")
    assert needs_processing(tmp_store, "a.mp3", 1.0, 10) is False


def test_needs_processing_true_for_error_after_file_replaced(tmp_store: Store) -> None:
    tmp_store.upsert("a.mp3", status="error", mtime=1.0, size=10, error="boom")
    assert needs_processing(tmp_store, "a.mp3", 2.0, 99) is True


def test_needs_processing_false_when_skipped(tmp_store: Store) -> None:
    tmp_store.upsert("a.mp4", status="skipped", mtime=1.0, size=10)
    assert needs_processing(tmp_store, "a.mp4", 2.0, 99) is False


def test_find_candidates_respects_test_scope(tmp_settings: Settings, tmp_store: Store) -> None:
    _touch(tmp_settings, tmp_settings.test_files[0])
    _touch(tmp_settings, "not-in-test-scope.mp3")

    candidates = find_candidates(tmp_settings, tmp_store)

    assert candidates == [tmp_settings.test_files[0]]


def test_find_candidates_includes_everything_once_scope_is_all(tmp_settings: Settings, tmp_store: Store) -> None:
    _touch(tmp_settings, tmp_settings.test_files[0])
    _touch(tmp_settings, "not-in-test-scope.mp3")
    set_scope(tmp_store, "all")

    candidates = find_candidates(tmp_settings, tmp_store)

    assert set(candidates) == {tmp_settings.test_files[0], "not-in-test-scope.mp3"}


def test_find_candidates_includes_mp4_once_scope_is_all(tmp_settings: Settings, tmp_store: Store) -> None:
    _touch(tmp_settings, "video.mp4")
    set_scope(tmp_store, "all")

    assert find_candidates(tmp_settings, tmp_store) == ["video.mp4"]


def test_convert_wma_files_creates_mp3_once(tmp_settings: Settings) -> None:
    source = tmp_settings.data_dir / "album" / "track.wma"
    source.parent.mkdir()
    subprocess.run(
        [
            "ffmpeg",
            "-hide_banner",
            "-loglevel",
            "error",
            "-y",
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=440:duration=0.2",
            "-codec:a",
            "wmav2",
            str(source),
        ],
        check=True,
        capture_output=True,
    )

    converted = convert_wma_files(tmp_settings.data_dir)

    destination = source.with_suffix(".mp3")
    assert converted == [destination]
    assert destination.stat().st_size > 0
    assert convert_wma_files(tmp_settings.data_dir) == []


def test_convert_wma_files_does_not_overwrite_existing_mp3(tmp_settings: Settings) -> None:
    source = tmp_settings.data_dir / "track.wma"
    destination = tmp_settings.data_dir / "track.mp3"
    source.write_bytes(b"wma")
    destination.write_bytes(b"existing")

    assert convert_wma_files(tmp_settings.data_dir) == []
    assert destination.read_bytes() == b"existing"


def test_run_once_continues_after_one_file_fails(
    tmp_settings: Settings, tmp_store: Store, monkeypatch: pytest.MonkeyPatch
) -> None:
    import app.watcher as watcher_module

    _touch(tmp_settings, tmp_settings.test_files[0])
    _touch(tmp_settings, tmp_settings.test_files[1])

    processed: list[str] = []

    def fake_run_pipeline(settings, store, relative_path):
        if relative_path == tmp_settings.test_files[0]:
            raise watcher_module.PipelineError("boom")
        processed.append(relative_path)

    monkeypatch.setattr(watcher_module, "run_pipeline", fake_run_pipeline)

    attempted = run_once(tmp_settings, tmp_store)

    assert set(attempted) == set(tmp_settings.test_files)
    assert processed == [tmp_settings.test_files[1]]
