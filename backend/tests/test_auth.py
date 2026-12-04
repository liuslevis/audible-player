from __future__ import annotations

from app.auth import check_header_only, check_header_or_query
from app.config import Settings


class FakeRequest:
    def __init__(self, *, authorization: str | None = None, query: dict | None = None) -> None:
        self.headers = {"authorization": authorization} if authorization else {}
        self.query_params = query or {}


def _settings(token: str) -> Settings:
    return Settings(token=token)


def test_no_token_configured_always_passes() -> None:
    settings = _settings("")
    assert check_header_only(FakeRequest(), settings) is True
    assert check_header_or_query(FakeRequest(), settings) is True


def test_header_only_requires_correct_bearer_token() -> None:
    settings = _settings("secret123")
    assert check_header_only(FakeRequest(authorization="Bearer secret123"), settings) is True
    assert check_header_only(FakeRequest(authorization="Bearer wrong"), settings) is False
    assert check_header_only(FakeRequest(), settings) is False


def test_header_only_rejects_non_bearer_scheme() -> None:
    settings = _settings("secret123")
    assert check_header_only(FakeRequest(authorization="Basic secret123"), settings) is False


def test_header_or_query_accepts_query_token() -> None:
    settings = _settings("secret123")
    assert check_header_or_query(FakeRequest(query={"token": "secret123"}), settings) is True
    assert check_header_or_query(FakeRequest(query={"token": "wrong"}), settings) is False


def test_header_or_query_prefers_header_but_accepts_either() -> None:
    settings = _settings("secret123")
    assert check_header_or_query(FakeRequest(authorization="Bearer secret123", query={}), settings) is True
    assert check_header_or_query(FakeRequest(query={"token": "secret123"}), settings) is True
    assert check_header_or_query(FakeRequest(), settings) is False
