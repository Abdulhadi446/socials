# Kinetic Typography

[![Every word pops onto the canvas as it is spoken, then stays there](assets/demo.gif)](assets/demo.mp4)

Audio in, chaos out. A local Gradio app that transcribes English speech with
**word-level timestamps** and renders every word onto the frame at the exact
moment it is spoken. Words are never removed, so the screen fills up with
type until it is unreadable — that is the point.

The final MP4 uses the **original audio**.

![Python 3.10–3.12](https://img.shields.io/badge/python-3.10%E2%80%933.12-3776AB?logo=python&logoColor=white)
![Gradio 5](https://img.shields.io/badge/UI-Gradio%205-F97316)
![ffmpeg required](https://img.shields.io/badge/needs-ffmpeg-007808?logo=ffmpeg&logoColor=white)
![100% local](https://img.shields.io/badge/runs-100%25%20local-111111)

```mermaid
flowchart LR
    A[audio file] --> B[faster-whisper<br/>word timestamps]
    B --> C[editable word table<br/>in the UI]
    C --> D[layout pass<br/>sprite + seeded placement]
    D --> E[frame loop<br/>running canvas]
    E -->|raw RGB frames| F[ffmpeg<br/>libx264 + aac]
    A -->|original audio| F
    F --> G[final .mp4]
```

## Project layout

```text
.
├── app.py              Gradio UI: transcribe → edit table → preview / render
├── transcribe.py       faster-whisper, word-level timestamps
├── romanize.py         any non-Latin script → Roman letters (transliteration, not translation)
├── render.py           Pillow sprites + raw RGB frames into ffmpeg
├── download_fonts.py   fetches the 23 display fonts
├── fonts/              every .ttf / .otf here is a candidate
├── samples/            4 ready-to-use English clips (see samples/README.md)
├── test_render.py      synthetic audio, timing, guardrails, speed
├── test_transcribe.py  real speech clip + mp3 + silence
├── test_app.py         drives the whole UI over HTTP
└── assets/             demo.gif, demo.mp4, ui.png
```

## Install

### 1. ffmpeg (required)

```bash
# Ubuntu / Debian
sudo apt install ffmpeg
# macOS
brew install ffmpeg
# Arch
sudo pacman -S ffmpeg
# Windows
winget install Gyan.FFmpeg
```

The app checks for `ffmpeg` and `ffprobe` at startup and tells you if they are
missing.

### 2. Python dependencies

Python **3.10 – 3.12** is recommended (`ctranslate2`, which powers
faster-whisper, lags behind the newest Python releases).

```bash
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

With [uv](https://docs.astral.sh/uv/) (what this repo was built and tested with):

```bash
uv venv --python 3.12 .venv
uv pip install --python .venv/bin/python -r requirements.txt
```

### 3. Fonts

```bash
python download_fonts.py
```

This pulls 23 bold/display Google Fonts into `fonts/` (Anton, Bebas Neue,
Archivo Black, Bangers, Permanent Marker, Pacifico, Lobster, Righteous,
Black Ops One, …). Failed downloads are skipped and reported.

## Run

```bash
./start.sh
```

`start.sh` creates `.venv` and installs `requirements.txt` on first run, then
launches the app. If the environment already exists you can also run it
directly:

```bash
python app.py
```

Open <http://127.0.0.1:7860>. The first transcription downloads the selected
Whisper model (and the Silero VAD model) — `tiny` is ~75 MB, `small` ~480 MB.

![The app: audio and optional background on the left, the editable word table and preview on the right](assets/ui.png)

`assets/demo.mp4` is a real render of the JFK clip (seed 2026, 1080×1920); the
GIF at the top is the same run, trimmed to eight seconds.

Need audio? Four ready-to-use clips are in [`samples/`](samples/): an 11 s JFK
excerpt and three 34–48 s Harvard-sentence passages (one female, two male).

## Use

1. **Audio** — upload an `.mp3`, `.wav`, `.m4a` or `.ogg` (or record from the mic).
2. **Background** — optional image; it is cover-cropped and darkened 40%.
3. **Transcribe** — pick a Whisper model, then fix any mistakes directly in the
   editable `word / start / end` table. If the speech is too fast for the model,
   set **Slowdown** to `0.5×` (or `0.25×`): the audio is slowed only for
   transcription and the timestamps are mapped back, so the final video still
   uses the untouched original audio at normal speed. If the speech is in
   another language, tick **Write non-English speech in English** and Whisper's
   translation task writes it in English at the same timestamps. For non-Latin
   scripts, leave that off: **Roman letters instead of native script** (on by
   default) writes the speech as `aap kaise hain` or `privet` —
   transliterated, not translated.
4. **Preview last frame** — renders the final collage as a PNG in a second.
5. **Render video** — encodes the MP4 with the original audio; a live bar shows
   the frame count, percent and ETA.
6. **■ Stop** — cancels a running transcription or render. The worker stops at
   the next frame/segment, ffmpeg is terminated and the partial MP4 is removed.

| Control | What it does |
| --- | --- |
| Canvas | 1080×1920 (default), 1920×1080, 1080×1080 |
| FPS | 24 – 60 |
| Seed | every random choice (font, size, colour, rotation, position) derives from it; re-roll for a different video |
| Timing offset | −0.5 s … +0.5 s shift, clamped so words cannot start before 0 |
| Slowdown | 1× (normal), 0.75×, 0.5×, 0.25× — slows audio for transcription only (pitch preserved), timestamps mapped back to the original timeline |
| English output | writes non-English speech in English (Whisper translation task), same timestamps |
| Roman letters | on by default — any non-Latin script is transliterated to Latin (`آپ کیسے ہیں` / `आप कैसे हैं` → `aap kaise hain`, `привет` → `privet`), never translated; English words stay as they are |
| ALL CAPS | on by default |

## How fonts/ works

It is just a folder:

- every `.ttf` / `.otf` in `fonts/` is a candidate, chosen at random per word;
- add your own display fonts by dropping them in — no restart needed, the list
  is read on the next render;
- if the folder is empty, the renderer falls back to DejaVu Sans Bold (or
  Pillow's built-in font). Variable fonts are pushed to their heaviest weight.

## How it works

- **Transcription** — `faster-whisper` with `word_timestamps=True` and
  `vad_filter=True`; GPU `float16` when CTranslate2 sees a CUDA device, else CPU
  `int8`. Models are cached per size. Audio is decoded to 16 kHz mono float32 by
  ffmpeg first, instead of PyAV, so PyAV version changes cannot break decoding.
- **Roman letters** — when the output is in a non-Latin script, Urdu and Hindi
  get phonetic paths: Urdu goes through `urdu-g2p` (IPA phonemes, written as
  Latin letters: `آپ کیسے ہیں` → `aap kaise hain`, a tiny lexicon fixes
  irregular common words) and Hindi is mapped letter by letter with the
  silent-schwa rule (`आप कैसे हैं` → `aap kaise hain`, `घर` → `ghar`). Every
  other script falls back to `unidecode` (`привет` → `privet`, `こんにちは` →
  `konnichiha`). It is a transliteration: the meaning is untouched.
- **Rendering** — Pillow only. A layout pass pre-renders one rotated RGBA sprite
  per word and picks a position such that the *whole* sprite stays on screen
  (anything bigger than the canvas is scaled down first). The frame loop keeps a
  running canvas, stamps each word once its ~120 ms pop-in (0.6 → 1.15 → 1.0,
  with a white flash) finishes, and writes raw RGB frames into an ffmpeg
  subprocess that also receives the original audio.
- Same seed + same words = pixel-identical video.

## Tests

```bash
python test_render.py       # synthetic audio, timing, guardrails, performance
python test_transcribe.py   # real speech clip (downloads JFK sample if present)
python test_app.py          # boots the UI and drives the whole flow over HTTP
```

All three suites pass on this machine (CPU only, ffmpeg 9.1, Python 3.12):

| Suite | What it proves |
| --- | --- |
| `test_render.py` | words appear within one frame of their timestamp, keep accumulating and never disappear, giant words are scaled inside the canvas, image backgrounds cover-crop, identical seeds give identical frames; 240 frames at 1080×1920 render in 6.6 s |
| `test_transcribe.py` | 22 ordered words on an 11 s clip, mp3 input, silence returns zero words without crashing |
| `test_app.py` | boots the server, transcribes, previews, renders an 11 s clip in 13.4 s, honours an edited table, rejects an empty table, re-rolls the seed — 48 s total |

`test_transcribe.py` and `test_app.py` expect `/tmp/opencode/jfk.flac`; fetch it
with:

```bash
curl -L -o /tmp/opencode/jfk.flac \
  https://raw.githubusercontent.com/openai/whisper/main/tests/jfk.flac
```

## Troubleshooting

- **“ffmpeg not found”** — install it and make sure it is on `PATH`; the app
  refuses to render without it.
- **No words after transcribing** — silence, music, or VAD removed everything.
  Try a bigger model or cleaner audio.
- **Slow on CPU** — `tiny`/`base` transcribe much faster; rendering speed is
  mostly x264.
- **Words never appear** — check the `start` column in the table (seconds, not
  milliseconds) and the timing offset.
