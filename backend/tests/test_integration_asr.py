"""Real end-to-end ASR on the two fixture files (DESIGN.md §7) — the one
test in this suite that actually needs the RTX 5080 and a real Qwen3-ASR
model, so it's skipped unless explicitly requested.

Run on the PC after `uv sync --extra media`:

    RUN_GPU_TESTS=1 uv run pytest backend/tests/test_integration_asr.py -v

``script/start.ps1 -TestOnly`` does the equivalent operationally (loads the
model, transcribes just these two files, prints a summary, exits) without
requiring pytest/uv to be wired up — use whichever is more convenient.
"""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from app.asr.pipeline import run_pipeline
from app.config import Settings
from app.store import Store
from tests.conftest import TEST_FIXTURE_FILES

pytestmark = pytest.mark.skipif(
    os.environ.get("RUN_GPU_TESTS") != "1",
    reason="needs a CUDA GPU + the real Qwen3-ASR model; set RUN_GPU_TESTS=1 to run",
)


@pytest.mark.parametrize("relative_path", TEST_FIXTURE_FILES)
def test_real_asr_produces_nonempty_sentence_segments(
    real_data_dir: Path, tmp_path: Path, relative_path: str
) -> None:
    settings = Settings(
        data_dir=real_data_dir,
        transcripts_dir=tmp_path / "transcripts",
        db_path=tmp_path / "index.sqlite3",
    )
    store = Store(settings.db_path)

    transcript = run_pipeline(settings, store, relative_path)

    assert len(transcript["segments"]) > 0
    for segment in transcript["segments"]:
        assert segment["text"].strip()
        assert segment["end"] > segment["start"]
    print(f"\n{relative_path}: {len(transcript['segments'])} segments")
    for segment in transcript["segments"][:5]:
        print(f"  [{segment['start']:.1f}-{segment['end']:.1f}] {segment['text']}")
