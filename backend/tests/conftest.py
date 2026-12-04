"""Shared pytest fixtures: a disposable data_dir/transcripts_dir/db for every
test except test_segment.py, which deliberately points at the real two
fixture mp3s described in DESIGN.md §7.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from app.config import Settings
from app.store import Store

REPO_ROOT = Path(__file__).resolve().parents[2]
REAL_DATA_DIR = REPO_ROOT / "data"

# The two files chosen in DESIGN.md §7 for "ASR two mp3 files for testing".
TEST_FIXTURE_FILES = (
    "童老师音频课1+至2阶/003【磨耳朵】What a Mess!.mp3",
    "童老师音频课1+至2阶/002【正课】What a Mess!-双语讲解.mp3",
)


@pytest.fixture()
def real_data_dir() -> Path:
    """The real course-audio folder — read-only, never written to by tests."""
    return REAL_DATA_DIR


def make_tone_mp3(dest: Path, *, tones: int = 2, tone_seconds: float = 2.0, gap_seconds: float = 1.0) -> float:
    """Synthesize a small mp3 with silence gaps, so pipeline/segmentation
    tests have a real (not copyrighted) audio file with clear chunk
    boundaries, instead of depending on the owner's course content.
    """
    inputs: list[str] = []
    labels: list[str] = []
    for i in range(tones):
        freq = 440 + i * 220
        inputs += ["-f", "lavfi", "-i", f"sine=frequency={freq}:duration={tone_seconds}"]
        labels.append(f"[{2 * i}:a]")
        if i != tones - 1:
            inputs += ["-f", "lavfi", "-i", f"anullsrc=r=16000:cl=mono:d={gap_seconds}"]
            labels.append(f"[{2 * i + 1}:a]")
    filter_complex = "".join(labels) + f"concat=n={len(labels)}:v=0:a=1[out]"
    command = [
        "ffmpeg",
        "-hide_banner",
        "-loglevel",
        "error",
        "-y",
        *inputs,
        "-filter_complex",
        filter_complex,
        "-map",
        "[out]",
        "-ar",
        "16000",
        "-ac",
        "1",
        str(dest),
    ]
    subprocess.run(command, check=True, capture_output=True)
    return tones * tone_seconds + (tones - 1) * gap_seconds


@pytest.fixture()
def tmp_settings(tmp_path: Path) -> Settings:
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    return Settings(
        data_dir=data_dir,
        transcripts_dir=tmp_path / "transcripts",
        db_path=tmp_path / "index.sqlite3",
        token="",
        scope="test",
        test_files=TEST_FIXTURE_FILES,
    )


@pytest.fixture()
def tmp_store(tmp_settings: Settings) -> Store:
    store = Store(tmp_settings.db_path)
    yield store
    store.close()


@pytest.fixture()
def synthetic_mp3(tmp_settings: Settings) -> tuple[str, float]:
    """One small synthetic mp3 (two tones separated by a silent gap) placed
    directly under the temp data_dir. Returns (relative_path, duration_sec).
    """
    relative_path = "sample.mp3"
    dest = tmp_settings.data_dir / relative_path
    duration = make_tone_mp3(dest)
    return relative_path, duration
