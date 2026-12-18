# AGENTS.md

Content-production workspace for Academy social media. Not a git repo, not a single app:
each top-level folder is a job template with its own runbook.

## Daily operations

`main.md` is the daily loop (analytics sweep -> update runbooks -> one experiment ->
produce -> queue -> write back); `note.md` is its memory across sessions. Read both
before starting a day's work.

## Layout

- `first-vid/` - code-rendered short video (pure-Python deterministic renderer).
  `style/` holds reference screenshots that must all be read first.
- `second-vid/` - kinetic-typography marketing short; uses the local captions app.
- `post/` - marketing carousel (SVG/PNG slides generated from code).
- `second-vid/captions/` - the reusable kinetic-typography renderer (Gradio UI + Python modules).

## The runbooks are the spec

Each folder's `steps.md` is the authoritative end-to-end workflow (research -> script -> VO ->
render -> QC -> upload). Follow it instead of inventing a process. Common rules across all three:

- The job is **not done** until the output is queued on every connected social channel through
  the Buffer MCP (`get_account` -> org id, `list_channels`, `upload_asset`, `create_post` with
  mode `addToQueue`, then verify with `list_posts`). Say which organization was used.
- Academy facts (date, URL, workshop details) come from `~/Projects/academy/brag-output/` or
  `https://academy.thetrillioniar.me` - never invent a date, price or URL.
- Everything is generated from code: no downloaded footage, no stock images, no AI image
  generators. Original story, only style DNA borrowed from references.
- Vertical first (1080x1920 video, 1080x1350 carousel). Long renders run in the background and
  are checked with ffprobe/stills, never by blocking.
- Final voice-over voice: `en-US-AvaMultilingualNeural` (edge-tts), unless the brief says otherwise.

## Captions app (`second-vid/captions/`)

- `.venv` already exists (Python 3.12). UI: `./start.sh` then http://127.0.0.1:7860.
- Python 3.10-3.12 only; `ctranslate2` (faster-whisper) lags on newer Pythons.
- Agent path is modules, not GUI clicks:
  `from transcribe import transcribe; from render import render_video`
  (see `second-vid/steps.md` step 4 for the exact snippet).
- Defaults: 1080x1920, 30 fps, ALL CAPS, Whisper `small`, fixed seed (same seed + words =
  pixel-identical video). Fix transcription mistakes in `words.json`, then re-render -
  never hand-edit rendered output.
- Tests: `python test_render.py`, `python test_transcribe.py`, `python test_app.py`.
  The last two need `/tmp/opencode/jfk.flac`:
  `curl -L -o /tmp/opencode/jfk.flac https://raw.githubusercontent.com/openai/whisper/main/tests/jfk.flac`
- First transcription downloads the Whisper model (`small` ~480 MB) - run it in the background.

## Gotchas

- edge-tts: rate values starting with `-` break argparse - always write `--rate=-5%`.
- ffmpeg: one command with two `-ss` inputs and two outputs writes both outputs from the first
  input. Use separate ffmpeg calls.
- `fonts/` in captions is read at render time: drop in any `.ttf`/`.otf`, no restart needed.
- Do not commit `__pycache__/` or `nohup.out` if this folder ever becomes a git repo.

## Worked examples

- `~/Projects/academy/last-morning/` - completed `first-vid` pipeline run.
- `~/Projects/academy/carousel-ai-workshop/` - completed `post` pipeline run.
Steal their structure, not their content.
