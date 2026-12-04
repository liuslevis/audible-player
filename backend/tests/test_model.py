"""Model loading/caching, mirrored from deepfind-cli/tests/test_asr.py: fake
``torch``/``qwen_asr`` in sys.modules so this runs without a GPU, while still
exercising the real "don't re-download if cached" logic.
"""

from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from app.asr import model as asr_model


@pytest.fixture(autouse=True)
def _reset_model_cache():
    asr_model._CACHED_MODEL = None
    asr_model._CACHED_MODEL_NAME = None
    yield
    asr_model._CACHED_MODEL = None
    asr_model._CACHED_MODEL_NAME = None


def _make_snapshot(hub_dir: Path, revision: str = "rev123") -> Path:
    snapshot_dir = hub_dir / "models--Qwen--Qwen3-ASR-1.7B" / "snapshots" / revision
    snapshot_dir.mkdir(parents=True, exist_ok=True)
    refs_dir = hub_dir / "models--Qwen--Qwen3-ASR-1.7B" / "refs"
    refs_dir.mkdir(parents=True, exist_ok=True)
    (refs_dir / "main").write_text(f"{revision}\n", encoding="utf-8")
    return snapshot_dir


def test_resolve_model_source_uses_cached_snapshot(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    hub_dir = tmp_path / "hub"
    snapshot_dir = _make_snapshot(hub_dir)
    monkeypatch.setenv("HUGGINGFACE_HUB_CACHE", str(hub_dir))

    assert asr_model.resolve_model_source("Qwen/Qwen3-ASR-1.7B") == str(snapshot_dir)


def test_resolve_model_source_falls_back_to_bare_name_when_uncached(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(asr_model, "_candidate_hf_cache_dirs", lambda: [tmp_path / "empty-hub"])
    assert asr_model.resolve_model_source("Qwen/Qwen3-ASR-1.7B") == "Qwen/Qwen3-ASR-1.7B"


def test_resolve_model_source_prefers_local_path(tmp_path: Path) -> None:
    local_model_dir = tmp_path / "my-local-model"
    local_model_dir.mkdir()
    assert asr_model.resolve_model_source(str(local_model_dir)) == str(local_model_dir.resolve())


def test_load_model_rejects_missing_torch(monkeypatch: pytest.MonkeyPatch) -> None:
    # A None entry in sys.modules makes `import torch` raise ImportError,
    # without needing torch to actually be absent from the environment.
    monkeypatch.setitem(sys.modules, "torch", None)

    with pytest.raises(asr_model.MissingDependencyError):
        asr_model.load_model("Qwen/Qwen3-ASR-1.7B")


def test_load_model_rejects_cpu_only_pytorch(monkeypatch: pytest.MonkeyPatch) -> None:
    fake_torch = SimpleNamespace(cuda=SimpleNamespace(is_available=lambda: False), version=SimpleNamespace(cuda=None))
    monkeypatch.setitem(sys.modules, "torch", fake_torch)

    with pytest.raises(asr_model.TranscriptionError, match="CUDA"):
        asr_model.load_model("Qwen/Qwen3-ASR-1.7B")


def test_load_model_rejects_missing_qwen_asr_package(monkeypatch: pytest.MonkeyPatch) -> None:
    fake_torch = SimpleNamespace(cuda=SimpleNamespace(is_available=lambda: True), version=SimpleNamespace(cuda="13.0"))
    monkeypatch.setitem(sys.modules, "torch", fake_torch)
    monkeypatch.setitem(sys.modules, "qwen_asr", None)

    with pytest.raises(asr_model.MissingDependencyError):
        asr_model.load_model("Qwen/Qwen3-ASR-1.7B")


def test_load_model_rejects_incompatible_qwen_asr_package(monkeypatch: pytest.MonkeyPatch) -> None:
    fake_torch = SimpleNamespace(cuda=SimpleNamespace(is_available=lambda: True), version=SimpleNamespace(cuda="13.0"))
    monkeypatch.setitem(sys.modules, "torch", fake_torch)
    monkeypatch.setitem(sys.modules, "qwen_asr", SimpleNamespace())

    with pytest.raises(asr_model.TranscriptionError, match="Qwen3ASRModel"):
        asr_model.load_model("Qwen/Qwen3-ASR-1.7B")


def test_load_model_uses_cached_snapshot_and_caches_in_memory(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    hub_dir = tmp_path / "hub"
    snapshot_dir = _make_snapshot(hub_dir)
    monkeypatch.setenv("HUGGINGFACE_HUB_CACHE", str(hub_dir))

    fake_torch = SimpleNamespace(
        cuda=SimpleNamespace(is_available=lambda: True),
        version=SimpleNamespace(cuda="13.0"),
        bfloat16=object(),
    )
    monkeypatch.setitem(sys.modules, "torch", fake_torch)

    from_pretrained = MagicMock(return_value=object())
    fake_qwen_asr = SimpleNamespace(Qwen3ASRModel=SimpleNamespace(from_pretrained=from_pretrained))
    monkeypatch.setitem(sys.modules, "qwen_asr", fake_qwen_asr)

    model_a = asr_model.load_model("Qwen/Qwen3-ASR-1.7B")
    model_b = asr_model.load_model("Qwen/Qwen3-ASR-1.7B")  # should reuse cache, not reload

    assert model_a is model_b
    from_pretrained.assert_called_once()
    assert from_pretrained.call_args.args[0] == str(snapshot_dir)
    assert from_pretrained.call_args.kwargs["dtype"] is fake_torch.bfloat16
    assert from_pretrained.call_args.kwargs["device_map"] == "cuda:0"


def test_transcribe_chunk_extracts_text_from_model_result() -> None:
    fake_model = MagicMock()
    fake_model.transcribe.return_value = "  hello world  "
    import numpy as np

    text = asr_model.transcribe_chunk(fake_model, np.zeros(1600, dtype=np.float32), 16000)

    assert text == "hello world"
    fake_model.transcribe.assert_called_once()


def test_transcribe_segments_skips_empty_text(monkeypatch: pytest.MonkeyPatch) -> None:
    import numpy as np

    from app.asr.segment import Chunk

    fake_model = object()
    monkeypatch.setattr(asr_model, "load_model", lambda name: fake_model)

    texts = iter(["hello", "", "world"])
    monkeypatch.setattr(asr_model, "transcribe_chunk", lambda model, samples, sr: next(texts))

    samples = np.zeros(16000 * 3, dtype=np.float32)
    chunks = [Chunk(0, 1), Chunk(1, 2), Chunk(2, 3)]

    segments = asr_model.transcribe_segments("Qwen/Qwen3-ASR-1.7B", samples, 16000, chunks)

    assert [s["text"] for s in segments] == ["hello", "world"]
    assert segments[0]["start"] == 0 and segments[0]["end"] == 1
