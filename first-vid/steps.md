# steps.md - reusable video runbook

**What you are advertising: the Academy - https://academy.thetrillioniar.me/**
(currently the AI Workshop, a free class by Abdulhadi). Read the site for the current
date, time and platform - never invent them. Every hook, caption and CTA serves it.

Hand this file to an agent together with the reference screenshots in `./style/`. The agent owns
the whole job: research, concept, script, voice-over, rendering, soundtrack, assembly, QC and
queueing the final cut on all socials through Buffer. Nobody has to upload anything by hand.

## Inputs
- `./style/*.png` - screenshots of a reference short. Required. Read every single one.
- Optional: a topic, a brand note, or academy facts. If missing, decide them yourself:
  - topic: invent one in the same spirit as the reference,
  - academy facts (date, URL, socials): take them from the academy notes
    (`~/Projects/academy/brag-output/`) or `https://academy.thetrillioniar.me` - never invent a date or URL.

## Deliverables
- `./<slug>/out/<slug>.mp4` - master: 1080x1920, 30 fps, H.264 + AAC.
- `./<slug>/out/<slug>_1.5x.mp4` - sped-up cut.
- `./<slug>/README.md` - rebuild instructions and layout table.
- All source under `./<slug>/src/` (timeline, renderer, scenes, audio synth, VO generator) so any
  line, colour, timing or voice can be changed and re-rendered deterministically.
- The video queued on every connected social channel through the Buffer MCP (step 11).
  The job is not done until this is done.

## Ground rules
- Original, not a remake: match the style DNA (palette, character language, caption system,
  pacing, humour), never the reference's story.
- Everything generated from code. No downloaded samples, fonts or footage, no AI image generators
  for frames - a deterministic renderer instead.
- Vertical first: design at 1080x1920.
- Work autonomously. If a human is watching and asked to approve, show concept + script once;
  otherwise log the decision and continue. Never stop for something you can decide.
- Long renders run in the background; check them with stills and ffprobe, never by blocking.

## 0. Environment check (one shell call, first)
```bash
for c in ffmpeg ffprobe python3 node npx edge-tts; do command -v "$c"; done
python3 -c "import PIL, numpy; print(PIL.__version__, numpy.__version__)"
```
Known state at the time of writing: ffmpeg/ffprobe, python3 (Pillow 13, NumPy 2.5), node/npx and the
edge-tts CLI exist; Playwright for Python does not. Use a browser stack only if it is actually
installed - otherwise the pure-Python renderer below is the proven path.

## 1. Research
Search the web for hooks, retention structures, caption styles and sound design that make shorts
perform. Decide before writing: the hook (first 2 seconds), the escalation ladder, where the twist
lands (~60% in), and the CTA/end card.

## 2. Style analysis
Read all screenshots and write a short style brief: aspect, scene type, palette, how characters are
constructed, typography/caption treatment, editing rhythm, audio cues, end-card pattern. This brief
drives every visual decision later.

## 3. Concept, script, timeline
- One-sentence logline, a 2-3 act structure with a mid-video twist and a warm or funny landing.
- Script: caption lines plus VO lines (narrator and characters). Deadpan and specific beats
  generic and loud.
- Lock `src/timeline.json`: fps, total duration, every scene with in/out, every VO start time,
  every caption in/out and every SFX cue. It is the single source of truth for renderer *and* audio.
- Keep it tight: 45-90 s, fast editing, no dead air.

## 4. Voice-over
- edge-tts, one voice per character with per-voice rates. Plain narration defaults to
  `en-US-AvaMultilingualNeural`; a multi-voice cast is fine when the style calls for it.
- Gotcha: rate values starting with `-` break argparse - always pass them as `--rate=<value>`.
- Generate a manifest of clip durations and place VO using it, not by guessing.

## 5. Renderer
- Decide the stack from step 0. Proven pure-Python architecture:
  - a deterministic `draw_frame(t)` - same t always gives the same frame,
  - design space 1080x1920, supersampled 2x (2160x3840), downscaled with LANCZOS,
  - a camera `Ctx` (zoom/pan) mapping design coordinates,
  - captions burned in screen space after the camera,
  - raw RGB frames piped straight into ffmpeg.
- Keep the drawing kit (`src/vox.py`) separate from the film (`src/film.py`): primitives
  (rects, polys, arcs, alpha overlays, cached glows), text with tracking, props, rigged
  characters with blinking/limbs/shadows - then palettes, sky gradients, silhouettes, the caption
  system (`*word*` becomes the accent colour, auto-wrap and auto-shrink) and the scene functions.

## 6. Scene iteration
Build scenes in batches. After each batch render stills (`python3 src/film.py --still t1 t2 ...`),
look at them, fix. The loop is render -> inspect -> fix. Bugs seen in the last run:
- 1x-sized overlay pasted into the 2x canvas (paint appeared in the wrong quadrant),
- a prop drawn twice after detaching,
- the hero subject half hidden behind the foreground silhouette,
- a character floating above the floor,
- an "opening window" that paints a black hole over the frame,
- hair covering a character's eyes,
- a dormant prop reading as a flat grey blob (use dark warm plates + rim glow),
- a poster covering the robot it advertises,
- a brightness curve too subtle to read,
- an empty third of the frame in the closing shot (add set dressing, tighten the camera).

## 7. Soundtrack
Delegate to a subagent with a full spec: BPM and key, a section map matching the timeline
(comedy stop, frantic, mystery, jingle, rally build, resolve, end-card pad), a synthesized SFX bank
covering every cue in the timeline, all VO clips placed at their timeline starts, and smooth
sidechain ducking under speech (music ~-8 dB, SFX ~-5 dB). Everything synthesized in NumPy -
no samples, no downloads. Output `src/audio.py` -> `out/audio_raw.wav` (44.1 kHz stereo),
roughly -17 LUFS before mastering.

## 8. Assembly
- ~0.38 s crossfades between scenes.
- Multiprocessing pool draws all frames in order and pipes raw RGB into ffmpeg.
- H.264 CRF 16, yuv420p; then the mastering chain (gain + limiter) to about -14 LUFS integrated
  with true peaks under -1 dBTP; AAC 192k; mux into the master.
- Verify immediately with ffprobe.

## 9. QC (all of it, every run)
- ffprobe: 1080x1920, 30 fps, expected duration, H.264 + AAC stereo.
- blackdetect: zero black frames.
- ebur128: integrated loudness and LRA.
- Contact sheet across all scenes plus targeted frame extractions - confirm every scene and the
  end card, and catch glitches. Re-check anything that looks like a scare: it may be intentional.
- Watch the last 5 s: the end card must be readable long enough.
- Gotcha: one ffmpeg command with two `-ss` inputs and two outputs writes both outputs from the
  first input. Use separate ffmpeg calls.

## 10. Deliverables and README
Write the master, the 1.5x cut, and a README with rebuild commands
(`python3 src/audio.py && python3 src/render.py`), a layout table and the cast/credits.

## 11. Upload to socials (Buffer MCP)
Not optional. Queue everything before reporting done.
1. `get_account` -> `organizations[].organizationId` plus `currentTime` with its UTC offset.
   Reuse that organization id for every call. Say which organization you used in the summary.
2. `list_channels` -> the `channelId` of every connected social account for that organization.
3. `upload_asset` the mp4 (or `upload_client_file` when the client can send files) -> asset id.
   If it reports processing, poll `list_assets` until ready. Upload the video once, reuse the id.
4. `create_post` per channel, mode `addToQueue`, with the asset id and a per-platform caption.
   Only set `dueAt` when a specific time was requested: ISO 8601 in the account timezone,
   strictly after `currentTime` - never in the past.
5. Caption style per platform: X = one-line hook + a few hashtags; LinkedIn = 2-3 short
   paragraphs + the academy link; Instagram/TikTok/YouTube = hook line, short body, CTA.
   Every caption ends with the academy CTA and URL.
6. Check the queue afterwards with `list_posts` and report exactly what was queued where.

## Final checklist
- [ ] style matched, story original
- [ ] hook lands in the first 2 s
- [ ] captions legible at 1080x1920, no overlap
- [ ] speech always intelligible over the score
- [ ] no black frames, loudness in range
- [ ] end card with correct academy facts
- [ ] master + 1.5x cut + README
- [ ] queued on all channels through Buffer
- [ ] final report: files and durations, org used, channels queued, anything skipped and why

## Worked example
`~/Projects/academy/last-morning/` is a completed run of this pipeline
(THE LAST MORNING, 86 s, 1080x1920): `src/timeline.json`, `vox.py`, `film.py`, `audio.py`,
`render.py`, `vo/`, `out/`. Steal its structure, not its story.
