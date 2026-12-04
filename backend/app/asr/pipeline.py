"""Glues the pieces together for one mp3: ffmpeg -> segment -> transcribe ->
write transcripts/*.json -> update the sqlite status index.

Everything GPU-dependent is reached through ``asr.model``, so tests can
monkeypatch :func:`asr.model.transcribe_segments` to avoid needing CUDA
while still exercising the real ffmpeg conversion and real segmentation
against actual audio files.
"""

from __future__ import annotations

import json
import logging
import shutil
import subprocess
import tempfile
from pathlib import Path

import soundfile as sf

from . import model as asr_model
from .segment import segment_samples
from ..config import Settings
from ..library import resolve_safe
from ..store import Store

logger = logging.getLogger("audible_player.pipeline")


class PipelineError(RuntimeError):
    pass


def _resolve_ffmpeg_bin() -> str:
    found = shutil.which("ffmpeg")
    if not found:
        raise PipelineError("ffmpeg not found on PATH. Install ffmpeg and ensure it's on PATH.")
    return found


def convert_to_wav(source_path: Path, dest_wav: Path, *, timeout: int = 120) -> None:
    """Mono, 16kHz wav — what the ASR model and the segmenter both expect."""
    ffmpeg = _resolve_ffmpeg_bin()
    command = [
        ffmpeg,
        "-hide_banner",
        "-loglevel",
        "error",
        "-y",
        "-i",
        str(source_path),
        "-vn",
        "-ac",
        "1",
        "-ar",
        "16000",
        str(dest_wav),
    ]
    try:
        proc = subprocess.run(command, capture_output=True, text=True, timeout=timeout, check=False)
    except subprocess.TimeoutExpired as exc:
        raise PipelineError(f"ffmpeg conversion timed out for {source_path.name}") from exc
    if proc.returncode != 0:
        message = (proc.stderr or proc.stdout).strip() or "ffmpeg conversion failed."
        raise PipelineError(message[:4000])


def transcript_path_for(transcripts_dir: Path, relative_path: str) -> Path:
    path = transcripts_dir / f"{relative_path}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def run_pipeline(settings: Settings, store: Store, relative_path: str) -> dict:
    """Transcribe one file (by its library-relative path) end to end.

    Returns the transcript dict that was written. Raises :class:`PipelineError`
    (and records status="error" in the store) on failure instead of letting
    exceptions propagate to callers like the watcher loop, which must keep
    going after one bad file.
    """
    source_path = resolve_safe(settings.data_dir, relative_path)
    if not source_path.is_file():
        raise PipelineError(f"source file not found: {relative_path}")

    stat = source_path.stat()
    if store.is_unchanged(relative_path, stat.st_mtime, stat.st_size):
        return json.loads(transcript_path_for(settings.transcripts_dir, relative_path).read_text(encoding="utf-8"))

    store.upsert(relative_path, status="processing", mtime=stat.st_mtime, size=stat.st_size)
    try:
        with tempfile.TemporaryDirectory(prefix="audible-asr-") as tmpdir:
            wav_path = Path(tmpdir) / "audio.wav"
            convert_to_wav(source_path, wav_path)
            samples, sample_rate = sf.read(str(wav_path), dtype="float32", always_2d=False)

            chunks = segment_samples(
                samples,
                sample_rate,
                min_silence_ms=settings.min_silence_ms,
                max_chunk_seconds=settings.max_chunk_seconds,
                min_chunk_seconds=settings.min_chunk_seconds,
            )
            segments = asr_model.transcribe_segments(settings.asr_model, samples, sample_rate, chunks)
            duration_sec = len(samples) / sample_rate

        transcript = {
            "source": relative_path,
            "model": settings.asr_model,
            "segments": segments,
        }
        out_path = transcript_path_for(settings.transcripts_dir, relative_path)
        out_path.write_text(json.dumps(transcript, ensure_ascii=False, indent=2), encoding="utf-8")

        store.upsert(
            relative_path,
            status="done",
            mtime=stat.st_mtime,
            size=stat.st_size,
            duration_sec=duration_sec,
            error=None,
        )
        return transcript
    except Exception as exc:  # noqa: BLE001 - record and re-raise for the caller to log
        store.upsert(relative_path, status="error", mtime=stat.st_mtime, size=stat.st_size, error=str(exc)[:2000])
        raise
