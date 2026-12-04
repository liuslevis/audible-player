"""Central, env-driven settings.

Nothing here touches the network or the filesystem at import time — every
path is resolved lazily so tests can point ``AUDIBLE_DATA_DIR`` /
``AUDIBLE_TRANSCRIPTS_DIR`` at a temp directory without import-order games.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]

# Qwen3-ASR as used by deepfind-cli; keeping the same default means the two
# projects share one Hugging Face cache entry instead of each downloading
# their own copy.
DEFAULT_ASR_MODEL = "Qwen/Qwen3-ASR-1.7B"

# Segmentation defaults (seconds / ms) — see DESIGN.md §4.
DEFAULT_MIN_SILENCE_MS = 400
DEFAULT_MAX_CHUNK_SECONDS = 20.0
DEFAULT_MIN_CHUNK_SECONDS = 1.0

# The two files ASR'd while in "test" scope (relative to data dir), chosen
# in DESIGN.md §7. Go-live (scope=all) ignores this list entirely.
DEFAULT_TEST_FILES = (
    "童老师音频课1+至2阶/003【磨耳朵】What a Mess!.mp3",
    "童老师音频课1+至2阶/002【正课】What a Mess!-双语讲解.mp3",
)


def _env_path(name: str, default: Path) -> Path:
    raw = os.environ.get(name, "").strip()
    return Path(raw).expanduser().resolve() if raw else default


def _env_float(name: str, default: float) -> float:
    raw = os.environ.get(name, "").strip()
    if not raw:
        return default
    try:
        return float(raw)
    except ValueError:
        return default


def _env_test_files() -> tuple[str, ...]:
    raw = os.environ.get("AUDIBLE_TEST_FILES", "").strip()
    if not raw:
        return DEFAULT_TEST_FILES
    # Pipe-separated so Windows paths with ':' don't get mangled.
    return tuple(part for part in raw.split("|") if part.strip())


@dataclass(frozen=True)
class Settings:
    data_dir: Path = field(default_factory=lambda: _env_path("AUDIBLE_DATA_DIR", REPO_ROOT / "data"))
    transcripts_dir: Path = field(
        default_factory=lambda: _env_path("AUDIBLE_TRANSCRIPTS_DIR", REPO_ROOT / "transcripts")
    )
    db_path: Path = field(default_factory=lambda: _env_path("AUDIBLE_DB_PATH", REPO_ROOT / "index.sqlite3"))
    frontend_dir: Path = field(default_factory=lambda: _env_path("AUDIBLE_FRONTEND_DIR", REPO_ROOT / "frontend"))
    host: str = field(default_factory=lambda: os.environ.get("AUDIBLE_HOST", "0.0.0.0"))
    port: int = field(default_factory=lambda: int(os.environ.get("AUDIBLE_PORT", "61000")))
    token: str = field(default_factory=lambda: os.environ.get("AUDIBLE_TOKEN", "").strip())
    asr_model: str = field(default_factory=lambda: os.environ.get("ASR_MODEL", DEFAULT_ASR_MODEL))
    # "test": only DEFAULT_TEST_FILES/AUDIBLE_TEST_FILES are auto-transcribed.
    # "all": every mp3 under data_dir is auto-transcribed (post go-live).
    scope: str = field(default_factory=lambda: os.environ.get("AUDIBLE_SCOPE", "test").strip().lower())
    test_files: tuple[str, ...] = field(default_factory=_env_test_files)
    min_silence_ms: float = field(default_factory=lambda: _env_float("ASR_MIN_SILENCE_MS", DEFAULT_MIN_SILENCE_MS))
    max_chunk_seconds: float = field(
        default_factory=lambda: _env_float("ASR_MAX_CHUNK_SECONDS", DEFAULT_MAX_CHUNK_SECONDS)
    )
    min_chunk_seconds: float = field(
        default_factory=lambda: _env_float("ASR_MIN_CHUNK_SECONDS", DEFAULT_MIN_CHUNK_SECONDS)
    )
    watch_poll_seconds: float = field(default_factory=lambda: _env_float("AUDIBLE_WATCH_POLL_SECONDS", 5.0))


def get_settings() -> Settings:
    """Fresh settings snapshot.

    Deliberately not cached: tests mutate ``os.environ`` per-case and expect
    a new :class:`Settings` to pick that up without import-order tricks.
    """
    return Settings()
