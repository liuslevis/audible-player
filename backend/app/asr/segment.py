"""Silence-gap segmentation: turns one audio file into sentence-ish chunks
with real timestamps, without needing a forced-alignment model.

Qwen3-ASR (see DESIGN.md §4) returns plain text with no timing info. The
trick here is to never ask it to transcribe the whole file at once: split
on pauses in speech first, transcribe each short chunk independently, and
the chunk's own position in the original audio *is* its timestamp. This
module only does the splitting; it is pure CPU/numpy and has no GPU/model
dependency, so it is exercised directly, for real, against the two fixture
mp3s in ``data/`` (see ``tests/test_segment.py``).
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import soundfile as sf

FRAME_MS = 20.0
# How far above the estimated noise floor a frame must be to count as speech.
# Picked empirically: loud enough to survive encoder hiss, forgiving enough
# for quiet narration.
NOISE_FLOOR_MARGIN = 3.0


@dataclass(frozen=True)
class Chunk:
    start: float
    end: float

    @property
    def duration(self) -> float:
        return self.end - self.start


def _frame_rms(samples: np.ndarray, sample_rate: int, frame_ms: float) -> np.ndarray:
    frame_len = max(1, int(sample_rate * frame_ms / 1000.0))
    n_frames = len(samples) // frame_len
    if n_frames == 0:
        return np.zeros(0, dtype=np.float64)
    trimmed = samples[: n_frames * frame_len].reshape(n_frames, frame_len).astype(np.float64)
    return np.sqrt(np.mean(trimmed**2, axis=1))


def _runs(mask: np.ndarray) -> list[tuple[int, int]]:
    """Maximal runs of ``True`` in ``mask`` as inclusive (start_idx, end_idx) pairs."""
    runs: list[tuple[int, int]] = []
    start: int | None = None
    for i, value in enumerate(mask):
        if value and start is None:
            start = i
        elif not value and start is not None:
            runs.append((start, i - 1))
            start = None
    if start is not None:
        runs.append((start, len(mask) - 1))
    return runs


def _merge_short_chunks(chunks: list[Chunk], min_chunk_seconds: float) -> list[Chunk]:
    if not chunks:
        return chunks
    merged = [chunks[0]]
    for chunk in chunks[1:]:
        if merged[-1].duration < min_chunk_seconds:
            merged[-1] = Chunk(merged[-1].start, chunk.end)
        else:
            merged.append(chunk)
    # A short trailing chunk has nowhere later to merge into — fold it back.
    if len(merged) > 1 and merged[-1].duration < min_chunk_seconds:
        last = merged.pop()
        merged[-1] = Chunk(merged[-1].start, last.end)
    return merged


def _split_long_chunks(chunks: list[Chunk], max_chunk_seconds: float) -> list[Chunk]:
    result: list[Chunk] = []
    for chunk in chunks:
        if chunk.duration <= max_chunk_seconds:
            result.append(chunk)
            continue
        pieces = max(1, math.ceil(chunk.duration / max_chunk_seconds))
        piece_len = chunk.duration / pieces
        for i in range(pieces):
            result.append(Chunk(chunk.start + i * piece_len, chunk.start + (i + 1) * piece_len))
    return result


def segment_samples(
    samples: np.ndarray,
    sample_rate: int,
    *,
    min_silence_ms: float = 400.0,
    max_chunk_seconds: float = 20.0,
    min_chunk_seconds: float = 1.0,
    frame_ms: float = FRAME_MS,
) -> list[Chunk]:
    """Pure in-memory version of :func:`segment_file`, used by the tests."""
    if samples.ndim > 1:
        samples = samples.mean(axis=1)
    rms = _frame_rms(samples, sample_rate, frame_ms)
    if len(rms) == 0:
        return []

    noise_floor = float(np.percentile(rms, 15))
    peak = float(np.max(rms))
    # Guards the percentile heuristic against signals with no dynamic range
    # to separate speech from silence (e.g. a constant-level tone): the
    # threshold is never allowed to exceed half the loudest frame, so real
    # signal always clears it. True digital silence (peak == 0) still
    # correctly yields threshold == 0 and no speech.
    threshold = min(max(noise_floor * NOISE_FLOOR_MARGIN, 1e-6), peak * 0.5)
    is_speech = rms > threshold
    if not is_speech.any():
        return []

    frame_duration = frame_ms / 1000.0
    min_silence_frames = max(1, round(min_silence_ms / frame_ms))

    # Silence runs shorter than min_silence_frames are just natural pauses
    # within a sentence, not boundaries — treat those frames as speech too.
    for start, end in _runs(~is_speech):
        if (end - start + 1) < min_silence_frames:
            is_speech[start : end + 1] = True

    chunks = [
        Chunk(start * frame_duration, (end + 1) * frame_duration) for start, end in _runs(is_speech)
    ]
    chunks = _merge_short_chunks(chunks, min_chunk_seconds)
    chunks = _split_long_chunks(chunks, max_chunk_seconds)
    return chunks


def segment_file(
    wav_path: Path,
    *,
    min_silence_ms: float = 400.0,
    max_chunk_seconds: float = 20.0,
    min_chunk_seconds: float = 1.0,
) -> list[Chunk]:
    """Segment a (mono or stereo) wav/mp3 file on disk.

    ``soundfile`` reads mp3 directly on recent libsndfile builds; callers
    that need a guaranteed-mono 16kHz wav for the ASR step itself still go
    through ffmpeg first (see ``pipeline.py``) — this function only needs
    *a* decodable audio file to find chunk boundaries in.
    """
    samples, sample_rate = sf.read(str(wav_path), dtype="float32", always_2d=False)
    return segment_samples(
        samples,
        sample_rate,
        min_silence_ms=min_silence_ms,
        max_chunk_seconds=max_chunk_seconds,
        min_chunk_seconds=min_chunk_seconds,
    )
