"""Thin CLI used only by script/start.ps1, kept separate from main.py so
these can run without starting the HTTP server or the watcher thread.

    uv run python -m app.cli test-only   # ASR just the 2 test files, then exit
    uv run python -m app.cli go-live     # flip scope to "all", persisted in sqlite
"""

from __future__ import annotations

import sys

from .asr.pipeline import PipelineError, run_pipeline
from .config import get_settings
from .scope import set_scope
from .store import Store


def test_only() -> int:
    settings = get_settings()
    store = Store(settings.db_path)
    print(f"Transcribing {len(settings.test_files)} test file(s) with {settings.asr_model}...")
    failures = 0
    for relative_path in settings.test_files:
        print(f"\n== {relative_path} ==")
        try:
            transcript = run_pipeline(settings, store, relative_path)
            print(f"  {len(transcript['segments'])} segments -> transcripts/{relative_path}.json")
            for segment in transcript["segments"][:3]:
                print(f"    [{segment['start']:.1f}-{segment['end']:.1f}] {segment['text']}")
        except PipelineError as exc:
            failures += 1
            print(f"  FAILED: {exc}")
    if failures:
        print(f"\n{failures} file(s) failed — check the messages above.")
    else:
        print("\nLooks good. Run script/start.ps1 (no flags) to start the server.")
    return 1 if failures else 0


def go_live() -> int:
    settings = get_settings()
    store = Store(settings.db_path)
    set_scope(store, "all")
    print("Scope is now 'all'. The next watcher poll will enqueue every untranscribed mp3 under data/.")
    return 0


def main(argv: list[str] | None = None) -> int:
    argv = argv if argv is not None else sys.argv[1:]
    if len(argv) != 1 or argv[0] not in ("test-only", "go-live"):
        print("usage: python -m app.cli [test-only|go-live]", file=sys.stderr)
        return 2
    return test_only() if argv[0] == "test-only" else go_live()


if __name__ == "__main__":
    raise SystemExit(main())
