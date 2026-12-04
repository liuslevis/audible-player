"""Qwen3-ASR loading + transcription, patterned directly after
``deepfind-cli/deepfind/asr.py`` (same model, same cache-before-download
behavior, same "serialize all GPU work" semaphore). Kept intentionally
simpler than deepfind-cli's version: this app only ever runs one ASR
pipeline at a time, so a single cached model slot is enough — no
multi-slot reaper needed.

Both ``torch`` and ``qwen_asr`` are imported lazily, inside functions, so
this module itself can be imported (and its cache-resolution logic unit
tested) on a machine — or in a sandbox — without either installed. Tests
replace them in ``sys.modules`` exactly like
``deepfind-cli/tests/test_asr.py`` does.
"""

from __future__ import annotations

import logging
import os
import tempfile
from pathlib import Path
from threading import Lock
from typing import Any

import soundfile as sf

from .segment import Chunk

logger = logging.getLogger("audible_player.asr")


class MissingDependencyError(RuntimeError):
    """Required package (torch / qwen_asr) is not installed."""


class TranscriptionError(RuntimeError):
    """Model loading or inference failed."""


def _candidate_hf_cache_dirs() -> list[Path]:
    cache_dirs: list[Path] = []
    env_cache = os.environ.get("HUGGINGFACE_HUB_CACHE")
    env_home = os.environ.get("HF_HOME")
    if env_cache:
        cache_dirs.append(Path(env_cache).expanduser())
    if env_home:
        cache_dirs.append(Path(env_home).expanduser() / "hub")
    cache_dirs.append(Path.home() / ".cache" / "huggingface" / "hub")

    unique: list[Path] = []
    for cache_dir in cache_dirs:
        if cache_dir not in unique:
            unique.append(cache_dir)
    return unique


def _resolve_cached_hf_snapshot(model_name: str) -> Path | None:
    """Find an already-downloaded snapshot for ``model_name``, if any.

    This is the "dont dl a new model if exists" check: Hugging Face caches
    models under ``models--<org>--<repo>/snapshots/<revision>``. We prefer
    the revision ``refs/main`` points at, falling back to the only snapshot
    present if there's exactly one.
    """
    if "/" not in model_name:
        return None

    repo_dirname = f"models--{model_name.replace('/', '--')}"
    for cache_dir in _candidate_hf_cache_dirs():
        repo_dir = cache_dir / repo_dirname
        snapshots_dir = repo_dir / "snapshots"
        if not snapshots_dir.is_dir():
            continue

        ref_file = repo_dir / "refs" / "main"
        if ref_file.is_file():
            revision = ref_file.read_text(encoding="utf-8").strip()
            snapshot_dir = snapshots_dir / revision
            if revision and snapshot_dir.is_dir():
                return snapshot_dir

        candidates = sorted(p for p in snapshots_dir.iterdir() if p.is_dir())
        if len(candidates) == 1:
            return candidates[0]

    return None


def resolve_model_source(model_name: str) -> str:
    """Local path override, else cached HF snapshot, else the bare model id
    (which triggers a download the first time it's actually loaded)."""
    local_path = Path(model_name).expanduser()
    if local_path.exists():
        return str(local_path.resolve())

    cached = _resolve_cached_hf_snapshot(model_name)
    if cached is not None:
        return str(cached)

    return model_name


_MODEL_LOCK = Lock()
_CACHED_MODEL_NAME: str | None = None
_CACHED_MODEL: Any = None


def load_model(model_name: str) -> Any:
    """Load (or reuse the already-loaded) Qwen3-ASR model. Requires CUDA."""
    global _CACHED_MODEL_NAME, _CACHED_MODEL

    with _MODEL_LOCK:
        if _CACHED_MODEL is not None and _CACHED_MODEL_NAME == model_name:
            return _CACHED_MODEL

        try:
            import torch
        except ImportError as exc:
            raise MissingDependencyError(
                "torch is not installed. Install the 'media' extra: uv sync --extra media"
            ) from exc

        if not torch.cuda.is_available():
            raise TranscriptionError(
                "CUDA ASR requires an NVIDIA GPU and a CUDA-enabled PyTorch build; "
                f"installed torch reports CUDA {getattr(torch.version, 'cuda', None) or 'unavailable'}."
            )

        try:
            import qwen_asr
        except ImportError as exc:
            raise MissingDependencyError(
                "qwen_asr is not installed. Install the 'media' extra: uv sync --extra media"
            ) from exc
        model_class = getattr(qwen_asr, "Qwen3ASRModel", None)
        if model_class is None:
            raise TranscriptionError(
                "Installed qwen_asr is incompatible: expected Qwen3ASRModel. "
                "Install a current qwen-asr release."
            )

        source = resolve_model_source(model_name)
        if source != model_name:
            logger.info("Using cached ASR model '%s' from %s", model_name, source)
        else:
            logger.info("ASR model '%s' not found in cache; this will download it.", model_name)

        try:
            model = model_class.from_pretrained(source, dtype=torch.bfloat16, device_map="cuda:0")
        except Exception as exc:  # noqa: BLE001 - surface as our own error type
            raise TranscriptionError(f"Failed to load ASR model '{model_name}': {exc}") from exc

        _CACHED_MODEL = model
        _CACHED_MODEL_NAME = model_name
        return model


def unload_model() -> None:
    """Drop the cached model and release its GPU memory. Used on shutdown."""
    global _CACHED_MODEL_NAME, _CACHED_MODEL
    with _MODEL_LOCK:
        _CACHED_MODEL = None
        _CACHED_MODEL_NAME = None
        try:
            import torch

            if torch.cuda.is_available():
                torch.cuda.empty_cache()
        except ImportError:
            pass


def _extract_text(result: Any) -> str:
    if isinstance(result, str):
        return result.strip()
    if isinstance(result, list):
        return "\n".join(filter(None, (_extract_text(item) for item in result))).strip()
    if hasattr(result, "text"):
        return str(result.text).strip()
    return str(result).strip()


def transcribe_chunk(model: Any, samples, sample_rate: int) -> str:
    """Transcribe one short (already-segmented) clip.

    ``qwen_asr``'s public API transcribes from a file path, so the clip is
    written to a short-lived temp wav rather than piped in-memory.
    """
    with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as handle:
        tmp_path = Path(handle.name)
    try:
        sf.write(str(tmp_path), samples, sample_rate)
        result = model.transcribe(str(tmp_path))
        return _extract_text(result)
    except Exception as exc:  # noqa: BLE001
        raise TranscriptionError(f"Failed transcribing chunk: {exc}") from exc
    finally:
        tmp_path.unlink(missing_ok=True)


def transcribe_segments(
    asr_model_name: str,
    samples,
    sample_rate: int,
    chunks: list[Chunk],
) -> list[dict]:
    """Transcribe every chunk, dropping ones that come back empty (silence
    misclassified as speech)."""
    model = load_model(asr_model_name)
    segments: list[dict] = []
    for chunk in chunks:
        start_sample = int(chunk.start * sample_rate)
        end_sample = int(chunk.end * sample_rate)
        clip = samples[start_sample:end_sample]
        text = transcribe_chunk(model, clip, sample_rate)
        if text:
            segments.append({"start": chunk.start, "end": chunk.end, "text": text})
    return segments
