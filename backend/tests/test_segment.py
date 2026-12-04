"""Real segmentation against the two real fixture mp3s (DESIGN.md §7) —
no mocking, this is the actual algorithm running on actual audio. We assert
sane, bounded structure rather than exact boundaries, since "sentence
boundary" has no single ground truth to compare against.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

from app.asr.segment import segment_file, segment_samples
from tests.conftest import TEST_FIXTURE_FILES


@pytest.mark.parametrize("relative_path", TEST_FIXTURE_FILES)
def test_segment_file_on_real_fixture(real_data_dir: Path, relative_path: str) -> None:
    audio_path = real_data_dir / relative_path
    assert audio_path.is_file(), f"fixture missing: {audio_path}"

    chunks = segment_file(audio_path, min_silence_ms=400, max_chunk_seconds=20, min_chunk_seconds=1)

    assert len(chunks) > 0, "expected at least one speech chunk"

    previous_end = 0.0
    for chunk in chunks:
        assert chunk.start >= previous_end - 1e-6, "chunks must not go backwards"
        assert chunk.end > chunk.start, "chunk must have positive duration"
        assert chunk.duration <= 20 + 1e-3, "no chunk should exceed max_chunk_seconds"
        previous_end = chunk.end

    # Should cover a meaningful fraction of the file, not just one stray blip.
    total_speech = sum(c.duration for c in chunks)
    assert total_speech > 2.0


def test_segment_samples_empty_audio_returns_no_chunks() -> None:
    silence = np.zeros(16000 * 3, dtype=np.float32)
    assert segment_samples(silence, 16000) == []


def test_segment_samples_short_pause_does_not_split_sentence() -> None:
    sr = 16000
    tone = 0.5 * np.sin(2 * np.pi * 440 * np.arange(int(sr * 1.0)) / sr)
    brief_gap = np.zeros(int(sr * 0.1), dtype=np.float64)  # 100ms, below default 400ms threshold
    tone2 = 0.5 * np.sin(2 * np.pi * 440 * np.arange(int(sr * 1.0)) / sr)
    samples = np.concatenate([tone, brief_gap, tone2]).astype(np.float32)

    chunks = segment_samples(samples, sr, min_silence_ms=400)

    assert len(chunks) == 1, "a sub-threshold pause should not create a boundary"


def test_segment_samples_long_pause_splits_into_two_chunks() -> None:
    sr = 16000
    tone = 0.5 * np.sin(2 * np.pi * 440 * np.arange(int(sr * 1.0)) / sr)
    long_gap = np.zeros(int(sr * 1.0), dtype=np.float64)  # 1s, well above 400ms
    tone2 = 0.5 * np.sin(2 * np.pi * 440 * np.arange(int(sr * 1.0)) / sr)
    samples = np.concatenate([tone, long_gap, tone2]).astype(np.float32)

    chunks = segment_samples(samples, sr, min_silence_ms=400)

    assert len(chunks) == 2
    assert chunks[0].end < chunks[1].start


def test_segment_samples_splits_overlong_chunk() -> None:
    sr = 16000
    tone = 0.5 * np.sin(2 * np.pi * 440 * np.arange(int(sr * 45)) / sr).astype(np.float32)

    chunks = segment_samples(tone, sr, max_chunk_seconds=20.0)

    assert len(chunks) >= 2
    assert all(c.duration <= 20.0 + 1e-3 for c in chunks)


def test_segment_samples_merges_short_chunk_into_neighbor() -> None:
    sr = 16000
    long_tone = 0.5 * np.sin(2 * np.pi * 440 * np.arange(int(sr * 2.0)) / sr)
    gap = np.zeros(int(sr * 1.0), dtype=np.float64)
    short_blip = 0.5 * np.sin(2 * np.pi * 440 * np.arange(int(sr * 0.1)) / sr)  # too short alone
    samples = np.concatenate([long_tone, gap, short_blip]).astype(np.float32)

    chunks = segment_samples(samples, sr, min_silence_ms=400, min_chunk_seconds=1.0)

    assert len(chunks) == 1, "the short trailing blip should be folded into its neighbor"
