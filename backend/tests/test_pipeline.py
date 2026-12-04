"""Pipeline end-to-end except for the actual GPU call: real ffmpeg
conversion, real segmentation, mocked ``transcribe_segments``.
"""

from __future__ import annotations

import json

import pytest

from app.asr import model as asr_model
from app.asr.pipeline import PipelineError, run_pipeline
from app.config import Settings
from app.store import Store


@pytest.fixture()
def fake_transcribe(monkeypatch: pytest.MonkeyPatch):
    calls: list[int] = []

    def fake(asr_model_name, samples, sample_rate, chunks):
        calls.append(len(chunks))
        return [{"start": c.start, "end": c.end, "text": f"chunk {i}"} for i, c in enumerate(chunks)]

    monkeypatch.setattr(asr_model, "transcribe_segments", fake)
    return calls


def test_run_pipeline_writes_transcript_and_marks_done(
    tmp_settings: Settings, tmp_store: Store, synthetic_mp3, fake_transcribe
) -> None:
    relative_path, duration = synthetic_mp3

    transcript = run_pipeline(tmp_settings, tmp_store, relative_path)

    assert transcript["source"] == relative_path
    assert transcript["model"] == tmp_settings.asr_model
    assert len(transcript["segments"]) >= 2  # two tones separated by a gap
    assert all(seg["text"] for seg in transcript["segments"])

    record = tmp_store.get(relative_path)
    assert record.status == "done"
    assert record.duration_sec == pytest.approx(duration, abs=0.5)

    on_disk = json.loads((tmp_settings.transcripts_dir / f"{relative_path}.json").read_text(encoding="utf-8"))
    assert on_disk == transcript


def test_run_pipeline_skips_unchanged_file_on_second_run(
    tmp_settings: Settings, tmp_store: Store, synthetic_mp3, fake_transcribe
) -> None:
    relative_path, _ = synthetic_mp3

    run_pipeline(tmp_settings, tmp_store, relative_path)
    run_pipeline(tmp_settings, tmp_store, relative_path)

    assert len(fake_transcribe) == 1, "second run should have skipped re-transcription"


def test_run_pipeline_reprocesses_when_file_changes(
    tmp_settings: Settings, tmp_store: Store, synthetic_mp3, fake_transcribe
) -> None:
    from tests.conftest import make_tone_mp3

    relative_path, _ = synthetic_mp3
    run_pipeline(tmp_settings, tmp_store, relative_path)

    # Replace the file with different content -> different (mtime, size) fingerprint.
    make_tone_mp3(tmp_settings.data_dir / relative_path, tones=3)
    run_pipeline(tmp_settings, tmp_store, relative_path)

    assert len(fake_transcribe) == 2


def test_run_pipeline_missing_source_raises(tmp_settings: Settings, tmp_store: Store) -> None:
    with pytest.raises(PipelineError):
        run_pipeline(tmp_settings, tmp_store, "nope.mp3")


def test_run_pipeline_records_error_status_on_failure(
    tmp_settings: Settings, tmp_store: Store, synthetic_mp3, monkeypatch: pytest.MonkeyPatch
) -> None:
    relative_path, _ = synthetic_mp3

    def boom(*args, **kwargs):
        raise asr_model.TranscriptionError("GPU exploded")

    monkeypatch.setattr(asr_model, "transcribe_segments", boom)

    with pytest.raises(asr_model.TranscriptionError):
        run_pipeline(tmp_settings, tmp_store, relative_path)

    record = tmp_store.get(relative_path)
    assert record.status == "error"
    assert "GPU exploded" in record.error
