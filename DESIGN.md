# Audible Player — Design

A PWA for listening to mp3 audiobooks/courses with synced, tappable subtitles.
Backend runs on the owner's Windows PC (RTX 5080 GPU) and watches a local `data/`
folder; frontend is a installable, iPhone-first PWA that talks to it over
Tailscale.

## 0. Corrections to the original brief (read this first)

- **"we got 5080 on PC"** — there is no ASR HTTP server on port 5080.
  `~/dev/deepfind-cli` was inspected and it never calls out to a port 5080
  anywhere; instead it loads **Qwen/Qwen3-ASR-1.7B directly in-process** via
  the `qwen_asr` Python package, on CUDA, and its README's GPU check
  (`torch.cuda.get_device_name(0)`) is how you'd confirm the card. "5080"
  is the **RTX 5080 GPU**, not a port. This backend follows the same
  pattern: load the model in-process on the machine that runs `script/start.ps1`,
  not call a remote ASR service.
- **"dont dl a new model if exists"** — reused verbatim from deepfind-cli:
  before loading, check the Hugging Face hub cache
  (`HUGGINGFACE_HUB_CACHE` / `HF_HOME` / `~/.cache/huggingface/hub`) for an
  existing `models--Qwen--Qwen3-ASR-1.7B` snapshot and load from there;
  only hit the network if it's missing. See `backend/app/asr/model.py`.
- **Sentence-level timestamps** — Qwen3-ASR (as used by deepfind-cli) returns
  **plain text only, no timestamps**. To highlight "the sentence being read
  now" we need to know where each sentence starts/ends in the audio. Rather
  than transcribe the whole file in one shot, this backend **splits audio into
  silence-bounded chunks first** (a pause in speech ≈ a sentence/phrase
  boundary), ASRs each chunk independently, and uses the chunk's position in
  the original audio as its timestamp. No forced-alignment model needed, no
  extra GPU cost. See §4.
- I do not have GPU/CUDA access in my own sandbox, so I cannot personally run
  the real Qwen3-ASR model end-to-end. Everything that doesn't need a GPU
  (library scan, API, auth, audio streaming, silence segmentation, frontend)
  is built and tested for real in this session. The model-loading and
  transcription code is written to mirror deepfind-cli's tested patterns and
  unit-tested with the model mocked out (same technique as
  `deepfind-cli/tests/test_asr.py`), but **the actual 2-file ASR test run
  has to happen on your PC** — `script/start.ps1 -TestOnly` is built for
  exactly that, see §7.

## 1. Scope decisions (confirmed with the owner)

| Question | Decision |
|---|---|
| Start script format | PowerShell (`script/start.ps1`) |
| Tailscale exposure | Public internet via `tailscale funnel` → backend requires a bearer token (see §5) |
| Offline playback | Stream only for v1. App shell (HTML/CSS/JS/icons) is cached by the service worker so the app *installs and opens* offline, but audio always streams live. |
| ASR timestamp granularity | Sentence-ish, derived from silence-gap segmentation (see §4), not provided by the model itself |

## 2. Folder layout

```
audible-player/
  DESIGN.md
  data/                          existing, user-managed mp3 library (read by backend, never written to)
  transcripts/                   auto-generated, mirrors data/'s relative paths, one .json per mp3
  index.sqlite3                  processing status per file (pending/processing/done/error, mtime+size fingerprint)
  backend/
    pyproject.toml
    app/
      main.py                    FastAPI app + routes
      config.py                  Settings (env-driven)
      auth.py                    bearer-token dependency
      library.py                 folder-tree scan, path sandboxing under data/
      store.py                   sqlite status index
      watcher.py                 polls data/ for new/changed mp3s, enqueues pipeline
      asr/
        segment.py               silence-gap segmentation (soundfile + numpy, CPU, real + tested)
        model.py                 Qwen3-ASR load/cache/transcribe (mirrors deepfind-cli asr.py)
        pipeline.py              ffmpeg->segment->transcribe->write transcripts/*.json
    tests/
      test_library.py
      test_auth.py
      test_segment.py            runs against the 2 real fixture files in data/
      test_model.py              torch/qwen_asr mocked, mirrors deepfind-cli's test_asr.py
      test_pipeline.py           mocked ASR, real segmentation
      test_watcher.py            scope/candidate selection, one bad file doesn't stop the loop
      test_api.py                FastAPI TestClient
      test_cli.py                script/start.ps1's -TestOnly / -GoLive entrypoints
      test_integration_asr.py    REAL model, skipped unless RUN_GPU_TESTS=1 (run on the PC)
  frontend/
    index.html
    manifest.webmanifest
    sw.js
    css/app.css
    js/{app,api,player,library,transcript}.js
    icons/
    tests/
      transcript.test.mjs        node --test, pure logic (no browser needed)
  script/
    start.ps1
    install-autostart.ps1       registers a Windows Scheduled Task (run at login), see §7a
    uninstall-autostart.ps1
    stop.ps1                    stop a running instance regardless of how it was started
    README.md
```

## 3. Backend API (port 61000)

The backend serves the frontend too: `frontend/` is mounted as static
files at `/` (after every `/api/*` route, so it never shadows them). One
process, one port, one `tailscale funnel` target — no separate static
host, no cross-origin token headaches for `fetch`/`<audio src>`.

All JSON endpoints require `Authorization: Bearer <token>`. `/api/audio` and
`/api/subtitles` additionally accept `?token=...` because the HTML
`<audio src>` and service-worker fetches can't attach custom headers
(the browser issues those GETs itself, including Range requests for
scrubbing). The frontend requests a token-bearing URL by appending the
query param it already holds.

| Method | Path | Notes |
|---|---|---|
| GET | `/api/library` | Recursive folder tree under `data/`. Each file node: `{name, path, status, duration_sec}`. `path` is relative, URL-encoded per segment, never absolute. |
| GET | `/api/audio/{path}` | Streams the mp3 with HTTP Range support (206 partial content) so scrubbing/seeking works without downloading the whole file. |
| GET | `/api/subtitles/{path}` | Returns `{segments: [{start, end, text}], status}` from `transcripts/{path}.json`. 404 + `status` if not transcribed yet. |
| GET | `/api/status` | Queue/processing status: counts of pending/processing/done/error, current file being transcribed. Frontend polls this to show a "transcribing…" badge in the playlist. |
| POST | `/api/go-live` | Flips scope from `test` to `all` and enqueues every untranscribed file under `data/`. Idempotent. |

Path handling: every `{path}` is resolved against `data/` and rejected
(404) if it escapes the root (`..`, absolute paths, symlink traversal) —
checked with `Path.resolve()` + `is_relative_to()`.

## 4. ASR pipeline

For a given mp3:

1. `ffmpeg -ac 1 -ar 16000` → mono 16kHz wav (matches deepfind-cli's
   preprocessing, what Qwen3-ASR expects).
2. **Silence-gap segmentation** (`asr/segment.py`, pure CPU, real code + real
   tests): compute short-time RMS energy, flag runs below a noise-floor
   threshold lasting ≥ `MIN_SILENCE_MS` (default 400ms) as boundaries, merge
   the speech between boundaries into chunks capped at
   `MAX_CHUNK_SECONDS` (default 20s, so one long unbroken sentence doesn't
   starve the UI of highlight granularity) and floored at
   `MIN_CHUNK_SECONDS` (default 1s, so you don't ASR tiny breath-noises as
   their own chunk — short chunks are merged into a neighbor). Output:
   list of `(start_sec, end_sec)` in the original file's timeline.
3. For each chunk, slice the wav and transcribe with the cached Qwen3-ASR
   model (`asr/model.py`, one serialized GPU slot — same
   `gpu_asr_slot()`-style semaphore as deepfind-cli, so concurrent uploads
   don't both try to hold the model at once). Empty-text chunks (silence
   misclassified as speech) are dropped.
4. Write `transcripts/{relative_path}.json`:
   ```json
   {"source": "data/.../003....mp3", "model": "Qwen/Qwen3-ASR-1.7B",
    "segments": [{"start": 0.0, "end": 3.2, "text": "..."}, ...]}
   ```
5. Update `index.sqlite3`: status=`done`, store the source file's
   `(mtime, size)` fingerprint so the watcher doesn't re-ASR an unchanged
   file after a restart, but does if the file is replaced.

Model loading mirrors `deepfind-cli/deepfind/asr.py` closely enough that
its tests' mocking technique (`unittest.mock.patch.dict(sys.modules, ...)`
on `torch` and `qwen_asr`) works the same way here — that's what lets
`test_model.py` and `test_pipeline.py` pass without a GPU in CI/this sandbox.

## 5. Auth & Tailscale

- `AUDIBLE_TOKEN` env var (generated by `start.ps1` on first run if unset,
  saved to `backend/.token` which is gitignored, printed once to the
  console). Compared with `secrets.compare_digest` (timing-safe), same
  idiom as deepfind-cli's `web_api.py`.
- If `AUDIBLE_TOKEN` is empty, auth is skipped — convenient for local-only
  testing, but `start.ps1` refuses to run `tailscale funnel` unless a token
  is set, so you can't accidentally expose an unauthenticated backend to
  the public internet.
- `tailscale funnel --bg 61000` is invoked by `start.ps1` after the server
  is confirmed up (health-checks `/api/status` first). Funnel makes it
  reachable from the public internet by design (the owner's choice, since an
  iPhone off the tailnet's Wi-Fi/cellular should still reach it) — the
  bearer token is what stands in for network isolation here.

## 6. Frontend (PWA, vanilla JS, no build step)

One `index.html`, one shared `<audio>` element owned by `app.js` so
playback survives switching tabs. Two views toggled by a bottom iOS-style
tab bar; no page reloads.

**Tab 1 — Player**
- Large circular disc artwork, center screen, subtle slow rotation while
  playing (pure CSS animation, paused on pause).
- Prev / Play-Pause / Next transport controls, a scrubbable progress bar,
  current/total time.
- Playlist button opens a bottom sheet: breadcrumb folder browser over
  `/api/library`, tap a folder to descend, tap a file to load it into the
  shared `<audio>` element and close the sheet. Files already transcribed
  show a small "CC" badge; files still processing show a spinner (polls
  `/api/status`).

**Tab 2 — Transcript**
- `/api/subtitles/{path}` segments are rendered as one `<span>` per
  sentence with `data-start`/`data-end`.
- On `timeupdate`, binary-search the segment list for the one containing
  `audio.currentTime`; toggle a `.current` highlight class on it.
- Auto-scroll keeps `.current` centered via `scrollIntoView({block:'center',
  behavior:'smooth'})`, **unless** the user scrolled the list in the last
  3 seconds — any `wheel`/`touchmove`/manual `scroll` event sets
  `lastManualScrollAt = now()`; the auto-scroll tick checks
  `now() - lastManualScrollAt > 3000` before moving the view, so a user
  mid-read isn't yanked away.
- Tapping any sentence seeks `audio.currentTime = segment.start` (keeping
  play/pause state) **and** jumps the scroll position immediately —
  this is a deliberate jump, not a "manual scroll", so it does *not* get
  blocked by the 3-second rule, and it also resets
  `lastManualScrollAt` to 0 so the next auto-scroll tick isn't suppressed
  by a stale timer.
- Pure logic (segment lookup, scroll-lock timer, tap-to-seek precedence)
  lives in a framework-free module and is unit tested directly with
  `node --test` (`frontend/tests/transcript.test.mjs`) — no browser/DOM
  needed for that part, so it runs in CI.

**PWA / iOS specifics**
- `manifest.webmanifest`: `display: standalone`, theme/background color,
  icons (180×180 for apple-touch-icon plus standard PWA sizes).
- iOS ignores several manifest fields, so `index.html` also sets
  `apple-mobile-web-app-capable`, `apple-mobile-web-app-status-bar-style`,
  and an explicit `<link rel="apple-touch-icon">`.
- `viewport-fit=cover` + `env(safe-area-inset-*)` padding so controls clear
  the iPhone notch/home-indicator.
- iOS standalone (18/26) reports a viewport short by the status-bar height
  and clips `position: fixed` boxes to it. In standalone mode the shell uses
  `100vh` and `position: absolute` (not fixed) so it reaches the screen bottom.
- Service worker: cache-first for the app shell (versioned cache name,
  bump on deploy), network-only (no caching) for `/api/*` per the
  stream-only decision.

## 7. Test strategy ("write tests before use")

Everything that does **not** require the GPU is real code, really run, in
this session:
- `backend/tests/test_library.py`, `test_auth.py`, `test_api.py` — exercised
  against the actual `data/` folder structure with pytest + FastAPI
  `TestClient`.
- `backend/tests/test_segment.py` — runs the real silence-segmentation
  algorithm against the two fixture mp3s (see below), asserts sane,
  bounded segment counts/durations — not exact transcript text, since
  that needs the GPU.
- `backend/tests/test_model.py`, `test_pipeline.py` — `torch` and
  `qwen_asr` are replaced with fakes in `sys.modules`, same technique as
  `deepfind-cli/tests/test_asr.py`, so model-caching/reuse/"skip
  re-download" logic is verified without a GPU.
- `frontend/tests/transcript.test.mjs` — pure-logic unit tests via
  Node's built-in test runner.

What needs your PC (RTX 5080) and can't run in my sandbox:
- `backend/tests/test_integration_asr.py` is marked to skip unless
  `RUN_GPU_TESTS=1`. Run it after `uv sync --extra media` with:
  `RUN_GPU_TESTS=1 uv run pytest backend/tests/test_integration_asr.py`
- `script/start.ps1 -TestOnly` does the same thing operationally: it loads
  the model once, transcribes **only** the two designated test files, writes
  their `transcripts/*.json`, prints a summary, and exits — it does *not*
  start the server or touch the rest of `data/`. This is the "ASR two mp3
  files for testing" step; confirm the output looks right, then run
  `script/start.ps1` normally (auto-processes new arrivals under the
  `test` scope — same two files — until you explicitly go live).
- "ASR them all when go live": call `POST /api/go-live` (or
  `script/start.ps1 -GoLive`), which flips scope to `all` and enqueues
  every remaining untranscribed file under `data/`.

**Test fixtures** (chosen from the existing `data/童老师音频课1+至2阶/`
folder, used in place, not copied — the course audio is the owner's content
and shouldn't be duplicated into the repo):
- `003【磨耳朵】What a Mess!.mp3` — 61s, English-only narration, good
  baseline for segmentation.
- `002【正课】What a Mess!-双语讲解.mp3` — 331s, bilingual lesson, more
  realistic/longer case.

## 7a. Auto-start on login

`script/install-autostart.ps1` registers a Windows Scheduled Task
(`AudiblePlayerBackend`) that runs `start.ps1` at your next login and
restarts it a few times if it crashes, so the backend survives reboots
without you remembering to launch it. It assumes `start.ps1` has already
been run successfully by hand at least once — first run downloads several
GB (torch/qwen-asr) and writes `backend/.token`, and that should happen
somewhere you can see it rather than silently in a hidden window.

It defaults to an "at my logon" trigger (keeps your user's PATH, so `uv`
and `tailscale` resolve the same way they do in your interactive shell).
`-AtSystemStartup` trades that for starting before any login, running as
SYSTEM — only use it if `uv`/`tailscale` are confirmed to work under the
SYSTEM account too, since that account's PATH is separate from yours.

`script/stop.ps1` finds whatever is listening on the configured port and
kills it, then resets the tailscale funnel — a manual off-switch that
works regardless of how the backend was started. It does not touch the
scheduled task itself; `script/uninstall-autostart.ps1` does that.

## 8. Open items for the owner

- Album artwork for the center disc: placeholder art for now (CSS
  gradient disc) — let me know if you want a specific image per folder,
  or a generated default per album name.
- `MAX_CHUNK_SECONDS=20` / `MIN_SILENCE_MS=400` are defaults; if sentences
  end up too long/short to highlight meaningfully once you see real
  output, these are one-line config tweaks in `backend/app/config.py`.
