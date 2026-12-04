"""Polls ``data/`` for supported media that need (re-)transcribing and runs them
through the pipeline, one at a time.

Deliberately polling rather than filesystem-event-based (``watchdog``):
network drives / some sync tools don't reliably emit inotify-style events,
and a 5s poll is cheap for a personal mp3 library. ``run_once`` is the
pure, testable unit; :func:`start_watcher_thread` wraps it in a background
loop for the live server.
"""

from __future__ import annotations

import logging
import shutil
import subprocess
import threading
import time
from pathlib import Path

from .asr.pipeline import PipelineError, run_pipeline
from .config import Settings
from .library import AUDIO_SUFFIXES, to_relative
from .scope import is_auto_asr_candidate
from .store import Store

logger = logging.getLogger("audible_player.watcher")


def _iter_files_with_suffix(data_dir: Path, suffixes: set[str]):
    if not data_dir.exists():
        return
    for path in sorted(data_dir.rglob("*")):
        if path.is_file() and path.suffix.lower() in suffixes and not any(
            part.startswith(".") for part in path.relative_to(data_dir).parts
        ):
            yield path


def _iter_audio_files(data_dir: Path):
    yield from _iter_files_with_suffix(data_dir, AUDIO_SUFFIXES)


def convert_wma_files(data_dir: Path) -> list[Path]:
    """Convert previously unseen WMA files to same-directory MP3 files."""
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        raise PipelineError("ffmpeg not found on PATH. Install ffmpeg and ensure it's on PATH.")

    converted: list[Path] = []
    for source in _iter_files_with_suffix(data_dir, {".wma"}):
        destination = source.with_suffix(".mp3")
        if destination.exists():
            continue
        temporary = destination.with_name(f".{destination.name}.tmp")
        command = [
            ffmpeg,
            "-hide_banner",
            "-loglevel",
            "error",
            "-y",
            "-i",
            str(source),
            "-vn",
            "-map_metadata",
            "0",
            "-codec:a",
            "libmp3lame",
            "-q:a",
            "2",
            "-f",
            "mp3",
            str(temporary),
        ]
        try:
            process = subprocess.run(command, capture_output=True, text=True, timeout=600, check=False)
            if process.returncode != 0:
                message = (process.stderr or process.stdout).strip() or "ffmpeg WMA conversion failed."
                raise PipelineError(f"{source.name}: {message[:2000]}")
            temporary.replace(destination)
            converted.append(destination)
            logger.info("Converted WMA to MP3: %s", to_relative(data_dir, destination))
        finally:
            temporary.unlink(missing_ok=True)
    return converted


def needs_processing(store: Store, relative_path: str, mtime: float, size: int) -> bool:
    record = store.get(relative_path)
    if record is None:
        return True
    if record.status == "skipped":
        return False
    if record.status == "error":
        # Don't hot-loop on a file that's known to fail every poll; surfaced
        # via /api/status instead. A changed fingerprint still gets a retry.
        return not (record.mtime == mtime and record.size == size)
    if record.status == "done":
        return not (record.mtime == mtime and record.size == size)
    return True


def find_candidates(settings: Settings, store: Store) -> list[str]:
    candidates: list[str] = []
    for path in _iter_audio_files(settings.data_dir):
        relative_path = to_relative(settings.data_dir, path)
        if not is_auto_asr_candidate(settings, store, relative_path):
            continue
        stat = path.stat()
        if needs_processing(store, relative_path, stat.st_mtime, stat.st_size):
            candidates.append(relative_path)
    return candidates


def run_once(settings: Settings, store: Store) -> list[str]:
    """Process every current candidate once; returns the relative paths attempted."""
    convert_wma_files(settings.data_dir)
    attempted: list[str] = []
    for relative_path in find_candidates(settings, store):
        attempted.append(relative_path)
        try:
            run_pipeline(settings, store, relative_path)
            logger.info("Transcribed %s", relative_path)
        except PipelineError as exc:
            logger.warning("Failed to transcribe %s: %s", relative_path, exc)
        except Exception:  # noqa: BLE001 - one bad file must not kill the loop
            logger.exception("Unexpected error transcribing %s", relative_path)
    return attempted


def start_watcher_thread(settings: Settings, store: Store) -> tuple[threading.Thread, threading.Event]:
    stop_event = threading.Event()

    def loop() -> None:
        while not stop_event.is_set():
            try:
                run_once(settings, store)
            except Exception:  # noqa: BLE001 - keep polling even if a poll itself errors
                logger.exception("Watcher poll failed")
            stop_event.wait(settings.watch_poll_seconds)

    thread = threading.Thread(target=loop, name="audible-watcher", daemon=True)
    thread.start()
    return thread, stop_event
