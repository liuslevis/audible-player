"""Bearer-token auth, timing-safe compare — mirrors deepfind-cli's web_api.py.

Two flavors are exposed because the browser can't attach custom headers to
the requests it issues for ``<audio src>`` / service-worker media fetches:

- ``require_auth`` — header-only, used by the JSON API.
- ``require_auth_header_or_query`` — also accepts ``?token=`` for the audio
  and subtitle byte-stream routes.

If no token is configured (``Settings.token == ""``), auth is a no-op.
``script/start.ps1`` deliberately uses this mode for public access.
"""

from __future__ import annotations

import secrets

from fastapi import HTTPException, Request

from .config import Settings


def _matches(provided: str, token: str) -> bool:
    return bool(provided) and secrets.compare_digest(provided.encode("utf-8"), token.encode("utf-8"))


def _bearer_token(request: Request) -> str:
    header = request.headers.get("authorization") or ""
    if header[:7].lower() == "bearer ":
        return header[7:].strip()
    return ""


def check_header_only(request: Request, settings: Settings) -> bool:
    """Pure predicate, no FastAPI wiring — easy to unit test directly."""
    if not settings.token:
        return True
    return _matches(_bearer_token(request), settings.token)


def check_header_or_query(request: Request, settings: Settings) -> bool:
    if not settings.token:
        return True
    if _matches(_bearer_token(request), settings.token):
        return True
    return _matches(request.query_params.get("token", ""), settings.token)


def require_auth(request: Request) -> None:
    """FastAPI dependency: header-only. Raises 401 on failure.

    Reads ``request.app.state.settings`` — the exact :class:`Settings`
    instance ``create_app()`` was built with — rather than re-reading env
    vars, so each app instance enforces its own token even in tests that
    construct several apps with different settings in one process.
    """
    if not check_header_only(request, request.app.state.settings):
        raise HTTPException(status_code=401, detail="unauthorized")


def require_auth_header_or_query(request: Request) -> None:
    """FastAPI dependency: header or ``?token=``. Raises 401 on failure."""
    if not check_header_or_query(request, request.app.state.settings):
        raise HTTPException(status_code=401, detail="unauthorized")
