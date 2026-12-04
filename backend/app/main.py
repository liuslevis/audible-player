"""FastAPI app: library browsing, audio streaming, subtitles, status, go-live.

``create_app()`` takes an optional :class:`Settings` so tests can point it
at a temp ``data_dir``/``db_path`` without env-var gymnastics; ``main()`` is
the uvicorn entrypoint used by ``script/start.ps1``.
"""

from __future__ import annotations

import json
import mimetypes
import re
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles

from .auth import require_auth, require_auth_header_or_query
from .config import Settings, get_settings
from .library import FileNode, FolderNode, PathEscapeError, resolve_safe, scan_library
from .scope import effective_scope, set_scope
from .store import Store
from .watcher import start_watcher_thread

_RANGE_RE = re.compile(r"bytes=(\d*)-(\d*)")
_CHUNK_SIZE = 1024 * 1024


def _node_to_dict(node: FolderNode | FileNode) -> dict:
    if isinstance(node, FileNode):
        return {
            "name": node.name,
            "path": node.path,
            "kind": "file",
            "status": node.status,
            "duration_sec": node.duration_sec,
        }
    return {
        "name": node.name,
        "path": node.path,
        "kind": "folder",
        "children": [_node_to_dict(child) for child in node.children],
    }


def create_app(
    settings: Settings | None = None,
    store: Store | None = None,
    *,
    start_watcher: bool = False,
) -> FastAPI:
    """Build the app.

    ``start_watcher`` is opt-in and off by default so importing/testing this
    module never spins up a background ASR thread as a side effect; the real
    server entrypoint (:func:`main`) turns it on.
    """
    settings = settings or get_settings()
    store = store or Store(settings.db_path)

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        stop_event = None
        if start_watcher:
            _thread, stop_event = start_watcher_thread(settings, store)
        try:
            yield
        finally:
            if stop_event is not None:
                stop_event.set()

    app = FastAPI(title="audible-player backend", lifespan=lifespan)
    app.state.settings = settings
    app.state.store = store

    # Funnel/tailnet access is public, so CORS is wide open.
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.get("/api/library")
    def get_library(_auth: None = Depends(require_auth)) -> dict:
        durations = store.all_durations()
        tree = scan_library(
            settings.data_dir,
            status_lookup=store.status_of,
            duration_lookup=lambda rel: durations.get(rel),
        )
        return _node_to_dict(tree)

    @app.get("/api/status")
    def get_status(_auth: None = Depends(require_auth)) -> dict:
        return {
            "counts": store.counts(),
            "scope": effective_scope(settings, store),
            "processing": store.current_processing(),
        }

    @app.post("/api/go-live")
    def go_live(_auth: None = Depends(require_auth)) -> dict:
        set_scope(store, "all")
        return {"scope": effective_scope(settings, store)}

    @app.get("/api/subtitles/{path:path}")
    def get_subtitles(path: str, _auth: None = Depends(require_auth_header_or_query)):
        try:
            resolve_safe(settings.data_dir, path)
            transcript_path = resolve_safe(settings.transcripts_dir, f"{path}.json")
        except PathEscapeError as exc:
            raise HTTPException(status_code=404, detail="not found") from exc

        status = store.status_of(path)
        if not transcript_path.is_file():
            return JSONResponse({"segments": [], "status": status}, status_code=404)

        try:
            data = json.loads(transcript_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise HTTPException(status_code=500, detail="corrupt transcript") from exc
        data["status"] = status
        return data

    @app.get("/api/audio/{path:path}")
    def get_audio(path: str, request: Request, _auth: None = Depends(require_auth_header_or_query)):
        try:
            file_path = resolve_safe(settings.data_dir, path)
        except PathEscapeError as exc:
            raise HTTPException(status_code=404, detail="not found") from exc
        if not file_path.is_file():
            raise HTTPException(status_code=404, detail="not found")

        return _stream_file(file_path, request.headers.get("range"))

    # Mounted last so it never shadows /api/* — serves index.html, the
    # manifest, service worker, css/js and icons for the PWA, same origin
    # as the API (simplest possible setup behind a single tailscale funnel
    # URL: no separate static host, no cross-origin token headaches).
    if settings.frontend_dir.is_dir():
        app.mount("/", StaticFiles(directory=settings.frontend_dir, html=True), name="frontend")

    return app


def _stream_file(file_path: Path, range_header: str | None) -> StreamingResponse:
    file_size = file_path.stat().st_size
    media_type = mimetypes.guess_type(file_path.name)[0] or "application/octet-stream"

    if range_header:
        match = _RANGE_RE.match(range_header)
        if not match:
            raise HTTPException(status_code=416, detail="invalid range")
        start_raw, end_raw = match.groups()
        start = int(start_raw) if start_raw else 0
        end = min(int(end_raw), file_size - 1) if end_raw else file_size - 1
        if start > end or start >= file_size:
            raise HTTPException(
                status_code=416,
                detail="range not satisfiable",
                headers={"Content-Range": f"bytes */{file_size}"},
            )
        length = end - start + 1
        headers = {
            "Content-Range": f"bytes {start}-{end}/{file_size}",
            "Accept-Ranges": "bytes",
            "Content-Length": str(length),
        }
        return StreamingResponse(
            _read_range(file_path, start, length),
            status_code=206,
            media_type=media_type,
            headers=headers,
        )

    headers = {"Accept-Ranges": "bytes", "Content-Length": str(file_size)}
    return StreamingResponse(_read_range(file_path, 0, file_size), media_type=media_type, headers=headers)


def _read_range(file_path: Path, start: int, length: int):
    with open(file_path, "rb") as handle:
        handle.seek(start)
        remaining = length
        while remaining > 0:
            chunk = handle.read(min(_CHUNK_SIZE, remaining))
            if not chunk:
                break
            remaining -= len(chunk)
            yield chunk


# No eager module-level `app = create_app()` on purpose: building it opens a
# sqlite connection and (via create_app's lifespan) can start the watcher
# thread, both real I/O side effects that should only happen for an actual
# run, never just from importing this module (tests import `create_app`
# directly with their own throwaway settings). Run the server with
# `python -m app.main` / the `audible-player` console script, which both
# call `main()` below; if you need the ASGI-factory form instead, use
# `uvicorn --factory app.main:create_app`.


def main() -> None:
    import uvicorn

    settings = get_settings()
    server_app = create_app(settings=settings, start_watcher=True)
    uvicorn.run(server_app, host=settings.host, port=settings.port)


if __name__ == "__main__":
    main()
