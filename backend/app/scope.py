"""Resolves which auto-ASR scope is active right now.

``Settings.scope`` is just the boot-time default (from the ``AUDIBLE_SCOPE``
env var). The actual switch is durable and lives in the sqlite ``meta``
table so that hitting ``POST /api/go-live`` sticks across restarts instead
of reverting to whatever the env var says next time the server starts.
"""

from __future__ import annotations

from .config import Settings
from .store import Store

META_KEY = "scope"


def effective_scope(settings: Settings, store: Store) -> str:
    return store.get_meta(META_KEY) or settings.scope


def set_scope(store: Store, scope: str) -> None:
    if scope not in ("test", "all"):
        raise ValueError(f"invalid scope: {scope!r}")
    store.set_meta(META_KEY, scope)


def is_auto_asr_candidate(settings: Settings, store: Store, relative_path: str) -> bool:
    """Whether ``relative_path`` should be auto-transcribed under the current scope."""
    if effective_scope(settings, store) == "all":
        return True
    return relative_path in settings.test_files
