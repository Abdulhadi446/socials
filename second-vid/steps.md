# steps.md - reusable runbook: kinetic-typography marketing short

**What you are advertising: the Academy - https://academy.thetrillioniar.me/**
(currently the AI Workshop, a free class by Abdulhadi). Read the site for the current
date, time and platform - never invent them. Every hook, caption and CTA serves it.

Hand this file to an agent and it owns the whole job end to end: research, script,
voice-over, captions render, QC, and queueing the final cut on every social channel
through the Buffer MCP. Nobody has to upload anything by hand.

The graphics are deliberately simple - words coming in and going out (kinetic
typography from `./captions/`). All the effort goes into the **script**: the hook,
the pacing, the payoff.

## Inputs
- Optional: a topic, product, audience, or brand note. If any of it is missing, decide
  it yourself and log the decision.
- Optional: a style reference (screenshots, link, previous video). Match its DNA if given.
- Academy facts (date, URL, socials): take them from `~/Projects/academy/brag-output/`
  or `https://academy.thetrillioniar.me` - never invent a date or a URL.
- `./captions/` - the local renderer (faster-whisper + Pillow + ffmpeg). Already set up.

## Deliverables
- `./<slug>/script.md` - the final script (spoken lines only) plus the platform captions.
- `./<slug>/script.txt` - plain spoken text, exactly what edge-tts reads.
- `./<slug>/vo.mp3` - the voice-over.
- `./<slug>/out/<slug>.mp4` - master: 1080x1920, 30 fps, H.264 + AAC, original VO audio.
- The video queued on every connected social channel through Buffer (step 6).
  **The job is not done until this is done.**

## Ground rules
- Script first. Spend the research and iteration budget on hooks, structure and wording,
  not on visuals - the captions app already owns the look.
- One idea per video, one clear promise, one CTA. Cut every line that does not earn its second.
- Spoken-word only: the script is read aloud by TTS. No on-screen-only text, no stage
  directions inside `script.txt`, no emoji, no markdown.
- Vertical first: design for 1080x1920 and a viewer with the sound on.
- Work autonomously. Never stop for something you can decide yourself.
- Long renders and downloads run in the background; check them with ffprobe/stills, never by blocking.

## 0. Environment check (one shell call, first)
```bash
for c in ffmpeg ffprobe python3 edge-tts; do command -v "$c"; done
captions/.venv/bin/python -c "import faster_whisper, PIL, numpy; print('deps ok')"
```
ffmpeg/ffprobe, python3, edge-tts and the `captions/.venv` with its dependencies exist on
this machine. If a dependency is missing, install it (ask before anything that needs sudo).

## 1. Research
Search the web for what makes short-form marketing videos perform. Focus on the script:
- hook formulas for the first 2 seconds (question, bold claim, pattern interrupt, number),
- retention structure (open loop, escalation, twist ~60% in, payoff),
- how good 30-60 s ad scripts are written (one idea, concrete nouns, no jargon, CTA),
- caption/pacing habits that keep people watching.

Decide before writing: the hook line, the escalation ladder, where the turn lands, and the
CTA. Write one line in `script.md` saying which patterns you used and why.

## 2. Script
Write the script into `./<slug>/script.md` and the pure spoken text into `script.txt`.
- Length: 30-60 s of speech (about 75-150 words) unless the brief says otherwise.
- Structure: hook (0-2 s) -> context -> 2-3 escalating beats -> turn/payoff -> CTA.
- Read it out loud in your head at ~150 wpm and time it; trim until it is tight.
- Numbers and brand names must be written the way they should be *spoken*
  ("ten times faster", not "10x" if the voice would say "ten x").
- Draft per-platform captions too (X, LinkedIn, Instagram, TikTok, YouTube) - see step 6.

## 3. Voice-over
```bash
edge-tts --voice en-US-AvaMultilingualNeural \
  --text "$(cat <slug>/script.txt)" \
  --write-media <slug>/vo.mp3
```
- Default voice is `en-US-AvaMultilingualNeural` (the machine default). Only switch voices
  if the brief asks for a different one.
- Gotcha: rate values starting with `-` break argparse - always pass them as `--rate=-5%`.
- Check the duration before moving on: `ffprobe -v error -show_entries format=duration -of csv=p=0 vo.mp3`.
  If it is over the target, cut script lines and regenerate - do not speed the voice up to hide it.

## 4. Render with the captions app (default settings)
Defaults: canvas **1080x1920**, **30 fps**, ALL CAPS on, timing offset 0, Whisper `small`.
The reliable agent path is to call the modules directly (no GUI clicking):
```bash
cd captions && .venv/bin/python - <<'PY'
import sys, json
from transcribe import transcribe
from render import render_video

vo = "../<slug>/vo.mp3"
words = transcribe(vo, model_size="small")
json.dump(words, open("../<slug>/words.json", "w"), indent=1)
render_video(words, vo, "../<slug>/out/<slug>.mp4",
             size=(1080, 1920), seed=2026, fps=30, caps=True)
PY
```
- Fix transcription mistakes in `words.json` before rendering (brand names, acronyms,
  numbers, filler words you don't want on screen) and render from the fixed list.
- Fix the seed for reproducibility: same seed + same words = pixel-identical video.
  Re-roll the seed only if the layout is genuinely bad.
- A human present can instead run `./start.sh` and use the UI at http://127.0.0.1:7860.
- First transcription downloads the Whisper model (small ~480 MB) - run it in the background.

## 5. QC (all of it, every run)
- `ffprobe` on the master: 1080x1920, 30 fps, H.264 + AAC, duration matches the VO.
- Contact sheet across the whole video (one frame every 2-3 s) plus the first and last
  frames: every word legible, nothing clipped off-screen, no wrong words, no dead air at
  the start or end.
- The hook must be readable in the first 2 seconds; the last frame must stay readable
  for at least 2 seconds.
- Loudness is whatever edge-tts produced (fine by default); only master if you mixed music.
- If anything is off: fix `words.json` or the layout/seed and re-render. Repeat until clean.

## 6. Upload to socials (Buffer MCP)
Not optional. Queue everything before reporting done.
1. `get_account` -> `organizations[].organizationId` plus `currentTime` with its UTC
   offset. Reuse that organization id for every call. Say which organization you used.
2. `list_channels` -> the `channelId` of every connected social account in that organization.
3. `upload_asset` the mp4 (or `upload_client_file` when the client can send files) ->
   asset id. If it reports processing, poll `list_assets` until ready. Upload once, reuse the id.
4. `create_post` per channel, mode `addToQueue`, with the asset id and a per-platform
   caption. Only set `dueAt` when a specific time was requested: ISO 8601 in the account
   timezone, strictly after `currentTime` - never in the past.
5. Caption style per platform:
   - X: one-line hook + a few hashtags.
   - LinkedIn: 2-3 short paragraphs + the academy link.
   - Instagram / TikTok / YouTube: hook line, short body, CTA.
   - Every caption ends with the academy CTA and URL.
6. Check the queue afterwards with `list_posts` and report exactly what was queued where.

## Final checklist
- [ ] research done, hook and structure chosen on purpose
- [ ] script written to file, tight, spoken-only, timed
- [ ] VO generated with `en-US-AvaMultilingualNeural`, duration on target
- [ ] transcription corrected, rendered at 1080x1920 / 30 fps / fixed seed
- [ ] QC: contact sheet checked, hook and ending readable, no clipped words
- [ ] queued on all connected channels through Buffer, captions per platform
- [ ] final report: files and durations, org used, channels queued, anything skipped and why
