from __future__ import annotations

import pytest

from app import cli
from app.asr import model as asr_model
from app.config import Settings
from app.scope import effective_scope
from app.store import Store


@pytest.fixture()
def fake_transcribe(monkeypatch: pytest.MonkeyPatch):
    def fake(asr_model_name, samples, sample_rate, chunks):
        return [{"start": c.start, "end": c.end, "text": "hi"} for c in chunks]

    monkeypatch.setattr(asr_model, "transcribe_segments", fake)


def test_test_only_transcribes_configured_test_files(
    tmp_settings: Settings, monkeypatch: pytest.MonkeyPatch, fake_transcribe, capsys
) -> None:
    for relative_path in tmp_settings.test_files:
        path = tmp_settings.data_dir / relative_path
        path.parent.mkdir(parents=True, exist_ok=True)
        from tests.conftest import make_tone_mp3

        make_tone_mp3(path)

    monkeypatch.setattr(cli, "get_settings", lambda: tmp_settings)

    exit_code = cli.test_only()

    assert exit_code == 0
    store = Store(tmp_settings.db_path)
    for relative_path in tmp_settings.test_files:
        assert store.status_of(relative_path) == "done"
    assert "Transcribing 2 test file" in capsys.readouterr().out


def test_test_only_reports_failure_exit_code(tmp_settings: Settings, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(cli, "get_settings", lambda: tmp_settings)  # test files don't exist on disk
    assert cli.test_only() == 1


def test_go_live_flips_scope(tmp_settings: Settings, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(cli, "get_settings", lambda: tmp_settings)
    assert cli.go_live() == 0
    store = Store(tmp_settings.db_path)
    assert effective_scope(tmp_settings, store) == "all"


def test_main_requires_a_known_subcommand() -> None:
    assert cli.main([]) == 2
    assert cli.main(["bogus"]) == 2
