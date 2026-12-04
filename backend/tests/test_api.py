"""FastAPI TestClient coverage of every route: auth enforcement, library
tree shape, Range-request audio streaming, subtitle lookup, status, and
the go-live scope switch.
"""

from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from app.store import Store


def _client(settings: Settings, store: Store) -> TestClient:
    return TestClient(create_app(settings=settings, store=store))


def test_library_requires_token_when_configured(tmp_path, tmp_store: Store) -> None:
    settings = Settings(data_dir=tmp_path / "data", transcripts_dir=tmp_path / "t", db_path=tmp_path / "d.sqlite3", token="secret")
    settings.data_dir.mkdir(exist_ok=True)
    client = _client(settings, tmp_store)

    resp = client.get("/api/library")
    assert resp.status_code == 401

    resp = client.get("/api/library", headers={"Authorization": "Bearer secret"})
    assert resp.status_code == 200


def test_library_open_when_no_token_configured(tmp_settings: Settings, tmp_store: Store) -> None:
    client = _client(tmp_settings, tmp_store)
    resp = client.get("/api/library")
    assert resp.status_code == 200
    body = resp.json()
    assert body["kind"] == "folder"


def test_library_reflects_files_on_disk(tmp_settings: Settings, tmp_store: Store, synthetic_mp3) -> None:
    relative_path, _ = synthetic_mp3
    client = _client(tmp_settings, tmp_store)

    body = client.get("/api/library").json()

    assert any(child["path"] == relative_path for child in body["children"])


def test_get_audio_full_file(tmp_settings: Settings, tmp_store: Store, synthetic_mp3) -> None:
    relative_path, _ = synthetic_mp3
    client = _client(tmp_settings, tmp_store)

    resp = client.get(f"/api/audio/{relative_path}")

    assert resp.status_code == 200
    assert resp.headers["accept-ranges"] == "bytes"
    expected_size = (tmp_settings.data_dir / relative_path).stat().st_size
    assert len(resp.content) == expected_size


def test_get_audio_range_request_returns_partial_content(
    tmp_settings: Settings, tmp_store: Store, synthetic_mp3
) -> None:
    relative_path, _ = synthetic_mp3
    client = _client(tmp_settings, tmp_store)
    full = client.get(f"/api/audio/{relative_path}").content

    resp = client.get(f"/api/audio/{relative_path}", headers={"Range": "bytes=10-19"})

    assert resp.status_code == 206
    assert resp.content == full[10:20]
    assert resp.headers["content-range"] == f"bytes 10-19/{len(full)}"


def test_get_audio_invalid_range_is_416(tmp_settings: Settings, tmp_store: Store, synthetic_mp3) -> None:
    relative_path, _ = synthetic_mp3
    client = _client(tmp_settings, tmp_store)
    full = client.get(f"/api/audio/{relative_path}").content

    resp = client.get(f"/api/audio/{relative_path}", headers={"Range": f"bytes={len(full) + 100}-"})

    assert resp.status_code == 416


def test_get_audio_missing_file_is_404(tmp_settings: Settings, tmp_store: Store) -> None:
    client = _client(tmp_settings, tmp_store)
    resp = client.get("/api/audio/nope.mp3")
    assert resp.status_code == 404


def test_get_audio_path_escape_is_404(tmp_settings: Settings, tmp_store: Store) -> None:
    client = _client(tmp_settings, tmp_store)
    resp = client.get("/api/audio/..%2F..%2Fsecret.mp3")
    assert resp.status_code == 404


def test_audio_accepts_query_token_without_header(tmp_path, tmp_store: Store) -> None:
    settings = Settings(data_dir=tmp_path / "data", transcripts_dir=tmp_path / "t", db_path=tmp_path / "d.sqlite3", token="secret")
    settings.data_dir.mkdir(exist_ok=True)
    (settings.data_dir / "a.mp3").write_bytes(b"0123456789")
    client = _client(settings, tmp_store)

    resp = client.get("/api/audio/a.mp3")
    assert resp.status_code == 401

    resp = client.get("/api/audio/a.mp3?token=secret")
    assert resp.status_code == 200
    assert resp.content == b"0123456789"


def test_mp4_audio_uses_video_mp4_content_type(tmp_settings: Settings, tmp_store: Store) -> None:
    (tmp_settings.data_dir / "a.mp4").write_bytes(b"fake-mp4")
    client = _client(tmp_settings, tmp_store)

    resp = client.get("/api/audio/a.mp4")

    assert resp.status_code == 200
    assert resp.headers["content-type"] == "video/mp4"


def test_subtitles_404_when_not_transcribed_yet(tmp_settings: Settings, tmp_store: Store, synthetic_mp3) -> None:
    relative_path, _ = synthetic_mp3
    client = _client(tmp_settings, tmp_store)

    resp = client.get(f"/api/subtitles/{relative_path}")

    assert resp.status_code == 404
    assert resp.json()["status"] in ("pending", "unknown")


def test_subtitles_returns_segments_and_status_once_written(
    tmp_settings: Settings, tmp_store: Store, synthetic_mp3
) -> None:
    relative_path, _ = synthetic_mp3
    transcript_path = tmp_settings.transcripts_dir / f"{relative_path}.json"
    transcript_path.parent.mkdir(parents=True, exist_ok=True)
    transcript_path.write_text(
        json.dumps({"source": relative_path, "model": "x", "segments": [{"start": 0, "end": 1, "text": "hi"}]}),
        encoding="utf-8",
    )
    tmp_store.upsert(relative_path, status="done", mtime=1.0, size=1)
    client = _client(tmp_settings, tmp_store)

    resp = client.get(f"/api/subtitles/{relative_path}")

    assert resp.status_code == 200
    body = resp.json()
    assert body["segments"] == [{"start": 0, "end": 1, "text": "hi"}]
    assert body["status"] == "done"


def test_status_endpoint_reports_counts_and_scope(tmp_settings: Settings, tmp_store: Store) -> None:
    tmp_store.upsert("a.mp3", status="done", mtime=1.0, size=1)
    tmp_store.upsert("b.mp3", status="processing", mtime=1.0, size=1)
    client = _client(tmp_settings, tmp_store)

    body = client.get("/api/status").json()

    assert body["counts"] == {"done": 1, "processing": 1}
    assert body["scope"] == "test"
    assert body["processing"] == "b.mp3"


def test_go_live_flips_scope_and_persists(tmp_settings: Settings, tmp_store: Store) -> None:
    client = _client(tmp_settings, tmp_store)

    resp = client.post("/api/go-live")

    assert resp.status_code == 200
    assert resp.json()["scope"] == "all"
    assert client.get("/api/status").json()["scope"] == "all"
